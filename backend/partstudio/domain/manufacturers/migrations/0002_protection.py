from django.db import migrations

FORWARD = """
CREATE TRIGGER mpn_kept BEFORE DELETE ON manufacturers_manufacturerpart
    FOR EACH ROW EXECUTE FUNCTION refuse_change('MPNs cannot be deleted');
-- The manufacturer may still change, because two spellings of one company can be merged.
CREATE TRIGGER mpn_fixed BEFORE UPDATE ON manufacturers_manufacturerpart
    FOR EACH ROW WHEN (OLD.state = 'approved' AND (OLD.mpn, OLD.key) IS DISTINCT FROM (NEW.mpn, NEW.key))
    EXECUTE FUNCTION refuse_change('An approved MPN keeps its number');
CREATE TRIGGER status_permanent BEFORE UPDATE OR DELETE ON manufacturers_statusrecord
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Status checks cannot be changed or deleted');
"""
BACKWARD = """
DROP TRIGGER status_permanent ON manufacturers_statusrecord;
DROP TRIGGER mpn_fixed ON manufacturers_manufacturerpart;
DROP TRIGGER mpn_kept ON manufacturers_manufacturerpart;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("manufacturers", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
