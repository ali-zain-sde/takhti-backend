from django.db import migrations

FORWARD = """
CREATE FUNCTION audit_event_reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit events are append-only' USING ERRCODE = 'restrict_violation';
END $$;

CREATE TRIGGER audit_event_append_only
    BEFORE UPDATE OR DELETE ON audit_auditevent
    FOR EACH ROW EXECUTE FUNCTION audit_event_reject_change();

ALTER TABLE audit_auditevent ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_auditevent FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_read ON audit_auditevent FOR SELECT
    USING (app_is_system() OR organisation_id = app_current_organisation());
CREATE POLICY record ON audit_auditevent FOR INSERT
    WITH CHECK (
        app_is_system()
        OR organisation_id IS NULL
        OR organisation_id = app_current_organisation()
        OR organisation_id IN (SELECT app_member_organisations())
    );
"""

BACKWARD = """
DROP POLICY record ON audit_auditevent;
DROP POLICY tenant_read ON audit_auditevent;
ALTER TABLE audit_auditevent NO FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_auditevent DISABLE ROW LEVEL SECURITY;
DROP TRIGGER audit_event_append_only ON audit_auditevent;
DROP FUNCTION audit_event_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
        ("accounts", "0004_row_level_security"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
