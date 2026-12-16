"""Email verification codes kept in Redis (the default cache)."""
import secrets

from django.core.cache import cache
from django.utils.crypto import constant_time_compare

CODE_LENGTH = 6
CODE_TTL = 10 * 60
MAX_ATTEMPTS = 5
RESEND_COOLDOWN = 60
ATTEMPTS_TTL = CODE_TTL + 60


def code_key(user_id: int) -> str:
    return f'auths:verify:code:{user_id}'


def attempts_key(user_id: int) -> str:
    return f'auths:verify:attempts:{user_id}'


def cooldown_key(user_id: int) -> str:
    return f'auths:verify:cooldown:{user_id}'


def issue_code(user_id: int) -> str:
    """Store a fresh code and reset the attempt counter."""
    code = f'{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}'
    cache.set(attempts_key(user_id), 0, ATTEMPTS_TTL)
    cache.set(code_key(user_id), code, CODE_TTL)
    return code


def check_code(user_id: int, code: str) -> bool:
    """True once for the right code; the code dies after MAX_ATTEMPTS."""
    stored = cache.get(code_key(user_id))
    if stored is None:
        return False
    # incr() raises if the counter is missing (e.g. evicted),
    # so make sure it exists first.
    cache.add(attempts_key(user_id), 0, ATTEMPTS_TTL)
    if cache.incr(attempts_key(user_id)) > MAX_ATTEMPTS:
        forget_code(user_id)
        return False
    if not constant_time_compare(stored, code):
        return False
    forget_code(user_id)
    return True


def forget_code(user_id: int) -> None:
    cache.delete_many([code_key(user_id), attempts_key(user_id)])


def start_cooldown(user_id: int) -> bool:
    """True if a new code may be sent now; False while the cooldown runs."""
    return bool(cache.add(cooldown_key(user_id), 1, RESEND_COOLDOWN))
