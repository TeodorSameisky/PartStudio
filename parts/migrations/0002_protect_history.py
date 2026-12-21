from django.db import migrations

FORWARD = """
CREATE FUNCTION part_is_permanent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Parts and their revisions cannot be deleted';
    END IF;
    IF (NEW.id, NEW.kpn, NEW.category_id, NEW.number) IS DISTINCT FROM
       (OLD.id, OLD.kpn, OLD.category_id, OLD.number) THEN
        RAISE EXCEPTION 'A part number cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER part_permanent BEFORE UPDATE OR DELETE ON parts_part
    FOR EACH ROW EXECUTE FUNCTION part_is_permanent();

CREATE FUNCTION revision_is_permanent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Parts and their revisions cannot be deleted';
    END IF;
    IF OLD.state IN ('approved', 'withdrawn') THEN
        RAISE EXCEPTION 'A finished revision cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER revision_permanent BEFORE UPDATE OR DELETE ON parts_partrevision
    FOR EACH ROW EXECUTE FUNCTION revision_is_permanent();
"""
BACKWARD = """
DROP TRIGGER revision_permanent ON parts_partrevision;
DROP FUNCTION revision_is_permanent();
DROP TRIGGER part_permanent ON parts_part;
DROP FUNCTION part_is_permanent();
"""


class Migration(migrations.Migration):
    dependencies = [("parts", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
