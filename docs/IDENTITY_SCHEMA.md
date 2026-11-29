# Identity schema — migration 0001

```mermaid
erDiagram
 USERS ||--o{ SESSIONS : authenticates
 USERS ||--o{ IDENTITY_TOKENS : verifies_or_recovers
 USERS ||--o| USER_PREFERENCES : configures
```

Implemented schema only: normalized unique email, role/status checks, hash-only token fields, expiry checks, foreign keys and unique preferences. Audio defaults off and reduced motion on. Preference volume controls are deferred. The service must enforce hash generation, atomic token consumption, verified email, revocation, role assignment and authorization; these are not implemented by schema alone.

From backend: install requirements, run python -m pytest -v, then python -m alembic upgrade head and python -m alembic current. Refresh public Tables in DBeaver. Run python -m alembic check to detect metadata drift. Do not downgrade a database containing needed data. This migration uses the existing local bootstrap role; separate migration/runtime privileges are pending. No real users should be added yet.
