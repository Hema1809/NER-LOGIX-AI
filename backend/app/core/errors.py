"""Application exception types, mapped to HTTP responses in main.py."""


class AppError(Exception):
    status_code = 400
    code = "error"

    def __init__(self, message: str = "", *, details=None):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.details = details


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_failed"


class DatabaseUnavailable(AppError):
    status_code = 503
    code = "database_unavailable"


class InsufficientData(AppError):
    status_code = 422
    code = "insufficient_data"
