"""Local Role 3 -> Role 4 -> Role 2 preparation, pending shared approval.

The trusted backend must authorize the paper and course before calling this
bridge. Reuse the prepared document for both segment and classify requests.
No AWS calls, persistence, publication or access-control decisions occur here.
"""
from ai.extraction_adapter import prepare_document
from ai.lambda_handler import process_event
from ai.page_normalization import normalize_pages


def prepare_handoff(extraction, *, expected_course_code, course_id, is_mock):
    accepted = prepare_document(extraction, expected_course_code=expected_course_code,
                                course_id=course_id, is_mock=is_mock)
    if not accepted["ready"]:
        return {"ready": False, "reasons": accepted["reasons"],
                "blocked_pages": accepted["blocked_pages"], "document": None,
                "normalization": None, "segmentation": None}
    normalized = normalize_pages(accepted["document"], expected_course_code=expected_course_code)
    event = {"schema_version": "0.1", "operation": "segment",
             "document": normalized["document"]}
    response = process_event(event)
    if not response["ok"]:
        return {"ready": False, "reasons": [response["error"]["code"]],
                "blocked_pages": [], "document": None,
                "normalization": None, "segmentation": None}
    return {"ready": True, "reasons": [], "blocked_pages": [],
            "document": normalized["document"],
            "normalization": {"version": normalized["version"],
                              "removed_lines": normalized["removed_lines"]},
            "segmentation": response["result"]}
