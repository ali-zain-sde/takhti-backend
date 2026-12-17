from django.db import migrations

FORWARD = """
CREATE FUNCTION students_admission_change_reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'admission number history is append-only' USING ERRCODE = 'restrict_violation';
END $$;

CREATE TRIGGER students_admission_change_append_only
    BEFORE UPDATE OR DELETE ON students_admissionnumberchange
    FOR EACH ROW EXECUTE FUNCTION students_admission_change_reject_change();

ALTER TABLE students_admissionnumberchange ENABLE ROW LEVEL SECURITY;
ALTER TABLE students_admissionnumberchange FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON students_admissionnumberchange
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());
"""

BACKWARD = """
DROP POLICY tenant_isolation ON students_admissionnumberchange;
ALTER TABLE students_admissionnumberchange NO FORCE ROW LEVEL SECURITY;
ALTER TABLE students_admissionnumberchange DISABLE ROW LEVEL SECURITY;
DROP TRIGGER students_admission_change_append_only ON students_admissionnumberchange;
DROP FUNCTION students_admission_change_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0005_admission_number_history"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
