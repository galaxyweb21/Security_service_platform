from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('identities', '0002_faceembedding'),
    ]

    operations = [
        migrations.CreateModel(
            name='RegistryDetail',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('house_address', models.CharField(max_length=200)),
                ('digital_address', models.CharField(help_text='GhanaPostGPS style, e.g. GA-123-4567 (synthetic).', max_length=20)),
                ('district', models.CharField(blank=True, max_length=100)),
                ('latitude', models.FloatField(blank=True, null=True)),
                ('longitude', models.FloatField(blank=True, null=True)),
                ('phone', models.CharField(blank=True, max_length=20)),
                ('occupation', models.CharField(blank=True, max_length=100)),
                ('next_of_kin', models.CharField(blank=True, max_length=120)),
                ('fingerprint_ref', models.CharField(blank=True, help_text='Synthetic reference. No fingerprint data is held.', max_length=40)),
                ('photo_ref', models.CharField(blank=True, help_text='Synthetic reference. No photo is held.', max_length=40)),
                ('is_synthetic', models.BooleanField(default=True)),
                ('person', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='registry_detail', to='identities.person')),
            ],
        ),
    ]
