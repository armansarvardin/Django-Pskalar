from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.auths import verification
from apps.auths.serializers import (
    INVALID_CREDENTIALS_ERROR,
    RegisterSerializer,
)
from apps.auths.tasks import purge_unverified_users, send_verification_code
from apps.auths.views import ACCESS_TOKEN_HEADER, REFRESH_TOKEN_HEADER
from settings.celery import app as celery_app

# Throttling and email codes live in the cache;
# tests use a local one instead of Redis.
LOCMEM_CACHE = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
}
LOCMEM_MAILERS = {
    'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'},
}

User = get_user_model()

STRONG_PASSWORD = 'Kx9!vLq2#pTz'
NEW_PASSWORD = 'Zq7!mWv4#rTy'


class UserModelTests(TestCase):
    def test_create_user(self) -> None:
        user = User.objects.create_user(
            email='Test@Example.com', password='testpass123',
            first_name='Test', last_name='User',
            phone_number='1234567890', address='123 Test St',
        )
        self.assertEqual(user.email, 'test@example.com')
        self.assertEqual(user.role, User.UserRole.GUEST)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.check_password('testpass123'))

    def test_create_user_without_email_fails(self) -> None:
        with self.assertRaises(ValueError):
            User.objects.create_user(email='', password='pass')

    def test_create_superuser(self) -> None:
        user = User.objects.create_superuser(
            email='boss@example.com', password='pass',
        )
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertEqual(user.role, User.UserRole.OWNER)

    def test_email_is_unique(self) -> None:
        User.objects.create_user(email='dup@example.com', password='pass')
        with self.assertRaises(Exception):
            User.objects.create_user(email='dup@example.com', password='pass')

    def test_user_str_with_full_name(self) -> None:
        user = User.objects.create_user(
            email='jdoe@example.com', password='pass',
            first_name='John', last_name='Doe',
        )
        self.assertEqual(str(user), 'John Doe')

    def test_user_str_falls_back_to_email(self) -> None:
        user = User.objects.create_user(
            email='jdoe@example.com', password='pass',
        )
        self.assertEqual(str(user), 'jdoe@example.com')

    def test_soft_delete(self) -> None:
        user = User.objects.create_user(
            email='delme@example.com', password='pass',
        )
        updated_before = user.updated_at
        self.assertEqual(user.delete(), (1, {'auths.ClubUser': 1}))
        user.refresh_from_db()
        self.assertIsNotNone(user.deleted_at)
        self.assertFalse(user.is_active)
        self.assertGreater(user.updated_at, updated_before)

    def test_restore(self) -> None:
        user = User.objects.create_user(
            email='back@example.com', password='pass',
        )
        user.delete()
        user.restore()
        user.refresh_from_db()
        self.assertIsNone(user.deleted_at)
        self.assertTrue(user.is_active)

    def test_queryset_soft_delete_deactivates(self) -> None:
        User.objects.create_user(email='a@example.com', password='pass')
        User.objects.create_user(email='b@example.com', password='pass')
        emails = ['a@example.com', 'b@example.com']
        self.assertEqual(
            User.objects.filter(email__in=emails).soft_delete(), 2,
        )
        self.assertEqual(User.objects.deleted().count(), 2)
        self.assertFalse(
            User.objects.deleted().filter(is_active=True).exists(),
        )
        self.assertEqual(User.objects.alive().count(), 0)

    def test_auth_user_model_is_custom(self) -> None:
        self.assertEqual(settings.AUTH_USER_MODEL, 'auths.ClubUser')


