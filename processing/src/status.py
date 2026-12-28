"""Status lifecycle shared with the backend (Role 2)."""

from __future__ import annotations

STATUS_UPLOADED = "uploaded"
STATUS_VALIDATING = "validating"
STATUS_QUEUED = "queued"
STATUS_EXTRACTING = "extracting"
STATUS_OCR = "ocr"
STATUS_QUALITY_CHECK = "quality_check"
STATUS_EXTRACTED = "extracted"
STATUS_NEEDS_REVIEW = "needs_review"
STATUS_FAILED = "failed"

VALID_TRANSITIONS: dict[str, set[str]] = {
    STATUS_UPLOADED: {STATUS_VALIDATING, STATUS_FAILED},
    STATUS_VALIDATING: {STATUS_QUEUED, STATUS_FAILED},
    STATUS_QUEUED: {STATUS_EXTRACTING, STATUS_FAILED},
    STATUS_EXTRACTING: {STATUS_OCR, STATUS_QUALITY_CHECK, STATUS_FAILED},
    STATUS_OCR: {STATUS_QUALITY_CHECK, STATUS_FAILED},
    STATUS_QUALITY_CHECK: {STATUS_EXTRACTED, STATUS_NEEDS_REVIEW, STATUS_FAILED},
    STATUS_EXTRACTED: set(),
    STATUS_NEEDS_REVIEW: set(),
    STATUS_FAILED: set(),
}


class InvalidStatusTransition(ValueError):
    """Raised when a status jump is not allowed."""


class StatusTracker:
    """Records status transitions for a single upload."""

    def __init__(self, initial: str = STATUS_UPLOADED) -> None:
        self.current = initial
        self.history: list[str] = [initial]

    def transition(self, next_status: str) -> None:
        allowed = VALID_TRANSITIONS.get(self.current, set())
        if next_status not in allowed:
            raise InvalidStatusTransition(
                f"Cannot move from '{self.current}' to '{next_status}'"
            )
        self.current = next_status
        self.history.append(next_status)
