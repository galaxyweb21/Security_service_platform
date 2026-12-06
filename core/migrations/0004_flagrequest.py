import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('identities', '0002_faceembedding'),
        ('vehicles', '0001_initial'),
        ('core', '0003_police_supervisor_role'),
    ]

    operations = [
        migrations.AlterField(
            model_name='alertevent',
            name='category',
            field=models.CharField(choices=[('incident', 'Incident'), ('vehicle', 'Vehicle'), ('person', 'Person'), ('face_query', 'Face Query'), ('face_match', 'Face Match'), ('security', 'Security'), ('flag_request', 'Flag Request'), ('demo', 'Demo'), ('general', 'General')], max_length=20),
        ),
        migrations.CreateModel(
            name='FlagRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('flag_type', models.CharField(choices=[('PERSON_WANTED', 'Person wanted'), ('VEHICLE_STOLEN', 'Vehicle stolen'), ('VEHICLE_WANTED', 'Vehicle wanted')], max_length=20)),
                ('action', models.CharField(choices=[('SET', 'Set flag'), ('CLEAR', 'Clear flag')], max_length=5)),
                ('reason', models.TextField()),
                ('authority_reference', models.CharField(blank=True, help_text='Case number or warrant reference. Required to set a flag.', max_length=100)),
                ('review_by', models.DateTimeField(blank=True, help_text='An approved flag lapses on this date unless renewed.', null=True)),
                ('status', models.CharField(choices=[('PENDING', 'Pending'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('CANCELLED', 'Withdrawn')], db_index=True, default='PENDING', max_length=10)),
                ('requested_at', models.DateTimeField(auto_now_add=True)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('decision_note', models.TextField(blank=True)),
                ('lapsed_at', models.DateTimeField(blank=True, help_text='Set when the flag was cleared automatically after its review date.', null=True)),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('person', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='flag_requests', to='identities.person')),
                ('requested_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('vehicle', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='flag_requests', to='vehicles.vehicle')),
            ],
            options={
                'ordering': ['-requested_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='flagrequest',
            constraint=models.CheckConstraint(
                check=(
                    (models.Q(person__isnull=False) & models.Q(vehicle__isnull=True))
                    | (models.Q(person__isnull=True) & models.Q(vehicle__isnull=False))
                ),
                name='flagrequest_exactly_one_target',
            ),
        ),
    ]
