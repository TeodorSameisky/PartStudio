from django.db import migrations, models


def families_to_tags(apps, schema_editor):
    """Every product gets the name of its family as a tag."""
    Tag = apps.get_model("products", "Tag")
    for family in apps.get_model("products", "Family").objects.all():
        # Commas separate tags in the form.
        name = " ".join(family.name.replace(",", " ").split())
        products = list(family.products.all())
        if name and products:
            tag = Tag.objects.filter(name__iexact=name).first() or Tag.objects.create(name=name)
            tag.products.add(*products)


class Migration(migrations.Migration):
    dependencies = [("products", "0004_waiting")]
    operations = [
        migrations.AlterField("tag", "name", models.CharField(max_length=80)),
        migrations.RunPython(families_to_tags),
    ]
