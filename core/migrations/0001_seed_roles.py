from django.db import migrations


ROLES = [
    ('Police', 'Ghana Police Service officers — full access to incidents and persons'),
    ('GNFS', 'Ghana National Fire Service — access to fire incidents and regional data'),
    ('NADMO', 'National Disaster Management Organisation — access to all incident types'),
    ('NIA_Operator', 'National Identification Authority — Ghana Card verification only'),
    ('DVLA_Operator', 'Driver and Vehicle Licensing Authority — vehicle lookups only'),
    ('NSB_Analyst', 'National Signals Bureau — read-only analytical access'),
    ('Oversight', 'Independent oversight committee — read-only access to audit trail'),
    ('System_Admin', 'Platform administrators — full access including user management'),
]


def create_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    ContentType = apps.get_model('contenttypes', 'ContentType')

    for name, _description in ROLES:
        Group.objects.get_or_create(name=name)


def remove_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    for name, _description in ROLES:
        Group.objects.filter(name=name).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(create_roles, remove_roles),
    ]