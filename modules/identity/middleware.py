from django.http import JsonResponse

from .throttle import allow_login


class AdminLoginThrottle:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path == "/admin/login/":
            phone = request.POST.get("username", "").strip()
            if not allow_login(request, phone):
                return JsonResponse(
                    {"detail": "تلاش بیش از حد؛ ۱۵ دقیقه بعد دوباره امتحان کنید"}, status=429
                )
        return self.get_response(request)
