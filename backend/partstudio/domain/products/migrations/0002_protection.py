from django.db import migrations

FORWARD = """
CREATE TRIGGER pcb_revision_kept BEFORE DELETE ON products_pcbrevision
    FOR EACH ROW EXECUTE FUNCTION refuse_change('PCB revisions cannot be deleted');
CREATE TRIGGER pcb_revision_fixed BEFORE UPDATE ON products_pcbrevision
    FOR EACH ROW WHEN (OLD.state NOT IN ('draft', 'in_review'))
    EXECUTE FUNCTION refuse_change('A finished PCB revision cannot be changed');
CREATE TRIGGER bom_line_fixed BEFORE INSERT OR UPDATE OR DELETE ON products_bomline
    FOR EACH ROW EXECUTE FUNCTION only_in_draft(
        'products_pcbrevision', 'Only the BOM of a draft can be changed'
    );
CREATE TRIGGER pcb_file_fixed BEFORE INSERT OR UPDATE OR DELETE ON products_pcbfile
    FOR EACH ROW EXECUTE FUNCTION only_in_draft(
        'products_pcbrevision', 'Only the files of a draft can be changed'
    );
CREATE TRIGGER bom_download_permanent BEFORE UPDATE OR DELETE ON products_bomdownload
    FOR EACH ROW EXECUTE FUNCTION refuse_change('A downloaded BOM cannot be changed or deleted');
"""
BACKWARD = """
DROP TRIGGER bom_download_permanent ON products_bomdownload;
DROP TRIGGER pcb_file_fixed ON products_pcbfile;
DROP TRIGGER bom_line_fixed ON products_bomline;
DROP TRIGGER pcb_revision_fixed ON products_pcbrevision;
DROP TRIGGER pcb_revision_kept ON products_pcbrevision;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
