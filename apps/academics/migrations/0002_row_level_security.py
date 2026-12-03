from django.db import migrations

FORWARD = """
ALTER TABLE academics_academicsession ENABLE ROW LEVEL SECURITY;
ALTER TABLE academics_academicsession FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON academics_academicsession
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());
"""

BACKWARD = """
DROP POLICY tenant_isolation ON academics_academicsession;
ALTER TABLE academics_academicsession NO FORCE ROW LEVEL SECURITY;
ALTER TABLE academics_academicsession DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0001_initial"),
        ("tenancy", "0003_row_level_security"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
