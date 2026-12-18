from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('report', '0005_youtubesearch'),
        ('mentor_mentee', '0004_mentorship_notes_folder_id_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='SadhanaReview',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('pending', 'Pending'), ('approved', 'Approved')], default='pending', max_length=20)),
                ('remarks', models.TextField(blank=True, default='')),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('mentor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='sadhana_reviews', to='mentor_mentee.user')),
                ('score', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='reviews', to='report.sadhanascore')),
            ],
            options={
                'ordering': ['-reviewed_at'],
                'unique_together': {('score', 'mentor')},
            },
        ),
    ]
