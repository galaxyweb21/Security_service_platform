import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('incidents', '0003_incidentresponse'),
    ]

    operations = [
        migrations.CreateModel(
            name='Camera',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(help_text='Stable identifier, e.g. CAM-ACC-0012.', max_length=40, unique=True)),
                ('name', models.CharField(max_length=120)),
                ('region', models.CharField(max_length=2)),
                ('latitude', models.FloatField()),
                ('longitude', models.FloatField()),
                ('is_active', models.BooleanField(default=True)),
                ('key_hash', models.CharField(blank=True, max_length=64)),
                ('last_seen_at', models.DateTimeField(blank=True, null=True)),
                ('is_demo', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['code']},
        ),
        migrations.CreateModel(
            name='CameraEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(max_length=24)),
                ('confidence', models.FloatField()),
                ('detected_at', models.DateTimeField()),
                ('received_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('track_id', models.CharField(blank=True, db_index=True, max_length=40)),
                ('snapshot_ref', models.CharField(blank=True, max_length=300)),
                ('sightings', models.PositiveIntegerField(default=1)),
                ('status', models.CharField(choices=[('PENDING', 'Awaiting review'), ('CONFIRMED', 'Confirmed'), ('DISMISSED', 'Dismissed'), ('LINKED', 'Linked to incident')], db_index=True, default='PENDING', max_length=10)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('review_note', models.CharField(blank=True, max_length=200)),
                ('camera', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='incidents.camera')),
                ('incident', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='camera_events', to='incidents.incident')),
                ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-detected_at']},
        ),
        migrations.AddIndex(
            model_name='cameraevent',
            index=models.Index(fields=['camera', 'kind', 'status'], name='camevt_cam_kind_status_idx'),
        ),
    ]
