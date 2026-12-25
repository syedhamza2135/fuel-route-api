"""What can go wrong with a trip, in words that the caller can act on."""

from http import HTTPStatus


class TripProblem(Exception):
    """`code` is for programs and never changes. `extra` ends up in the answer as it is.

    A `field` says which setting to change, and `suggestions` what to try instead.
    """

    def __init__(self, code: str, detail: str, status: int = 400, **extra):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status
        self.extra = {name: value for name, value in extra.items() if value}

    def as_dict(self) -> dict:
        """The standard shape for problems in an HTTP API, RFC 9457."""
        return {
            "title": HTTPStatus(self.status).phrase,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
            **self.extra,
        }
