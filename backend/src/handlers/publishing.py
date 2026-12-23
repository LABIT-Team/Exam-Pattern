from common.responses import error, success
from common.errors import AccessDeniedError, InvalidStateError
from services.publishing import publish_question


def handle_publish_question(question, instructor):
    try:
        return success(publish_question(question, instructor))
    except (AccessDeniedError, InvalidStateError) as exc:
        return error(str(exc))
