from django.db import migrations

FORWARD = """
CREATE FUNCTION review_comment_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Comments cannot be changed or deleted';
END $$;
CREATE TRIGGER review_comment_append_only BEFORE UPDATE OR DELETE ON reviews_comment
    FOR EACH ROW EXECUTE FUNCTION review_comment_is_append_only();
"""
BACKWARD = """
DROP TRIGGER review_comment_append_only ON reviews_comment;
DROP FUNCTION review_comment_is_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("reviews", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
