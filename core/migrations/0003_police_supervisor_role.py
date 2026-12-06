from django.db import migrations

ROLE = 'Police_Supervisor'


def create_role(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.get_or_create(name=ROLE)


def remove_role(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name=ROLE).delete()


class Migration(migrations.Migration):
    """Approver role for wanted/stolen flag requests ('Police_Supervisor')."""

    dependencies = [
        ('core', '0002_initial'),
    ]

    operations = [
        migrations.RunPython(create_role, remove_role),
    ]
