from django.db import migrations

FORWARD = """
CREATE TRIGGER part_kept BEFORE DELETE ON parts_part
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Parts cannot be deleted');
CREATE TRIGGER part_number_fixed BEFORE UPDATE ON parts_part
    FOR EACH ROW WHEN (
        -- A number that was typed in can be corrected until the first approval.
        (OLD.origin <> 'existing' OR OLD.current_id IS NOT NULL) AND (
            (NEW.id, NEW.kpn, NEW.organisation_id, NEW.category_id, NEW.origin) IS DISTINCT FROM
            (OLD.id, OLD.kpn, OLD.organisation_id, OLD.category_id, OLD.origin)
        )
    ) EXECUTE FUNCTION refuse_change('A part number cannot be changed');
CREATE TRIGGER part_stays_approved BEFORE UPDATE ON parts_part
    FOR EACH ROW WHEN (OLD.current_id IS NOT NULL AND NEW.current_id IS NULL)
    EXECUTE FUNCTION refuse_change('An approved part cannot become unapproved');

CREATE TRIGGER part_revision_kept BEFORE DELETE ON parts_partrevision
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Part revisions cannot be deleted');
CREATE TRIGGER part_revision_fixed BEFORE UPDATE ON parts_partrevision
    FOR EACH ROW WHEN (OLD.state NOT IN ('draft', 'in_review'))
    EXECUTE FUNCTION refuse_change('A finished part revision cannot be changed');
CREATE TRIGGER value_fixed BEFORE INSERT OR UPDATE OR DELETE ON parts_parametervalue
    FOR EACH ROW EXECUTE FUNCTION only_in_draft(
        'parts_partrevision', 'Only the values of a draft can be changed'
    );

CREATE TRIGGER mpn_use_kept BEFORE DELETE ON parts_mpnuse
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Decisions about MPNs cannot be deleted');
CREATE TRIGGER mpn_use_fixed BEFORE UPDATE ON parts_mpnuse
    FOR EACH ROW WHEN (OLD.state IN ('rejected', 'discarded'))
    EXECUTE FUNCTION refuse_change('A finished decision about an MPN cannot be changed');
"""
BACKWARD = """
DROP TRIGGER mpn_use_fixed ON parts_mpnuse;
DROP TRIGGER mpn_use_kept ON parts_mpnuse;
DROP TRIGGER value_fixed ON parts_parametervalue;
DROP TRIGGER part_revision_fixed ON parts_partrevision;
DROP TRIGGER part_revision_kept ON parts_partrevision;
DROP TRIGGER part_stays_approved ON parts_part;
DROP TRIGGER part_number_fixed ON parts_part;
DROP TRIGGER part_kept ON parts_part;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("parts", "0001_initial"),
        ("audit", "0002_protection"),
    ]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
