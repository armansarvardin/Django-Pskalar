
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0001_initial"),
    ]

    # Invoice was removed from 0001_initial.
    # Keep this migration as a no-op because auths.0003
    # depends on finance.0002.
    operations = []
