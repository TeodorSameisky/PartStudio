from django.db import migrations

FORWARD = """
CREATE FUNCTION value_follows_revision() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    target uuid;
BEGIN
    IF TG_OP = 'INSERT' THEN
        target := NEW.revision_id;
    ELSE
        target := OLD.revision_id;
        IF TG_OP = 'UPDATE' AND NEW.revision_id <> OLD.revision_id THEN
            RAISE EXCEPTION 'A value belongs to one revision';
        END IF;
    END IF;
    IF EXISTS (SELECT FROM parts_partrevision r WHERE r.id = target AND r.state <> 'draft') THEN
        RAISE EXCEPTION 'Only the values of a draft can be changed';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER value_protected BEFORE INSERT OR UPDATE OR DELETE ON parts_parametervalue
    FOR EACH ROW EXECUTE FUNCTION value_follows_revision();
"""
BACKWARD = """
DROP TRIGGER value_protected ON parts_parametervalue;
DROP FUNCTION value_follows_revision();
"""


class Migration(migrations.Migration):
    dependencies = [("parts", "0003_parameters")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
