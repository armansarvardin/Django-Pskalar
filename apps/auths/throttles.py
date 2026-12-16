from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView


class IPRateThrottle(SimpleRateThrottle):
    """Limit by client IP.

    Counters live in the default cache (Redis). If Redis is down,
    django-redis ignores the error and the limit is not enforced.
    """

    def get_cache_key(self, request: Request, view: APIView) -> str:
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }


class LoginRateThrottle(IPRateThrottle):
    scope = 'auth_login'
    rate = '5/min'


class RegisterRateThrottle(IPRateThrottle):
    scope = 'auth_register'
    rate = '10/hour'


class PasswordRateThrottle(IPRateThrottle):
    """For endpoints that check the current password.

    Used by change password and delete account.
    """

    scope = 'auth_password'
    rate = '5/min'


class VerifyRateThrottle(IPRateThrottle):
    scope = 'auth_verify'
    rate = '10/min'


class ResendCodeRateThrottle(IPRateThrottle):
    scope = 'auth_resend_code'
    rate = '5/hour'
