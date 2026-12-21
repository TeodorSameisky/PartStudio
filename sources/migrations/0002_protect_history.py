from django.db import migrations

FORWARD = """
CREATE FUNCTION source_history_is_permanent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'sources_approvedsource' THEN
        IF OLD.state IN ('proposed', 'approved') THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'Status checks and finished decisions cannot be changed or deleted';
END $$;
CREATE TRIGGER status_permanent BEFORE UPDATE OR DELETE ON sources_statusrecord
    FOR EACH ROW EXECUTE FUNCTION source_history_is_permanent();
CREATE TRIGGER source_permanent BEFORE UPDATE OR DELETE ON sources_approvedsource
    FOR EACH ROW EXECUTE FUNCTION source_history_is_permanent();
"""
BACKWARD = """
DROP TRIGGER source_permanent ON sources_approvedsource;
DROP TRIGGER status_permanent ON sources_statusrecord;
DROP FUNCTION source_history_is_permanent();
"""


class Migration(migrations.Migration):
    dependencies = [("sources", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
