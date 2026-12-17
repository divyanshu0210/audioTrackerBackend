# Generated manually for Sadhana score sharing.

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('mentor_mentee', '0004_mentorship_notes_folder_id_and_more'),
        ('report', '0003_video_drive_file_id'),
    ]

    operations = [
        migrations.CreateModel(
            name='SadhanaScore',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField()),
                ('wakebefore', models.BooleanField(null=True)),
                ('fullMorningProgram', models.BooleanField(null=True)),
                ('chantingRounds', models.FloatField(null=True)),
                ('japaCompletebefore', models.BooleanField(null=True)),
                ('mangalArati', models.BooleanField(null=True)),
                ('morningClass', models.BooleanField(null=True)),
                ('yoga', models.BooleanField(null=True)),
                ('bookReading', models.FloatField(null=True)),
                ('personalHearing', models.FloatField(null=True)),
                ('studyHours', models.FloatField(null=True)),
                ('sevaHours', models.FloatField(null=True)),
                ('sleepbefore', models.BooleanField(null=True)),
                ('notes', models.TextField(blank=True, default='')),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('user', models.ForeignKey(db_column='userId', on_delete=django.db.models.deletion.CASCADE, to='mentor_mentee.user')),
            ],
            options={
                'ordering': ['date'],
                'unique_together': {('user', 'date')},
            },
        ),
    ]
