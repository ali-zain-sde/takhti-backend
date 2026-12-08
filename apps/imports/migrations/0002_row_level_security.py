from django.db import migrations

FORWARD = """
ALTER TABLE imports_importbatch ENABLE ROW LEVEL SECURITY;
ALTER TABLE imports_importbatch FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON imports_importbatch
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());
"""

BACKWARD = """
DROP POLICY tenant_isolation ON imports_importbatch;
ALTER TABLE imports_importbatch NO FORCE ROW LEVEL SECURITY;
ALTER TABLE imports_importbatch DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("imports", "0001_initial"),
        ("tenancy", "0003_row_level_security"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
