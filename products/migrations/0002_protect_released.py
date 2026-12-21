from django.db import migrations

FORWARD = """
CREATE FUNCTION pcb_revision_is_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'PCB revisions cannot be deleted';
    END IF;
    IF OLD.state = 'released' THEN
        RAISE EXCEPTION 'A released PCB revision cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER pcb_revision_fixed BEFORE UPDATE OR DELETE ON products_pcbrevision
    FOR EACH ROW EXECUTE FUNCTION pcb_revision_is_fixed();

CREATE FUNCTION pcb_content_is_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT FROM products_pcbrevision r WHERE r.state = 'released' AND (
            (TG_OP <> 'INSERT' AND r.id = OLD.revision_id)
            OR (TG_OP <> 'DELETE' AND r.id = NEW.revision_id)
        )
    ) THEN
        RAISE EXCEPTION 'The content of a released PCB revision cannot be changed';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER bom_line_fixed BEFORE INSERT OR UPDATE OR DELETE ON products_bomline
    FOR EACH ROW EXECUTE FUNCTION pcb_content_is_fixed();
CREATE TRIGGER pcb_file_fixed BEFORE INSERT OR UPDATE OR DELETE ON products_pcbfile
    FOR EACH ROW EXECUTE FUNCTION pcb_content_is_fixed();
"""
BACKWARD = """
DROP TRIGGER pcb_file_fixed ON products_pcbfile;
DROP TRIGGER bom_line_fixed ON products_bomline;
DROP FUNCTION pcb_content_is_fixed();
DROP TRIGGER pcb_revision_fixed ON products_pcbrevision;
DROP FUNCTION pcb_revision_is_fixed();
"""


class Migration(migrations.Migration):
    dependencies = [("products", "0001_products")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
