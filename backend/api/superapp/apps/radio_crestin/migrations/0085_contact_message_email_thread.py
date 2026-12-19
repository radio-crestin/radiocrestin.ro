import django.db.models.deletion
from django.db import migrations, models

MAILBOX = 'contact@radiocrestin.ro'


def create_mailbox(apps, schema_editor):
    """The mailbox the platform sends from and receives at, through Telnyx; once, if none exists."""
    Mailbox = apps.get_model('email', 'Mailbox')
    if not Mailbox.objects.exists():
        Mailbox.objects.create(email=MAILBOX, name='Echipa Radio Creștin', sending='telnyx', receiving='telnyx', is_default=True)


class Migration(migrations.Migration):

    dependencies = [
        ('email', '0006_inbox'),
        ('radio_crestin', '0084_daily_verses'),
    ]

    operations = [
        migrations.AddField(
            model_name='contactmessage',
            name='email_thread',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='email.thread', verbose_name='Conversation in the inbox'),
        ),
        migrations.RunPython(create_mailbox, migrations.RunPython.noop),
    ]
