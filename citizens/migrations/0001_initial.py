from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('incidents', '0002_responseunit'),
    ]

    operations = [
        migrations.CreateModel(
            name='CitizenProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('full_name', models.CharField(max_length=120)),
                ('phone', models.CharField(max_length=16, null=True, unique=True)),
                ('phone_verified_at', models.DateTimeField(blank=True, null=True)),
                ('id_type', models.CharField(choices=[('GHANA_CARD', 'Ghana Card'), ('ECOWAS_CARD', 'ECOWAS card')], max_length=12)),
                ('id_country', models.CharField(max_length=3)),
                ('id_hash', models.CharField(max_length=64, null=True, unique=True)),
                ('id_last4', models.CharField(blank=True, max_length=4)),
                ('id_verification', models.CharField(choices=[('UNVERIFIED', 'Self-declared, not verified'), ('VERIFIED', 'Verified with issuer')], default='UNVERIFIED', max_length=10)),
                ('consent_at', models.DateTimeField()),
                ('consent_version', models.CharField(max_length=20)),
                ('status', models.CharField(choices=[('ACTIVE', 'Active'), ('SUSPENDED', 'Suspended'), ('CLOSED', 'Closed')], default='ACTIVE', max_length=10)),
                ('status_note', models.CharField(blank=True, max_length=200)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='citizen_profile', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.CreateModel(
            name='PhoneOtp',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code_hash', models.CharField(max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField()),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('consumed_at', models.DateTimeField(blank=True, null=True)),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='otps', to='citizens.citizenprofile')),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.CreateModel(
            name='CitizenReport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('reference', models.CharField(max_length=12, unique=True)),
                ('client_token', models.CharField(blank=True, help_text='Stops a retried submission creating a duplicate.', max_length=40)),
                ('category', models.CharField(max_length=20)),
                ('description', models.TextField()),
                ('is_emergency', models.BooleanField(default=False)),
                ('anonymous_to_responders', models.BooleanField(default=False)),
                ('location_source', models.CharField(choices=[('GPS', 'Phone location'), ('PIN', 'Pin on map'), ('ADDRESS', 'Written place')], max_length=7)),
                ('latitude', models.FloatField(blank=True, null=True)),
                ('longitude', models.FloatField(blank=True, null=True)),
                ('accuracy_m', models.FloatField(blank=True, null=True)),
                ('region', models.CharField(max_length=2)),
                ('address_hint', models.CharField(blank=True, max_length=200)),
                ('triage', models.JSONField(blank=True, default=dict)),
                ('suggested_severity', models.CharField(blank=True, max_length=10)),
                ('status', models.CharField(choices=[('NEW', 'Received'), ('ACKNOWLEDGED', 'Acknowledged by responders'), ('PROMOTED', 'Opened as an incident'), ('REJECTED', 'Not actioned')], db_index=True, default='NEW', max_length=12)),
                ('corroboration_count', models.PositiveIntegerField(default=0)),
                ('public_note', models.CharField(blank=True, help_text='Shown to the citizen.', max_length=300)),
                ('handled_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('duplicate_of', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='corroborations', to='citizens.citizenreport')),
                ('handled_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('incident', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='citizen_reports', to='incidents.incident')),
                ('reporter', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reports', to='citizens.citizenprofile')),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.AddConstraint(
            model_name='citizenreport',
            constraint=models.UniqueConstraint(condition=models.Q(('client_token', ''), _negated=True), fields=('reporter', 'client_token'), name='uniq_report_client_token'),
        ),
    ]