class UserAdminTests(TestCase):
    changelist_url = '/admin/auths/clubuser/'

    def setUp(self) -> None:
        self.superuser = User.objects.create_superuser(
            email='admin@example.com', password='admin123',
        )
        self.client.force_login(self.superuser)

    def test_user_changelist_loads(self) -> None:
        response = self.client.get(self.changelist_url)
        self.assertEqual(response.status_code, 200)

    def test_user_add_page_loads(self) -> None:
        response = self.client.get(f'{self.changelist_url}add/')
        self.assertEqual(response.status_code, 200)

    def test_user_change_page_loads(self) -> None:
        response = self.client.get(
            f'{self.changelist_url}{self.superuser.pk}/change/',
        )
        self.assertEqual(response.status_code, 200)

    def test_bulk_delete_is_soft(self) -> None:
        user = User.objects.create_user(
            email='bulk@example.com', password='pass',
        )
        response = self.client.post(self.changelist_url, {
            'action': 'delete_selected',
            '_selected_action': [user.pk],
            'post': 'yes',
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertIsNotNone(user.deleted_at)
        self.assertFalse(user.is_active)

    def test_restore_action(self) -> None:
        user = User.objects.create_user(
            email='restore@example.com', password='pass',
        )
        user.delete()
        self.client.post(self.changelist_url, {
            'action': 'restore_users', '_selected_action': [user.pk],
        })
        user.refresh_from_db()
        self.assertIsNone(user.deleted_at)
        self.assertTrue(user.is_active)


@override_settings(CACHES=LOCMEM_CACHE)
class AuthAPITests(TestCase):
    register_url = '/api/v1/auth/users/register/'
    login_url = '/api/v1/auth/users/login/'
    logout_url = '/api/v1/auth/users/logout/'
    me_url = '/api/v1/auth/users/me/'
    password_url = '/api/v1/auth/users/me/password/'
    refresh_url = '/api/v1/auth/token/refresh/'

    def setUp(self) -> None:
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='api@example.com', password=STRONG_PASSWORD,
            first_name='Api', last_name='User',
        )

    def login(
        self,
        email: str = 'api@example.com',
        password: str = STRONG_PASSWORD,
    ) -> Response:
        return self.client.post(
            self.login_url,
            {'email': email, 'password': password},
            format='json',
        )

    def change_password(self, old: str, new: str) -> Response:
        return self.client.post(
            self.password_url,
            {'old_password': old, 'new_password': new},
            format='json',
        )

    def test_register(self) -> None:
        response = self.client.post(self.register_url, {
            'email': 'New@Example.com',
            'first_name': 'New',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['email'], 'new@example.com')
        self.assertNotIn('password', response.json())
        user = User.objects.get(email='new@example.com')
        self.assertTrue(user.check_password(STRONG_PASSWORD))

    def test_register_taken_email(self) -> None:
        response = self.client.post(self.register_url, {
            'email': 'API@example.com',
            'first_name': 'Other',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json())

    def test_register_weak_password(self) -> None:
        response = self.client.post(self.register_url, {
            'email': 'weak@example.com',
            'first_name': 'Weak',
            'last_name': 'Person',
            'password': '123',
        }, format='json')
        self.assertEqual(response.status_code, 400)

    def test_login_returns_tokens_in_headers(self) -> None:
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)
        self.assertIn(REFRESH_TOKEN_HEADER, response.headers)
        self.assertEqual(response.json()['email'], 'api@example.com')

    def test_register_optional_fields(self) -> None:
        response = self.client.post(self.register_url, {
            'email': 'opt@example.com',
            'first_name': 'Opt',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
            'phone_number': '+998901234567',
            'preferred_language': 'kk',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email='opt@example.com')
        self.assertEqual(user.phone_number, '+998901234567')
        self.assertEqual(user.preferred_language, 'kk')

    def test_register_race_returns_400(self) -> None:
        # Simulate a second request that passed validate_email
        # before the first one saved.
        with patch.object(
            RegisterSerializer,
            'validate_email',
            lambda self, value: value.lower(),
        ):
            response = self.client.post(self.register_url, {
                'email': 'api@example.com',
                'first_name': 'Dup',
                'last_name': 'Person',
                'password': STRONG_PASSWORD,
            }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json())

    def test_login_wrong_password(self) -> None:
        response = self.login(password='nope')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()['detail'], str(INVALID_CREDENTIALS_ERROR),
        )

    def test_login_unknown_email_looks_the_same(self) -> None:
        response = self.login(email='nobody@example.com')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()['detail'], str(INVALID_CREDENTIALS_ERROR),
        )

    def test_login_soft_deleted_user(self) -> None:
        self.user.delete()
        self.assertEqual(self.login().status_code, 401)

    def test_login_is_throttled(self) -> None:
        for _ in range(5):
            self.assertEqual(self.login(password='nope').status_code, 401)
        self.assertEqual(self.login().status_code, 429)

    def test_logout_revokes_refresh(self) -> None:
        refresh = self.login().headers[REFRESH_TOKEN_HEADER]
        logout = self.client.post(
            self.logout_url, HTTP_X_REFRESH_TOKEN=refresh,
        )
        self.assertEqual(logout.status_code, 204)
        reuse = self.client.post(
            self.refresh_url, HTTP_X_REFRESH_TOKEN=refresh,
        )
        self.assertEqual(reuse.status_code, 401)
        again = self.client.post(
            self.logout_url, {'refresh': refresh}, format='json',
        )
        self.assertEqual(again.status_code, 401)

    def test_logout_needs_token(self) -> None:
        self.assertEqual(self.client.post(self.logout_url).status_code, 400)
        garbage = self.client.post(
            self.logout_url, {'refresh': 'garbage'}, format='json',
        )
        self.assertEqual(garbage.status_code, 401)

    def test_change_password(self) -> None:
        old_refresh = self.login().headers[REFRESH_TOKEN_HEADER]
        self.client.force_authenticate(self.user)
        wrong = self.change_password('nope', NEW_PASSWORD)
        self.assertEqual(wrong.status_code, 400)
        weak = self.change_password(STRONG_PASSWORD, 'password')
        self.assertEqual(weak.status_code, 400)
        self.assertIn('new_password', weak.json())
        response = self.change_password(STRONG_PASSWORD, NEW_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)
        old = self.client.post(
            self.refresh_url, HTTP_X_REFRESH_TOKEN=old_refresh,
        )
        self.assertEqual(old.status_code, 401)
        self.client.force_authenticate(None)
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login(password=NEW_PASSWORD).status_code, 200)

    def test_delete_me(self) -> None:
        refresh = self.login().headers[REFRESH_TOKEN_HEADER]
        self.client.force_authenticate(self.user)
        wrong = self.client.delete(
            self.me_url, {'password': 'nope'}, format='json',
        )
        self.assertEqual(wrong.status_code, 400)
        right = self.client.delete(
            self.me_url, {'password': STRONG_PASSWORD}, format='json',
        )
        self.assertEqual(right.status_code, 204)
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.deleted_at)
        self.assertFalse(self.user.is_active)
        self.client.force_authenticate(None)
        self.assertEqual(self.login().status_code, 401)
        reuse = self.client.post(
            self.refresh_url, HTTP_X_REFRESH_TOKEN=refresh,
        )
        self.assertEqual(reuse.status_code, 401)

    def test_me_with_token(self) -> None:
        token = self.login().headers[ACCESS_TOKEN_HEADER]
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['email'], 'api@example.com')

    def test_me_requires_auth(self) -> None:
        self.assertEqual(self.client.get(self.me_url).status_code, 401)

    def test_me_patch_cannot_change_email_or_role(self) -> None:
        self.client.force_authenticate(self.user)
        response = self.client.patch(self.me_url, {
            'first_name': 'Changed',
            'email': 'hacker@example.com',
            'role': User.UserRole.OWNER,
        }, format='json')
        self.assertEqual(response.status_code, 200)
        # The answer is the full read view, not just the editable fields.
        self.assertEqual(response.json()['email'], 'api@example.com')
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Changed')
        self.assertEqual(self.user.email, 'api@example.com')
        self.assertEqual(self.user.role, User.UserRole.GUEST)

    def test_refresh_from_header(self) -> None:
        refresh = self.login().headers[REFRESH_TOKEN_HEADER]
        response = self.client.post(
            self.refresh_url, HTTP_X_REFRESH_TOKEN=refresh,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)

    def test_refresh_invalid_token(self) -> None:
        response = self.client.post(
            self.refresh_url, {'refresh': 'garbage'}, format='json',
        )
        self.assertEqual(response.status_code, 401)

    def test_api_messages_follow_accept_language(self) -> None:
        response = self.client.post(
            self.login_url,
            {'email': 'api@example.com', 'password': 'nope'},
            format='json',
            HTTP_ACCEPT_LANGUAGE='ru',
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()['detail'], 'Неверный адрес эл. почты или пароль',
        )


