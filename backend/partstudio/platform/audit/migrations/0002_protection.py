from django.db import migrations

# History is evidence, so the database itself refuses to change it. Two functions serve every
# table; the triggers of each module say what they protect and why.
#
# refuse_change('text'): this row can no longer be changed or deleted.
# only_in_draft('table', 'text'): the row belongs to a record of that table, by its
# revision_id, and may only be written while that record is a draft.
FORWARD = """
CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'restrict_violation';
END $$;

CREATE FUNCTION only_in_draft() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    revision uuid := CASE WHEN TG_OP = 'INSERT' THEN NEW.revision_id ELSE OLD.revision_id END;
    draft boolean;
BEGIN
    EXECUTE format('SELECT state = ''draft'' FROM %I WHERE id = $1', TG_ARGV[0])
        INTO draft USING revision;
    IF NOT draft OR (TG_OP = 'UPDATE' AND NEW.revision_id <> OLD.revision_id) THEN
        RAISE EXCEPTION '%', TG_ARGV[1] USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$;

CREATE TRIGGER audit_event_permanent BEFORE UPDATE OR DELETE ON audit_auditevent
    FOR EACH ROW EXECUTE FUNCTION refuse_change('Audit events cannot be changed or deleted');
"""
BACKWARD = """
DROP TRIGGER audit_event_permanent ON audit_auditevent;
DROP FUNCTION only_in_draft();
DROP FUNCTION refuse_change();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
