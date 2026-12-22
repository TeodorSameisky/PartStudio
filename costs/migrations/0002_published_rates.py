from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("costs", "0001_initial")]
    operations = [
        migrations.RenameField("exchangerate", "set_on", "published_on"),
        migrations.AlterField("exchangerate", "published_on", models.DateField()),
    ]
