from django.db import migrations


class Migration(migrations.Migration):
    """EmailAddress becomes Mailbox; the emails and conversations keep pointing at it."""

    dependencies = [
        ('email', '0004_emailaddress_idle_folder_emailaddress_use_idle'),
    ]

    operations = [
        migrations.RenameModel('EmailAddress', 'Mailbox'),
        migrations.RenameField('email', 'email_address', 'mailbox'),
        migrations.RenameField('thread', 'email_address', 'mailbox'),
        migrations.RemoveField('mailbox', 'use_idle'),
        migrations.RemoveField('mailbox', 'idle_folder'),
    ]
