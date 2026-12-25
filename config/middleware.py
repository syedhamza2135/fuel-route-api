from django.http import HttpResponse

EVERY_SITE = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Expose-Headers": "Server-Timing, Retry-After",
}
BEFORE_IT_ASKS = EVERY_SITE | {
    "Access-Control-Allow-Methods": "GET, POST",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
}


def open_api(get_response):
    """Lets a page on any other site call the API. It has no users, so there is nothing to steal."""

    def middleware(request):
        if not request.path.startswith("/api/"):
            return get_response(request)
        if request.method == "OPTIONS" and "Access-Control-Request-Method" in request.headers:
            return HttpResponse(status=204, headers=BEFORE_IT_ASKS)
        response = get_response(request)
        for name, value in EVERY_SITE.items():
            response[name] = value
        return response

    return middleware
