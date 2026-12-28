class AccessDeniedError(PermissionError):
    pass


class InvalidStateError(ValueError):
    pass


class NotFoundError(LookupError):
    pass


class ValidationError(ValueError):
    pass
