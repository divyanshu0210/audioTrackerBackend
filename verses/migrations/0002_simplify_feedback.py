from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('verses', '0001_initial'),
    ]

    operations = [
        migrations.RemoveField(model_name='versematch', name='source'),
        migrations.RemoveField(model_name='versematch', name='position'),
        migrations.RemoveField(model_name='versematch', name='run_chars'),
        migrations.RemoveField(model_name='versematch', name='solid_ratio'),
        migrations.RemoveField(model_name='versematch', name='coverage'),
        migrations.RemoveField(model_name='versematch', name='confidence'),
        migrations.RemoveField(model_name='versematch', name='votes'),
        migrations.RemoveField(model_name='versematch', name='decided_at'),
        migrations.AlterField(
            model_name='versematch',
            name='verdict',
            field=models.CharField(
                choices=[('wrong', 'Marked wrong'), ('right', 'Marked right')],
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name='versematch',
            name='received_at',
            field=models.DateTimeField(auto_now_add=True),
        ),
    ]
