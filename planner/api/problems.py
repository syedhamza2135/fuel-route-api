"""Every error the API answers has the same shape, also the ones that Django makes."""

from django.http import HttpResponseBadRequest, HttpResponseServerError, JsonResponse
from django.shortcuts import render
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from ..problems import TripProblem
from ..web.profile import closed_road

PROBLEM_JSON = "application/problem+json"


def as_problem_json(error, context):
    """Django REST Framework calls this for every error raised in one of its views."""
    if isinstance(error, RecursionError):  # brackets in brackets in brackets
        error = ParseError()
    if isinstance(error, ValidationError):
        error = wrong_fields(error.detail)
    if isinstance(error, TripProblem):
        headers = {"Retry-After": "30"} if error.status == 503 else {}
        return _answer(error, headers)
    response = exception_handler(error, context)
    if response is None:
        return None  # a bug, so let Django log it and answer 500
    code = response.data["detail"].code
    detail = _in_plain_words(code, response, context["view"])
    kept = {"Retry-After": response["Retry-After"]} if "Retry-After" in response else {}
    return _answer(TripProblem(code, detail, response.status_code), kept)


def wrong_fields(errors) -> TripProblem:
    """What a serializer found, as one problem."""
    if "non_field_errors" in errors:
        return TripProblem("check_these_fields", str(errors["non_field_errors"][0]))
    found = {name: str(messages[0]) for name, messages in errors.items()}
    return TripProblem(
        "check_these_fields",
        " ".join(found.values()),
        field=next(iter(found)),
        invalid_fields=found if len(found) > 1 else None,
    )


def _in_plain_words(code: str, response, view) -> str:
    match code:
        case "method_not_allowed":
            methods = [name for name in view.allowed_methods if name != "OPTIONS"]
            return f"Use {' or '.join(methods)} here."
        case "unsupported_media_type":
            return "Send the trip as JSON, with Content-Type: application/json."
        case "not_acceptable":
            return "This API only speaks JSON. Leave out the Accept header or allow */*."
        case "parse_error":
            return "The body is not valid JSON. Check the quotes and commas."
        case "throttled":
            return f"That is a lot of requests. Try again in {response['Retry-After']} seconds."
    return str(response.data["detail"])


def _answer(problem: TripProblem, headers) -> Response:
    return Response(
        problem.as_dict(), status=problem.status, headers=headers, content_type=PROBLEM_JSON
    )


# --- For addresses that no view answers, named in config/urls.py ------------------------------


def not_found(request, exception=None):
    if request.path.startswith("/api/"):
        detail = f"There is nothing at {request.path}. The docs at /api/docs list what there is."
        return _json(TripProblem("not_found", detail, 404))
    return render(request, "planner/not_found.html", {"road": closed_road()}, status=404)


def bad_request(request, exception=None):
    detail = "This request can’t be read."
    if request.path.startswith("/api/"):
        return _json(TripProblem("bad_request", detail))
    return HttpResponseBadRequest(detail, content_type="text/plain; charset=utf-8")


def server_error(request):
    detail = "Something broke on this side. The error has been logged."
    if request.path.startswith("/api/"):
        return _json(TripProblem("server_error", detail, 500))
    return HttpResponseServerError(detail, content_type="text/plain; charset=utf-8")


def _json(problem: TripProblem) -> JsonResponse:
    return JsonResponse(problem.as_dict(), status=problem.status, content_type=PROBLEM_JSON)
