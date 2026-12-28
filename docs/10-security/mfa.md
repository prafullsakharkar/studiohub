# Multi-factor authentication

Time-based one-time passwords (TOTP) with recovery codes. Source: `backend/apps/identity/services/mfa/`,
`config/settings/components/security.py`, ADR-0038.

## Who must use it

| Group | Setting | Default |
| ----- | ------- | ------- |
| Staff | `MFA_REQUIRE_STAFF` | required |
| Superusers | `MFA_REQUIRE_SUPERUSER` | required |
| Vendor and client project members | `MFA_REQUIRE_EXTERNAL` | required |
| An account an administrator ticks | **Require two-factor sign-in for this login** on the person's Account tab (`User.mfa_required`, ADR-0039) | off |
| Every local account | `MFA_REQUIRE_ALL` (environment) | on in production when unset, off elsewhere (ADR-0038); the templates and the studio's server set it to `false` (2026-12-28) |

Unticking an account's box removes only that rule: the others in the table still apply. An account that
already enrolled keeps being asked for its code until the factor is removed (the person on their Security
page, or an administrator with **Reset two-factor authentication** on the Account tab).

A required user who has not enrolled gets a restricted session (`403 mfa_enrollment_required`) until they
do; see `jwt.md`.

## Login flow

A correct password for an MFA-enabled account returns a short-lived challenge (5 minutes, no session, no
API access). A valid TOTP code or recovery code exchanges it for a session.

## Controls

- **Lockout:** 5 failed attempts lock MFA verification for 15 minutes.
- **Recovery codes:** 10 per set, stored hashed, expire after 365 days; regenerating starts a new set.
- **Secrets at rest:** TOTP secrets are encrypted with Fernet keys from `MFA_ENCRYPTION_KEY` (comma
  separated for rotation: the first encrypts, all decrypt). Without a key, secrets cannot be stored or
  read (fails closed). `MFA_ENCRYPTION_ENABLED=false` stores new secrets in plaintext; `manage.py check
  --deploy` warns (identity.W003) while it is off.
- **Reset:** a user who loses their factor needs a recovery code or a reset by another administrator.
- **Trusted devices:** see `trusted-devices.md`.
