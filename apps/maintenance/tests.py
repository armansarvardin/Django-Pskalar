from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from redis.exceptions import ConnectionError

from apps.maintenance.middleware import MaintenanceLanguageMiddleware
from apps.maintenance.models import MaintenanceProfile, MaintenanceTicket
from apps.maintenance.tasks import (
    send_maintenance_assignment_notification,
    send_overdue_maintenance_reminders,
    send_ticket_created_notification,
)
from apps.rental.models import Console


User = get_user_model()


class MaintenanceTicketTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            email='staff@example.com',
            password='test-password',
        )
        self.console = Console.objects.create(
            name='PS5 Unit 1',
            platform=Console.Platform.PS5,
            serial_number='MAINT-001',
        )
        self.client.force_login(self.user)
        redis_eval_patcher = patch(
            'apps.maintenance.rate_limiting.redis_client.eval',
            return_value=1,
        )
        redis_eval_patcher.start()
        self.addCleanup(redis_eval_patcher.stop)
        redis_retry_patcher = patch(
            'apps.maintenance.middleware._redis_retry_after',
            0.0,
        )
        redis_retry_patcher.start()
        self.addCleanup(redis_retry_patcher.stop)
        language_cache_patcher = patch(
            'django_redis.cache.RedisCache.get',
            return_value=None,
        )
        language_cache_patcher.start()
        self.addCleanup(language_cache_patcher.stop)
        language_cache_set_patcher = patch(
            'django_redis.cache.RedisCache.set',
            return_value=True,
        )
        language_cache_set_patcher.start()
        self.addCleanup(language_cache_set_patcher.stop)
        preference_cache_set_patcher = patch(
            'django_redis.cache.RedisCache.set',
            return_value=True,
        )
        preference_cache_set_patcher.start()
        self.addCleanup(preference_cache_set_patcher.stop)
        preference_cache_delete_patcher = patch(
            'django_redis.cache.RedisCache.delete',
            return_value=True,
        )
        preference_cache_delete_patcher.start()
        self.addCleanup(preference_cache_delete_patcher.stop)

    def test_ticket_defaults_and_string(self) -> None:
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Controller will not connect',
            description='The controller disconnects during play.',
            reported_by=self.user,
        )

        self.assertEqual(ticket.status, MaintenanceTicket.Status.OPEN)
        self.assertEqual(ticket.priority, MaintenanceTicket.Priority.NORMAL)
        expected_label = (
            f'Ticket #{ticket.pk}: Controller will not connect'
        )
        self.assertEqual(str(ticket), expected_label)

    def test_create_ticket_records_signed_in_reporter(self) -> None:
        with patch(
            'apps.maintenance.views.send_ticket_created_notification.delay',
        ) as send_notification:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    '/api/v1/maintenance/tickets/',
                    {
                        'console': self.console.pk,
                        'title': 'HDMI port check',
                        'description': 'The picture sometimes disappears.',
                        'priority': MaintenanceTicket.Priority.HIGH,
                        'translations': {
                            'ru': {
                                'title': 'Проверить порт HDMI',
                                'description': 'Изображение иногда пропадает.',
                            },
                            'kk': {
                                'title': 'HDMI портын тексеру',
                                'description': 'Сурет кейде жоғалып кетеді.',
                            },
                        },
                    },
                    content_type='application/json',
                )

        self.assertEqual(response.status_code, 201)
        ticket = MaintenanceTicket.objects.get()
        self.assertEqual(ticket.reported_by, self.user)
        self.assertEqual(ticket.priority, MaintenanceTicket.Priority.HIGH)
        send_notification.assert_called_once_with(ticket.pk)

    def test_ticket_can_be_updated_and_soft_deleted(self) -> None:
        self.grant_permission('change_maintenanceticket')
        self.grant_permission('close_maintenance_tickets')
        self.grant_permission('delete_maintenanceticket')
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Inspect controller',
            description='Check the left stick.',
            reported_by=self.user,
        )
        detail_url = f'/api/v1/maintenance/tickets/{ticket.pk}/'

        update_response = self.client.patch(detail_url, {
            'status': MaintenanceTicket.Status.COMPLETED,
            'resolution_notes': 'Cleaned and tested the controller.',
            'translations': {
                'ru': {
                    'resolution_notes': 'Очищен и протестирован контроллер.',
                },
                'kk': {
                    'resolution_notes': 'Контроллер тазаланып, тексерілді.',
                },
            },
        }, content_type='application/json')
        self.assertEqual(update_response.status_code, 200)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.deleted_at)
        self.assertEqual(
            self.client.get('/api/v1/maintenance/tickets/').data['count'],
            0,
        )

    def test_user_only_sees_tickets_they_reported_or_are_assigned(self) -> None:
        other_user = User.objects.create_user(
            email='other@example.com',
            password='test-password',
        )
        MaintenanceTicket.objects.create(
            console=self.console,
            title='My ticket',
            description='Reported by this user.',
            reported_by=self.user,
        )
        other_ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Other ticket',
            description='Reported by another user.',
            reported_by=other_user,
        )

        response = self.client.get('/api/v1/maintenance/tickets/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertNotEqual(response.data['results'][0]['id'], other_ticket.pk)

    def test_assigned_technician_needs_permissions_to_assign_or_close(self) -> None:
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Inspect console',
            description='Check the power button.',
            assigned_to=self.user,
        )
        detail_url = f'/api/v1/maintenance/tickets/{ticket.pk}/'

        assign_response = self.client.patch(
            detail_url,
            {'assigned_to': self.user.pk},
            content_type='application/json',
        )
        close_response = self.client.patch(
            detail_url,
            {'status': MaintenanceTicket.Status.COMPLETED},
            content_type='application/json',
        )

        self.assertEqual(assign_response.status_code, 403)
        self.assertEqual(close_response.status_code, 403)

    def test_api_requires_authentication(self) -> None:
        self.client.logout()

        response = self.client.get('/api/v1/maintenance/tickets/')

        self.assertEqual(response.status_code, 401)

    def test_preferred_language_profile_supports_crud(self) -> None:
        create_response = self.client.post(
            '/api/v1/maintenance/preferences/',
            {'preferred_language': MaintenanceProfile.Language.RUSSIAN},
        )
        profile = MaintenanceProfile.objects.get(user=self.user)
        detail_url = f'/api/v1/maintenance/preferences/{profile.pk}/'

        update_response = self.client.patch(
            detail_url,
            {'preferred_language': MaintenanceProfile.Language.KAZAKH},
            content_type='application/json',
        )
        delete_response = self.client.delete(detail_url)

        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(MaintenanceProfile.objects.filter(pk=profile.pk).exists())

    def test_ticket_response_uses_profile_language_and_text(self) -> None:
        MaintenanceProfile.objects.create(
            user=self.user,
            preferred_language=MaintenanceProfile.Language.RUSSIAN,
        )
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Controller problem',
            description='The controller disconnects.',
            reported_by=self.user,
            translations={
                'ru': {
                    'title': 'Проблема с контроллером',
                    'description': 'Контроллер отключается.',
                },
                'kk': {
                    'title': 'Контроллер мәселесі',
                    'description': 'Контроллер ажырап қалады.',
                },
            },
        )

        response = self.client.get('/api/v1/maintenance/tickets/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Language'], 'ru')
        self.assertEqual(
            response.data['results'][0]['title'],
            'Проблема с контроллером',
        )
        self.assertEqual(response.data['results'][0]['status_display'], 'Открыта')
        self.assertEqual(response.data['results'][0]['id'], ticket.pk)

    def test_language_middleware_logs_and_uses_database_if_redis_fails(self) -> None:
        request = RequestFactory().get('/')
        request.user = self.user
        middleware = MaintenanceLanguageMiddleware(
            lambda _request: HttpResponse()
        )

        with self.assertLogs('apps.maintenance.middleware', level='WARNING'):
            with patch(
                'django_redis.cache.RedisCache.get',
                side_effect=ConnectionError('Redis is unavailable'),
            ) as redis_get:
                first_response = middleware(request)
                second_response = middleware(request)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(redis_get.call_count, 1)

    def test_create_rate_limit_returns_too_many_requests(self) -> None:
        with patch(
            'apps.maintenance.rate_limiting.redis_client.eval',
            return_value=6,
        ):
            response = self.client.post('/api/v1/maintenance/tickets/', {
                'console': self.console.pk,
                'title': 'Too many requests',
                'description': 'This request exceeds the test limit.',
            })

        self.assertEqual(response.status_code, 429)

    def test_create_requires_all_supported_text_translations(self) -> None:
        response = self.client.post(
            '/api/v1/maintenance/tickets/',
            {
                'console': self.console.pk,
                'title': 'Missing translations',
                'description': 'The ticket has no translated text.',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('translations', response.data)

    def test_rate_limit_reports_redis_unavailable(self) -> None:
        from redis.exceptions import ConnectionError

        with patch(
            'apps.maintenance.rate_limiting.redis_client.eval',
            side_effect=ConnectionError('Redis is unavailable'),
        ):
            response = self.client.post('/api/v1/maintenance/tickets/', {
                'console': self.console.pk,
                'title': 'Redis unavailable',
                'description': 'The request should not bypass rate limiting.',
            })

        self.assertEqual(response.status_code, 503)

    def test_ticket_is_available_in_admin(self) -> None:
        admin_user = User.objects.create_superuser(
            email='admin@example.com',
            password='admin-password',
        )
        self.client.force_login(admin_user)

        response = self.client.get('/admin/maintenance/maintenanceticket/')

        self.assertEqual(response.status_code, 200)

    @override_settings(
        MAILERS={
            'default': {
                'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
            },
        },
    )
    def test_created_ticket_task_emails_maintenance_managers(self) -> None:
        manager = User.objects.create_user(
            email='owner@example.com',
            password='test-password',
            role=User.UserRole.OWNER,
        )
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='HDMI port check',
            description='The screen goes black.',
        )

        sent_count = send_ticket_created_notification.run(ticket.pk)

        self.assertEqual(sent_count, 1)
        self.assertEqual(mail.outbox[0].to, [manager.email])

    @override_settings(
        MAILERS={
            'default': {
                'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
            },
        },
    )
    def test_assignment_task_emails_assigned_technician(self) -> None:
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Inspect controller',
            description='Check the left stick.',
            assigned_to=self.user,
        )

        sent_count = send_maintenance_assignment_notification.run(ticket.pk)

        self.assertEqual(sent_count, 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])

    @override_settings(
        MAILERS={
            'default': {
                'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
            },
        },
    )
    def test_periodic_task_reminds_only_once_per_day(self) -> None:
        ticket = MaintenanceTicket.objects.create(
            console=self.console,
            title='Repair console',
            description='The console overheats.',
            assigned_to=self.user,
        )
        MaintenanceTicket.objects.filter(pk=ticket.pk).update(
            created_at=timezone.now() - timedelta(days=2),
        )

        first_run = send_overdue_maintenance_reminders.run()
        second_run = send_overdue_maintenance_reminders.run()

        self.assertEqual(first_run, 1)
        self.assertEqual(second_run, 0)
        self.assertEqual(len(mail.outbox), 1)
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.last_reminder_sent_at)

    def grant_permission(self, codename: str) -> None:
        permission = Permission.objects.get(
            content_type__app_label='maintenance',
            codename=codename,
        )
        self.user.user_permissions.add(permission)
