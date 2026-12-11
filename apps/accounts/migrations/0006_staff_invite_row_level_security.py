from django.db import migrations

FORWARD = """
ALTER TABLE accounts_staffinvite ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts_staffinvite FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON accounts_staffinvite
    USING (app_is_system() OR organisation_id = app_current_organisation())
    WITH CHECK (app_is_system() OR organisation_id = app_current_organisation());

CREATE FUNCTION app_staff_invite_organisation(invite_token_hash text) RETURNS uuid
LANGUAGE sql STABLE SET app.is_system = 'on' AS
$$ SELECT organisation_id FROM accounts_staffinvite WHERE token_hash = invite_token_hash $$;
"""

BACKWARD = """
DROP FUNCTION app_staff_invite_organisation(text);

DROP POLICY tenant_isolation ON accounts_staffinvite;
ALTER TABLE accounts_staffinvite NO FORCE ROW LEVEL SECURITY;
ALTER TABLE accounts_staffinvite DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_staff_invites"),
        ("tenancy", "0003_row_level_security"),
    ]

    operations = [
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
