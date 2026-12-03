"""Domain errors mapped to JSON responses by the app factory."""

from __future__ import annotations


class DomainError(Exception):
    """Business rule violation carried to the HTTP layer."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message

    def detail(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def not_found(code: str, message: str) -> DomainError:
    return DomainError(404, code, message)


def conflict(code: str, message: str) -> DomainError:
    return DomainError(409, code, message)


def invalid(code: str, message: str) -> DomainError:
    return DomainError(422, code, message)
