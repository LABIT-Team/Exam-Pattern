import logging
from analytics import summarize

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def lambda_handler(event, context):
    if not isinstance(event, dict):
        raise ValueError("Expected a JSON object")

    result = summarize(event)

    logger.info(
        "Analytics complete: papers=%d, questions=%d",
        result["published_paper_count"],
        result["approved_question_count"]
    )

    return result