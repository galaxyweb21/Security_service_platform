from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('incidents', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ResponseUnit',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(help_text='Stable identifier, e.g. POL-AS-KUMASI-01.', max_length=40, unique=True)),
                ('agency', models.CharField(choices=[('POLICE', 'Ghana Police Service'), ('GNFS', 'Ghana National Fire Service'), ('AMBULANCE', 'National Ambulance Service')], db_index=True, max_length=10)),
                ('name', models.CharField(max_length=120)),
                ('region', models.CharField(max_length=2)),
                ('latitude', models.FloatField()),
                ('longitude', models.FloatField()),
                ('is_active', models.BooleanField(default=True, help_text='Untick to retire a unit without deleting it.')),
                ('status', models.CharField(choices=[('AVAILABLE', 'Available'), ('BUSY', 'Busy'), ('OFFLINE', 'Offline')], default='AVAILABLE', max_length=10)),
                ('status_updated_at', models.DateTimeField(auto_now_add=True)),
                ('is_demo', models.BooleanField(default=False, help_text='Placeholder data, not a real station.')),
                ('status_updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['agency', 'region', 'name'],
            },
        ),
    ]
