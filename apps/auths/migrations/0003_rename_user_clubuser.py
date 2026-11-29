from django.db import migrations


def rename_legacy_tables(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        tables = connection.introspection.table_names(cursor)
    if 'auths_user' not in tables:
        return

    model = apps.get_model('auths', 'ClubUser')
    schema_editor.alter_db_table(model, 'auths_user', model._meta.db_table)

    for field_name in ('groups', 'user_permissions'):
        through = model._meta.get_field(field_name).remote_field.through
        old_table = f'auths_user_{field_name}'
        if old_table in tables:
            schema_editor.alter_db_table(through, old_table, through._meta.db_table)
        new_field = through._meta.get_field('clubuser')
        old_field = new_field.clone()
        old_field.set_attributes_from_name('user')
        old_field.model = through
        old_field.remote_field.model = new_field.remote_field.model
        schema_editor.alter_field(through, old_field, new_field)

    ContentType = apps.get_model('contenttypes', 'ContentType')
    db_alias = connection.alias
    if not ContentType.objects.using(db_alias).filter(app_label='auths', model='clubuser').exists():
        ContentType.objects.using(db_alias).filter(app_label='auths', model='user').update(model='clubuser')


class Migration(migrations.Migration):

    dependencies = [
        ('admin', '0003_logentry_add_action_flag_choices'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('auths', '0002_user_role'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('finance', '0002_invoice_customer_name_alter_invoice_customer'),
        ('rental', '0003_rental_customer_name_rental_customer_phone_and_more'),
        ('store', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(rename_legacy_tables, migrations.RunPython.noop),
    ]
