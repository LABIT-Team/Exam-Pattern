import json

import pytest

from common.errors import AccessDeniedError, InvalidStateError, NotFoundError, ValidationError
from common.lambda_api import (
    build_response,
    error_response,
    extract_auth_context,
    extract_headers,
    extract_http_method,
    extract_path_parameters,
    extract_query_parameters,
    parse_api_gateway_http_event,
    parse_json_body,
)


def test_parse_v1_style_event_extracts_fields():
    event = {
        "httpMethod": "GET",
        "pathParameters": {"paperId": "P001"},
        "queryStringParameters": {"status": "published"},
        "headers": {"Content-Type": "application/json", "X-Request-Id": "r1"},
        "body": json.dumps({"name": "value"}),
        "isBase64Encoded": False,
    }

    parsed = parse_api_gateway_http_event(event)

    assert parsed["method"] == "GET"
    assert parsed["path_params"] == {"paperId": "P001"}
    assert parsed["query_params"] == {"status": "published"}
    assert parsed["headers"]["content-type"] == "application/json"
    assert parsed["headers"]["x-request-id"] == "r1"
    assert parsed["body"] == {"name": "value"}
    assert parsed["raw_body"] == '{"name": "value"}'
    assert parsed["is_base64_encoded"] is False
    assert parsed["auth_context"] is None


def test_parse_v2_style_event_extracts_method_without_assuming_format():
    event = {
        "requestContext": {"http": {"method": "post"}},
        "pathParameters": None,
        "queryStringParameters": None,
        "headers": None,
        "body": None,
    }

    parsed = parse_api_gateway_http_event(event)

    assert parsed["method"] == "POST"
    assert parsed["path_params"] == {}
    assert parsed["query_params"] == {}
    assert parsed["headers"] == {}
    assert parsed["body"] is None


def test_extract_http_method_from_request_context_http_method():
    event = {"requestContext": {"httpMethod": "PATCH"}}

    assert extract_http_method(event) == "PATCH"


def test_extract_http_method_missing_raises_validation_error():
    with pytest.raises(ValidationError, match="HTTP method is required"):
        extract_http_method({})


def test_extract_path_parameters_missing_returns_empty_dict():
    assert extract_path_parameters({}) == {}


def test_extract_path_parameters_invalid_type_raises_validation_error():
    with pytest.raises(ValidationError, match="Path parameters must be an object"):
        extract_path_parameters({"pathParameters": ["bad"]})


def test_extract_query_parameters_present():
    event = {"queryStringParameters": {"courseId": "C001", "limit": "10"}}

    assert extract_query_parameters(event) == {"courseId": "C001", "limit": "10"}


def test_extract_query_parameters_missing_returns_empty_dict():
    assert extract_query_parameters({"queryStringParameters": None}) == {}


def test_extract_query_parameters_invalid_type_raises_validation_error():
    with pytest.raises(ValidationError, match="Query parameters must be an object"):
        extract_query_parameters({"queryStringParameters": "bad"})


def test_extract_headers_normalizes_keys_and_handles_missing():
    assert extract_headers({"headers": None}) == {}
    assert extract_headers({"headers": {"X-Test": "1"}}) == {"x-test": "1"}


def test_extract_headers_invalid_type_raises_validation_error():
    with pytest.raises(ValidationError, match="Request headers must be an object"):
        extract_headers({"headers": "bad"})


def test_parse_json_body_missing_body_returns_none():
    assert parse_json_body({}) is None
    assert parse_json_body({"body": None}) is None


def test_parse_json_body_empty_string_returns_none():
    assert parse_json_body({"body": ""}) is None


def test_parse_json_body_parses_json_string():
    assert parse_json_body({"body": '{"a": 1, "b": [2]}'}) == {"a": 1, "b": [2]}


def test_parse_json_body_accepts_already_parsed_object():
    body = {"a": 1}
    assert parse_json_body({"body": body}) == body


def test_parse_json_body_malformed_json_raises_validation_error():
    with pytest.raises(ValidationError, match="Request body must be valid JSON"):
        parse_json_body({"body": "{not-json"})


def test_parse_json_body_base64_encoded_raises_validation_error():
    with pytest.raises(ValidationError, match="Base64-encoded request bodies are not supported"):
        parse_json_body({"body": "eyJhIjoxfQ==", "isBase64Encoded": True})


def test_parse_json_body_non_string_non_object_raises_validation_error():
    with pytest.raises(ValidationError, match="Request body must be a JSON string"):
        parse_json_body({"body": 123})


def test_extract_auth_context_is_isolated_and_ignores_client_supplied_identity():
    event = {
        "headers": {"x-user-role": "admin", "authorization": "Bearer fake"},
        "queryStringParameters": {"role": "admin"},
        "body": json.dumps({"role": "admin", "userId": "U1"}),
        "requestContext": {"authorizer": {"claims": {"role": "admin"}}},
    }

    # Unresolved integration point: do not guess authorizer format or trust client input.
    assert extract_auth_context(event) is None


def test_parse_api_gateway_http_event_invalid_event_type_raises_validation_error():
    with pytest.raises(ValidationError, match="Event must be an object"):
        parse_api_gateway_http_event("not-a-dict")  # type: ignore[arg-type]


def test_build_response_returns_api_gateway_compatible_shape():
    response = build_response(200, {"ok": True, "data": {"id": "C001"}})

    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json"
    assert json.loads(response["body"]) == {"ok": True, "data": {"id": "C001"}}


def test_build_response_allows_custom_headers():
    response = build_response(201, {"ok": True}, headers={"X-Trace": "t1"})

    assert response["headers"]["Content-Type"] == "application/json"
    assert response["headers"]["X-Trace"] == "t1"


def test_error_response_maps_validation_error_to_400():
    response = error_response(ValidationError("bad input"))

    assert response["statusCode"] == 400
    assert json.loads(response["body"]) == {"ok": False, "error": "bad input"}


def test_error_response_maps_not_found_error_to_404():
    response = error_response(NotFoundError("missing"))

    assert response["statusCode"] == 404
    assert json.loads(response["body"]) == {"ok": False, "error": "missing"}


def test_error_response_maps_access_denied_error_to_403():
    response = error_response(AccessDeniedError("forbidden"))

    assert response["statusCode"] == 403
    assert json.loads(response["body"]) == {"ok": False, "error": "forbidden"}


def test_error_response_maps_invalid_state_error_to_409():
    response = error_response(InvalidStateError("conflict"))

    assert response["statusCode"] == 409
    assert json.loads(response["body"]) == {"ok": False, "error": "conflict"}


def test_error_response_maps_unexpected_error_to_500_without_leaking_details():
    response = error_response(RuntimeError("secret stack detail"))

    assert response["statusCode"] == 500
    assert json.loads(response["body"]) == {"ok": False, "error": "Internal server error"}
