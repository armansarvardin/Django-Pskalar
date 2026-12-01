from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from .decorators import throttle
from .middleware import language_key
from .models import Console, ConsolePrice, Rental
from .tasks import expire_uncollected


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class EndtermTests(APITestCase):
    def setUp(self):
        cache.clear()
        user = get_user_model()
        self.owner = user.objects.create_user(email="owner@example.test")
        self.other = user.objects.create_user(email="other@example.test")
        self.staff = user.objects.create_user(email="desk@example.test", is_staff=True)
        self.client.force_authenticate(self.owner)
        self.console = Console.objects.create(
            name="Studio",
            name_ru="Студия",
            name_kk="Студия залы",
            platform=Console.Platform.PS5,
            serial_number="ST-01",
        )
        self.price = ConsolePrice.objects.create(
            console=self.console, name="Hour", duration_minutes=60, price=1200
        )
        self.line = {"console": self.console.pk, "pricing": self.price.pk}
        self.now = timezone.now()
        self.body = {"items": [self.line], "end_at": (self.now + timedelta(hours=2)).isoformat()}

    def test_reservation_items_and_pickup(self):
        body = {**self.body, "start_at": (self.now + timedelta(minutes=5)).isoformat()}
        reservation = self.client.post("/api/v1/rental/rentals/reserve/", body, format="json")
        self.assertEqual(reservation.status_code, 201, reservation.data)
        pk = reservation.data["id"]
        item_url = f"/api/v1/rental/rental-items/{reservation.data['items'][0]['id']}/"
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(item_url).status_code, 404)
        foreign = self.client.post(
            "/api/v1/rental/rental-items/", {"rental": pk, **self.line}, format="json"
        )
        self.assertEqual(foreign.status_code, 404)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.delete(item_url).status_code, 400)
        pickup = f"/api/v1/rental/rentals/{pk}/pickup/"
        self.assertEqual(self.client.post(pickup).status_code, 403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(pickup).status_code, 400)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(minutes=6)):
            self.assertEqual(self.client.post(pickup).data["status"], Rental.Status.ACTIVE)
        self.console.refresh_from_db()
        self.assertEqual(self.console.status, Console.Status.TAKEN)

    def test_return_releases_console_and_enqueues_one_receipt(self):
        with patch("apps.rental.views.send_confirmation.delay") as confirmation:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post("/api/v1/rental/rentals/", self.body, format="json")
        pk = response.data["id"]
        confirmation.assert_called_once_with(pk)
        self.client.force_authenticate(self.staff)
        with patch("apps.rental.views.send_receipt.delay") as receipt:
            with self.captureOnCommitCallbacks(execute=True):
                url = f"/api/v1/rental/rentals/{pk}/return/"
                self.assertEqual(self.client.post(url).data["status"], Rental.Status.COMPLETED)
                self.assertEqual(self.client.post(url).status_code, 400)
        receipt.assert_called_once_with(pk)
        self.console.refresh_from_db()
        self.assertEqual(self.console.status, Console.Status.AVAILABLE)

    def test_expiry_never_returns_a_console_that_was_handed_out(self):
        for status in (Rental.Status.PENDING, Rental.Status.ACTIVE):
            Rental.objects.create(
                customer=self.owner,
                status=status,
                start_at=self.now - timedelta(days=1),
                end_at=self.now - timedelta(minutes=1),
            )
        self.assertEqual(expire_uncollected(), 1)
        self.assertEqual(expire_uncollected(), 0)
        self.assertEqual(Rental.objects.filter(status=Rental.Status.ACTIVE).count(), 1)

    def test_admin_role_can_handle_walk_in_without_email_or_user(self):
        self.staff.is_staff = False
        self.staff.role = self.staff.UserRole.ADMIN
        self.staff.save(update_fields=["is_staff", "role"])
        self.client.force_authenticate(self.staff)
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            response = self.client.post(
                "/api/v1/rental/rentals/", {**self.body, "customer_name": "Walk-in customer"}, format="json"
            )
            self.assertEqual(response.status_code, 201, response.data)
            self.assertIsNone(response.data["customer"])
            self.assertEqual(response.data["customer_name"], "Walk-in customer")
            url = f"/api/v1/rental/rentals/{response.data['id']}/"
            self.assertEqual(self.client.post(url + "return/").status_code, 200)
        self.assertEqual(callbacks, [])
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_console_detail_filters_nested_prices(self):
        inactive = ConsolePrice.objects.create(
            console=self.console, name="Day", duration_minutes=1440, price=9000, is_active=False,
        )
        url = f"/api/v1/rental/consoles/{self.console.pk}/"
        response = self.client.get(url)
        self.assertEqual([row["id"] for row in response.data["prices"]], [self.price.pk])
        self.client.force_authenticate(self.staff)
        response = self.client.get(url)
        self.assertEqual({row["id"] for row in response.data["prices"]}, {self.price.pk, inactive.pk})
        inactive.delete()
        response = self.client.get(url)
        self.assertEqual([row["id"] for row in response.data["prices"]], [self.price.pk])

    def test_profile_language_overrides_header_and_invalidates_cached_value(self):
        self.client.force_authenticate(None)
        token = RefreshToken.for_user(self.owner).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_ACCEPT_LANGUAGE="ru")
        url = f"/api/v1/rental/consoles/{self.console.pk}/"
        self.assertEqual(self.client.get(url)["Content-Language"], "en")
        key = language_key(self.owner.pk)
        self.assertEqual(cache.get(key), "en")
        with self.captureOnCommitCallbacks(execute=True):
            result = self.client.patch(
                "/api/v1/rental/rentals/language/", {"preferred_language": "kk"}, format="json"
            )
        self.assertEqual(result.status_code, 200)
        self.assertIsNone(cache.get(key))
        result = self.client.get(url)
        self.assertEqual((result["Content-Language"], result.data["name"]), ("kk", "Студия залы"))
        self.assertEqual(result.data["status_label"], "Қолжетімді")
        self.assertEqual(cache.get(key), "kk")
        missing = self.client.get("/api/v1/rental/rentals/999999/")
        self.assertEqual(missing.status_code, 404)
        self.assertNotIn("No Rental", str(missing.data["detail"]))

    def test_rate_limit_scopes_and_periods(self):
        factory = RequestFactory()

        def endpoint(view, request):
            return Response()

        def request(user, ip):
            req = factory.get("/", REMOTE_ADDR=ip)
            req.user = user
            return req

        with patch("django_ratelimit.core.time.time", return_value=120):
            for scope, rate in (("user", "1/m"), ("ip", "1/s"), ("user_or_ip", "1/m")):
                cache.clear()
                limited = throttle(rate, scope)(endpoint)
                self.assertEqual(limited(None, request(self.owner, "127.0.0.1")).status_code, 200)
                same_ip = limited(None, request(self.other, "127.0.0.1"))
                self.assertEqual(same_ip.status_code, 429 if scope == "ip" else 200)
                blocked = limited(None, request(self.owner, "127.0.0.1"))
                self.assertEqual(blocked.status_code, 429)
                self.assertGreaterEqual(int(blocked["Retry-After"]), 1)
                if scope == "user_or_ip":
                    guest = request(AnonymousUser(), "127.0.0.2")
                    self.assertEqual(limited(None, guest).status_code, 200)
                    self.assertEqual(limited(None, guest).status_code, 429)
