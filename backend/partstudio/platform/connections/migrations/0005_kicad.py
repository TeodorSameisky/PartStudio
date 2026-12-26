from django.db import migrations


def introduce(apps, schema_editor):
    """KiCad is the same client on every computer. It has no secret, because nobody could keep it.

    KiCad waits for the answer at any free port, and the sign-in server accepts all of them.
    """
    Application = apps.get_model("oauth2_provider", "Application")
    Application.objects.get_or_create(
        client_id="kicad",
        defaults={
            "name": "KiCad",
            "client_type": "public",
            "client_secret": "",
            "authorization_grant_type": "authorization-code",
            "redirect_uris": "http://127.0.0.1/oauth/callback",
            "registration_source": "manual",
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("connections", "0004_tool_keys"),
        ("oauth2_provider", "0022_refreshtoken_token_family_index"),
    ]
    operations = [migrations.RunPython(introduce, migrations.RunPython.noop)]
