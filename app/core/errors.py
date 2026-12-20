"""One error shape for the whole API: {code, message, details}."""


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, details: list | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or []

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_error"


class PayloadTooLarge(AppError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedType(AppError):
    status_code = 415
    code = "unsupported_media_type"


class LLMError(AppError):
    """Raised instead of leaking the openai library's own errors (low coupling)."""
    status_code = 503
    code = "llm_unavailable"
