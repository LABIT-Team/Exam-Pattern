from common.lambda_api import build_response, extract_http_method


def lambda_handler(event, context):
    try:
        method = extract_http_method(event)
        path = (
            event.get("rawPath")
            or event.get("path")
            or "/"
        ).rstrip("/") or "/"

        if method == "GET" and path == "/health":
            return build_response(200, {
                "ok": True,
                "service": "ExamPattern-Backend-Lambda",
                "status": "healthy"
            })

        return build_response(503, {
            "ok": False,
            "error": "Application routes are awaiting authentication integration."
        })

    except Exception:
        return build_response(400, {
            "ok": False,
            "error": "Invalid request."
        })
