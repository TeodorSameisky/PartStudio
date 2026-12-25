from django.db import migrations

FORWARD = """
CREATE TRIGGER entry_permanent BEFORE UPDATE OR DELETE ON reviews_entry
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Comments and steps cannot be changed or deleted');
"""
BACKWARD = """
DROP TRIGGER entry_permanent ON reviews_entry;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("reviews", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
