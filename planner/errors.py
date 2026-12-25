from rest_framework.views import exception_handler


class TripError(Exception):
    """A problem the caller should hear about, with the HTTP status to use."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def same_shape(error, context):
    """Django REST Framework says {"detail": ...} for bad JSON. Say {"error": ...} like the rest."""
    response = exception_handler(error, context)
    if response is not None and "detail" in response.data:
        response.data = {"error": str(response.data["detail"])}
    return response
