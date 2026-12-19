# New users are no longer staff by default: User.is_staff takes its default from
# superapp.apps.authentication.models.default_is_staff (setting SUPERAPP_USER_IS_STAFF_DEFAULT,
# default False). Schema-only: existing users keep their is_staff value.

from django.db import migrations, models

import superapp.apps.authentication.models


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0006_alter_user_options_user_organization_users"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="is_staff",
            field=models.BooleanField(
                default=superapp.apps.authentication.models.default_is_staff,
                help_text="Designates whether the user can log into this admin site.",
                verbose_name="staff status",
            ),
        ),
    ]
