from django.test import TestCase

from apps.rental.models import Console


class SoftDeleteTests(TestCase):
    """AbstractBaseModel behaviour, checked on a model from another app."""

    def make(self, serial: str) -> Console:
        return Console.objects.create(name=serial, platform=Console.Platform.PS5, serial_number=serial)

    def test_delete_is_soft_and_bumps_updated_at(self):
        console = self.make('SN-1')
        updated_before = console.updated_at
        self.assertEqual(console.delete(), (1, {'rental.Console': 1}))
        console.refresh_from_db()
        self.assertIsNotNone(console.deleted_at)
        self.assertGreater(console.updated_at, updated_before)

    def test_restore(self):
        console = self.make('SN-2')
        console.delete()
        console.restore()
        console.refresh_from_db()
        self.assertIsNone(console.deleted_at)

    def test_queryset_helpers(self):
        self.make('SN-3')
        self.make('SN-4').delete()
        self.assertEqual(Console.objects.alive().count(), 1)
        self.assertEqual(Console.objects.deleted().count(), 1)
        self.assertEqual(Console.objects.all().soft_delete(), 1)
        self.assertEqual(Console.objects.alive().count(), 0)

    def test_queryset_delete_stays_real(self):
        # seed_data --flush relies on this.
        self.make('SN-5')
        Console.objects.all().delete()
        self.assertFalse(Console.objects.exists())
