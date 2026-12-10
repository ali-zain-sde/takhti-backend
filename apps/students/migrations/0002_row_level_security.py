from django.db import migrations

TABLES = ("students_family", "students_student")

FORWARD = "\n".join(
    f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON {table}
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());
"""
    for table in TABLES
)

BACKWARD = "\n".join(
    f"""
DROP POLICY tenant_isolation ON {table};
ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
"""
    for table in TABLES
)


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0001_initial"),
        ("tenancy", "0003_row_level_security"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
