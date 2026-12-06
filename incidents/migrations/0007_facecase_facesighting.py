from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('identities', '0003_registrydetail'),
        ('incidents', '0006_camera_view_url'),
    ]

    operations = [
        migrations.CreateModel(
            name='FaceSighting',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('detected_at', models.DateTimeField(db_index=True)),
                ('received_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('embedding', models.JSONField()),
                ('camera', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='face_sightings', to='incidents.camera')),
            ],
            options={'ordering': ['-detected_at']},
        ),
        migrations.CreateModel(
            name='FaceCase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('case_ref', models.CharField(max_length=60)),
                ('reason', models.CharField(max_length=300)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('probe_hash', models.CharField(max_length=64)),
                ('probe_embedding', models.JSONField()),
                ('candidates', models.JSONField(default=list)),
                ('status', models.CharField(choices=[('OPEN', 'Candidates listed'), ('CONFIRMED', 'Person confirmed by an officer'), ('TRACK_REQUESTED', 'Waiting for approval to track'), ('TRACKING', 'Tracking approved'), ('CLOSED', 'Closed')], db_index=True, default='OPEN', max_length=16)),
                ('confirmed_at', models.DateTimeField(blank=True, null=True)),
                ('confirm_note', models.CharField(blank=True, max_length=300)),
                ('track_reason', models.CharField(blank=True, max_length=300)),
                ('track_approved_at', models.DateTimeField(blank=True, null=True)),
                ('track_until', models.DateTimeField(blank=True, null=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('confirmed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('confirmed_person', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='identities.person')),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('incident', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='face_cases', to='incidents.incident')),
                ('track_approved_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('track_requested_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-created_at']},
        ),
    ]
