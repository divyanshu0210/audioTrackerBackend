from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('report', '0006_sadhanareview'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='sadhanareview',
            unique_together=set(),
        ),
    ]
