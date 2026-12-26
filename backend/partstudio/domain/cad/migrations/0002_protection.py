from django.db import migrations

FORWARD = """
CREATE TRIGGER library_item_kept BEFORE DELETE ON cad_libraryitem
    FOR EACH ROW WHEN (OLD.current_id IS NOT NULL)
    EXECUTE FUNCTION refuse_change('An approved symbol or footprint cannot be deleted');
CREATE TRIGGER library_item_fixed BEFORE UPDATE ON cad_libraryitem
    FOR EACH ROW WHEN (
        -- Schematics and boards refer to it by its name.
        OLD.current_id IS NOT NULL AND (
            NEW.current_id IS NULL OR
            (NEW.id, NEW.tool, NEW.kind, NEW.name) IS DISTINCT FROM
            (OLD.id, OLD.tool, OLD.kind, OLD.name)
        )
    ) EXECUTE FUNCTION refuse_change('The name of an approved symbol or footprint is fixed');

CREATE TRIGGER cad_revision_kept BEFORE DELETE ON cad_cadrevision
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Changes of CAD data cannot be deleted');
CREATE TRIGGER cad_revision_fixed BEFORE UPDATE ON cad_cadrevision
    FOR EACH ROW WHEN (OLD.state NOT IN ('draft', 'in_review'))
    EXECUTE FUNCTION refuse_change('A finished change of CAD data cannot be changed');
CREATE TRIGGER item_version_fixed BEFORE INSERT OR UPDATE OR DELETE ON cad_itemversion
    FOR EACH ROW EXECUTE FUNCTION only_in_draft(
        'cad_cadrevision', 'Only the files of a draft can be changed'
    );
CREATE TRIGGER assignment_fixed BEFORE INSERT OR UPDATE OR DELETE ON cad_assignment
    FOR EACH ROW EXECUTE FUNCTION only_in_draft(
        'cad_cadrevision', 'Only the CAD data of a draft can be changed'
    );
"""
BACKWARD = """
DROP TRIGGER assignment_fixed ON cad_assignment;
DROP TRIGGER item_version_fixed ON cad_itemversion;
DROP TRIGGER cad_revision_fixed ON cad_cadrevision;
DROP TRIGGER cad_revision_kept ON cad_cadrevision;
DROP TRIGGER library_item_fixed ON cad_libraryitem;
DROP TRIGGER library_item_kept ON cad_libraryitem;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("cad", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
