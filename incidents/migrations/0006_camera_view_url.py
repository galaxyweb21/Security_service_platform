from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('incidents', '0005_unitlocation'),
    ]

    operations = [
        migrations.AddField(
            model_name='camera',
            name='view_url',
            field=models.CharField(blank=True, max_length=300),
        ),
        migrations.AddField(
            model_name='camera',
            name='view_mode',
            field=models.CharField(choices=[('mjpeg', 'Live MJPEG stream'), ('snapshot', 'Refreshing still image')], default='mjpeg', max_length=10),
        ),
    ]
