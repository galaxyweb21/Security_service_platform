from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('incidents', '0008_checkrequest'),
    ]

    operations = [
        migrations.AddField(model_name='checkrequest', name='decision', field=models.CharField(blank=True, max_length=7)),
        migrations.AddField(model_name='checkrequest', name='decided_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='checkrequest', name='incident', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='checks', to='incidents.incident')),
    ]
