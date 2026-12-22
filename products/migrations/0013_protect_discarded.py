from django.db import migrations

REVISION = """
CREATE OR REPLACE FUNCTION pcb_revision_is_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'PCB revisions cannot be deleted';
    END IF;
    IF OLD.state IN ({fixed}) THEN
        RAISE EXCEPTION 'A finished PCB revision cannot be changed';
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION pcb_content_is_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT FROM products_pcbrevision r WHERE r.state IN ({fixed}) AND (
            (TG_OP <> 'INSERT' AND r.id = OLD.revision_id)
            OR (TG_OP <> 'DELETE' AND r.id = NEW.revision_id)
        )
    ) THEN
        RAISE EXCEPTION 'The content of a finished PCB revision cannot be changed';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
"""

FORWARD = (
    REVISION.replace("{fixed}", "'released', 'discarded'")
    + """
CREATE FUNCTION bom_download_is_permanent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'A downloaded BOM cannot be changed or deleted';
END $$;

CREATE TRIGGER bom_download_permanent BEFORE UPDATE OR DELETE ON products_bomdownload
    FOR EACH ROW EXECUTE FUNCTION bom_download_is_permanent();
"""
)

BACKWARD = (
    REVISION.replace("{fixed}", "'released'")
    + """
DROP TRIGGER bom_download_permanent ON products_bomdownload;
DROP FUNCTION bom_download_is_permanent();
"""
)


class Migration(migrations.Migration):
    dependencies = [("products", "0012_kept_boms_and_discarded")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
