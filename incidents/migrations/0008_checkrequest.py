from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('incidents', '0007_facecase_facesighting'),
    ]

    operations = [
        migrations.CreateModel(
            name='CheckRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source_kind', models.CharField(db_index=True, max_length=6)),
                ('source_id', models.PositiveIntegerField(db_index=True)),
                ('place_label', models.CharField(max_length=200)),
                ('latitude', models.FloatField()),
                ('longitude', models.FloatField()),
                ('status', models.CharField(choices=[('SENT', 'Sent'), ('EN_ROUTE', 'On the way'), ('AT_PLACE', 'At the place'), ('REPORTED', 'Reported back'), ('CANCELLED', 'Cancelled')], db_index=True, default='SENT', max_length=10)),
                ('outcome', models.CharField(blank=True, choices=[('REAL', 'Real'), ('FALSE_ALARM', 'False alarm'), ('UNCLEAR', 'Could not tell')], max_length=12)),
                ('note', models.CharField(blank=True, max_length=200)),
                ('report_note', models.CharField(blank=True, max_length=300)),
                ('sent_at', models.DateTimeField(auto_now_add=True)),
                ('en_route_at', models.DateTimeField(blank=True, null=True)),
                ('at_place_at', models.DateTimeField(blank=True, null=True)),
                ('reported_at', models.DateTimeField(blank=True, null=True)),
                ('sent_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('unit', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='checks', to='incidents.responseunit')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-sent_at']},
        ),
        migrations.AddIndex(
            model_name='checkrequest',
            index=models.Index(fields=['source_kind', 'source_id'], name='check_source_idx'),
        ),
    ]
