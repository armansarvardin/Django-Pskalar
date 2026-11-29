from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.auths.views import ACCESS_TOKEN_HEADER, REFRESH_TOKEN_HEADER

User = get_user_model()

STRONG_PASSWORD = 'Kx9!vLq2#pTz'


class UserModelTests(TestCase):
    def test_create_user(self):
        user = User.objects.create_user(
            email='Test@Example.com', password='testpass123',
            first_name='Test', last_name='User',
            phone_number='1234567890', address='123 Test St',
        )
        self.assertEqual(user.email, 'test@example.com')
        self.assertEqual(user.role, User.UserRole.GUEST)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.check_password('testpass123'))

    def test_create_user_without_email_fails(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email='', password='pass')

    def test_create_superuser(self):
        user = User.objects.create_superuser(email='boss@example.com', password='pass')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertEqual(user.role, User.UserRole.OWNER)

    def test_email_is_unique(self):
        User.objects.create_user(email='dup@example.com', password='pass')
        with self.assertRaises(Exception):
            User.objects.create_user(email='dup@example.com', password='pass')

    def test_user_str_with_full_name(self):
        user = User.objects.create_user(
            email='jdoe@example.com', password='pass',
            first_name='John', last_name='Doe',
        )
        self.assertEqual(str(user), 'John Doe')

    def test_user_str_falls_back_to_email(self):
        user = User.objects.create_user(email='jdoe@example.com', password='pass')
        self.assertEqual(str(user), 'jdoe@example.com')

    def test_soft_delete(self):
        user = User.objects.create_user(email='delme@example.com', password='pass')
        user.delete()
        user.refresh_from_db()
        self.assertIsNotNone(user.deleted_at)
        self.assertFalse(user.is_active)

    def test_auth_user_model_is_custom(self):
        self.assertEqual(settings.AUTH_USER_MODEL, 'auths.ClubUser')


class UserAdminTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(email='admin@example.com', password='admin123')
        self.client.force_login(self.superuser)

    def test_user_changelist_loads(self):
        response = self.client.get('/admin/auths/clubuser/')
        self.assertEqual(response.status_code, 200)

    def test_user_add_page_loads(self):
        response = self.client.get('/admin/auths/clubuser/add/')
        self.assertEqual(response.status_code, 200)

    def test_user_change_page_loads(self):
        response = self.client.get(f'/admin/auths/clubuser/{self.superuser.pk}/change/')
        self.assertEqual(response.status_code, 200)


class AuthAPITests(TestCase):
    register_url = '/api/v1/auth/users/register/'
    login_url = '/api/v1/auth/users/login/'
    me_url = '/api/v1/auth/users/me/'
    refresh_url = '/api/v1/auth/token/refresh/'

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='api@example.com', password=STRONG_PASSWORD,
            first_name='Api', last_name='User',
        )

    def login(self, email='api@example.com', password=STRONG_PASSWORD):
        return self.client.post(self.login_url, {'email': email, 'password': password}, format='json')

    def test_register(self):
        response = self.client.post(self.register_url, {
            'email': 'New@Example.com',
            'first_name': 'New',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['email'], 'new@example.com')
        self.assertNotIn('password', response.json())
        self.assertTrue(User.objects.get(email='new@example.com').check_password(STRONG_PASSWORD))

    def test_register_taken_email(self):
        response = self.client.post(self.register_url, {
            'email': 'API@example.com',
            'first_name': 'Other',
            'last_name': 'Person',
            'password': STRONG_PASSWORD,
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json())

    def test_register_weak_password(self):
        response = self.client.post(self.register_url, {
            'email': 'weak@example.com',
            'first_name': 'Weak',
            'last_name': 'Person',
            'password': '123',
        }, format='json')
        self.assertEqual(response.status_code, 400)

    def test_login_returns_tokens_in_headers(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)
        self.assertIn(REFRESH_TOKEN_HEADER, response.headers)
        self.assertEqual(response.json()['email'], 'api@example.com')

    def test_login_wrong_password(self):
        self.assertEqual(self.login(password='nope').status_code, 400)

    def test_login_soft_deleted_user(self):
        self.user.delete()
        self.assertEqual(self.login().status_code, 400)

    def test_me_with_token(self):
        token = self.login().headers[ACCESS_TOKEN_HEADER]
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['email'], 'api@example.com')

    def test_me_requires_auth(self):
        self.assertEqual(self.client.get(self.me_url).status_code, 401)

    def test_me_patch_cannot_change_email_or_role(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch(self.me_url, {
            'first_name': 'Changed',
            'email': 'hacker@example.com',
            'role': User.UserRole.OWNER,
        }, format='json')
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Changed')
        self.assertEqual(self.user.email, 'api@example.com')
        self.assertEqual(self.user.role, User.UserRole.GUEST)

    def test_refresh_from_header(self):
        refresh = self.login().headers[REFRESH_TOKEN_HEADER]
        response = self.client.post(self.refresh_url, HTTP_X_REFRESH_TOKEN=refresh)
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)

    def test_refresh_invalid_token(self):
        response = self.client.post(self.refresh_url, {'refresh': 'garbage'}, format='json')
        self.assertEqual(response.status_code, 401)