@override_settings(CACHES=LOCMEM_CACHE, MAILERS=LOCMEM_MAILERS)
class EmailVerificationTests(TestCase):
    register_url = '/api/v1/auth/users/register/'
    login_url = '/api/v1/auth/users/login/'
    verify_url = '/api/v1/auth/users/verify/'
    resend_url = '/api/v1/auth/users/verify/resend/'

    def setUp(self) -> None:
        cache.clear()
        self.client = APIClient()

    def register(self, **extra: Any) -> Response:
        data = {
            'email': 'new@example.com',
            'first_name': 'New',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
            **extra,
        }
        with patch('apps.auths.views.send_verification_code.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    self.register_url, data, format='json',
                )
        self.delay = delay
        return response

    def verify(self, code: str) -> Response:
        return self.client.post(
            self.verify_url,
            {'email': 'new@example.com', 'code': code},
            format='json',
        )

    def login(self) -> Response:
        return self.client.post(
            self.login_url,
            {'email': 'new@example.com', 'password': STRONG_PASSWORD},
            format='json',
        )

    def test_register_queues_email_after_commit(self) -> None:
        response = self.register()
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email='new@example.com')
        self.assertFalse(user.is_email_verified)
        self.delay.assert_called_once_with(user.pk)

    def test_unverified_user_cannot_log_in(self) -> None:
        self.register()
        self.assertEqual(self.login().status_code, 403)

    def test_right_code_verifies_and_allows_login(self) -> None:
        self.register()
        user = User.objects.get(email='new@example.com')
        code = verification.issue_code(user.pk)
        response = self.verify(code)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['is_email_verified'])
        self.assertEqual(self.login().status_code, 200)
        # A used code cannot be used again.
        self.assertEqual(self.verify(code).status_code, 400)

    def test_code_dies_after_too_many_attempts(self) -> None:
        self.register()
        user = User.objects.get(email='new@example.com')
        code = verification.issue_code(user.pk)
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(verification.MAX_ATTEMPTS):
            self.assertEqual(self.verify(wrong).status_code, 400)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_resend_respects_cooldown_and_hides_accounts(self) -> None:
        self.register()
        with patch('apps.auths.views.send_verification_code.delay') as delay:
            in_cooldown = self.client.post(
                self.resend_url, {'email': 'new@example.com'}, format='json',
            )
            unknown = self.client.post(
                self.resend_url, {'email': 'nobody@example.com'},
                format='json',
            )
        self.assertEqual(in_cooldown.status_code, 202)
        self.assertEqual(unknown.status_code, 202)
        self.assertEqual(in_cooldown.json(), unknown.json())
        delay.assert_not_called()

    def test_email_is_sent_in_users_language(self) -> None:
        self.register(preferred_language='ru')
        user = User.objects.get(email='new@example.com')
        send_verification_code.run(user.pk)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].subject, 'Ваш код подтверждения PSkalar',
        )
        self.assertIn('Ваш код подтверждения PSkalar:', mail.outbox[0].body)
        self.assertIsNotNone(cache.get(verification.code_key(user.pk)))

    def test_purge_deletes_only_old_unverified_accounts(self) -> None:
        self.register()
        old = User.objects.get(email='new@example.com')
        User.objects.filter(pk=old.pk).update(
            date_joined=timezone.now() - timedelta(days=2),
        )
        fresh = User.objects.create_user(
            email='fresh@example.com', password=STRONG_PASSWORD,
            is_email_verified=False,
        )
        verified = User.objects.create_user(
            email='verified@example.com', password=STRONG_PASSWORD,
        )
        User.objects.filter(pk=verified.pk).update(
            date_joined=timezone.now() - timedelta(days=2),
        )
        self.assertEqual(purge_unverified_users.run(), 1)
        self.assertFalse(User.objects.filter(pk=old.pk).exists())
        self.assertTrue(User.objects.filter(pk=fresh.pk).exists())
        self.assertTrue(User.objects.filter(pk=verified.pk).exists())

    def test_purge_is_in_beat_schedule(self) -> None:
        tasks = {
            entry['task'] for entry in celery_app.conf.beat_schedule.values()
        }
        self.assertIn('auths.purge_unverified_users', tasks)
