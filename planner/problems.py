"""What goes wrong, in words the caller can act on.

Errors use RFC 9457, the standard shape for problems in an HTTP API.
"""

from http import HTTPStatus

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class TripProblem(Exception):
    """A problem with this trip. `extra` ends up in the answer as it is."""

    def __init__(self, code: str, detail: str, status: int = 400, **extra):
        super().__init__(detail)
        self.code, self.detail, self.status, self.extra = code, detail, status, extra

    def as_dict(self) -> dict:
        return {
            "title": HTTPStatus(self.status).phrase,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
            **self.extra,
        }


def as_problem_json(error, context):
    """Django REST Framework calls this for every error raised in a view."""
    headers: dict[str, str] = {}
    if isinstance(error, TripProblem):
        problem = error
    elif (response := exception_handler(error, context)) is None:
        return None  # a bug, so let Django log it and answer 500
    elif isinstance(error, ValidationError) and isinstance(error.detail, dict):
        fields = {name: [str(message) for message in found] for name, found in error.detail.items()}
        listed = "; ".join(f"{name}: {found[0]}" for name, found in fields.items())
        problem = TripProblem("check_these_fields", listed, fields=fields)
    else:
        detail = str(response.data.get("detail", error))
        problem = TripProblem(error.default_code, detail, response.status_code)
        headers = {
            name: response[name] for name in ("Allow", "Retry-After") if response.has_header(name)
        }
    return Response(
        problem.as_dict(),
        status=problem.status,
        headers=headers,
        content_type="application/problem+json",
    )
