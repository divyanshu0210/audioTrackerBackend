from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('mentor_mentee', '0004_mentorship_notes_folder_id_and_more'),
        ('report', '0004_sadhanascore'),
    ]

    operations = [
        migrations.CreateModel(
            name='YouTubeSearch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('query_key', models.TextField()),
                ('query', models.TextField()),
                ('searched_at', models.DateTimeField()),
                ('local_date', models.DateField()),
                ('user', models.ForeignKey(db_column='userId', on_delete=django.db.models.deletion.CASCADE, to='mentor_mentee.user')),
            ],
            options={'unique_together': {('user', 'query_key')}},
        ),
    ]
