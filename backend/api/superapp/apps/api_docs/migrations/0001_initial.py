from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ApiDocs",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ],
            options={
                "verbose_name": "API documentation",
                "verbose_name_plural": "API documentation",
                "permissions": [("view_api_docs", "Can view the API documentation")],
                "managed": False,
                "default_permissions": (),
            },
        ),
    ]
