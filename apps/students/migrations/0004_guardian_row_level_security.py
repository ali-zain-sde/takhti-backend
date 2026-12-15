from django.db import migrations

FORWARD = """
ALTER TABLE students_guardian ENABLE ROW LEVEL SECURITY;
ALTER TABLE students_guardian FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON students_guardian
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());
"""

BACKWARD = """
DROP POLICY tenant_isolation ON students_guardian;
ALTER TABLE students_guardian NO FORCE ROW LEVEL SECURITY;
ALTER TABLE students_guardian DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0003_guardians"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
