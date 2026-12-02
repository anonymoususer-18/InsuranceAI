# auth-service (port 8001, prefix /api/auth)

Owns users and credentials; the only service that **issues** JWTs.

- Passwords: `app/passwords.py` — PBKDF2-SHA256, per-user random salt, `hmac.compare_digest`.
  Never log or return a password or hash. Never lower `PASSWORD_HASH_ITERATIONS` outside tests.
- Login must not reveal whether an email exists: same 401 `invalid_credentials` + `dummy_verify`.
- `role` is never read from request bodies. Admin exists only via `ADMIN_EMAIL`/`ADMIN_PASSWORD`
  bootstrap at startup.
- Emails are stored lower-cased; uniqueness is case-insensitive.
- Token claims: `sub`, `email`, `role`, `iat`, `exp`, `iss=insurehub-auth` (see
  `insurehub_common/auth.py`). Changing claims affects all 6 services — update the shared lib.

Tests: `tests/test_auth_api.py` (API), `tests/test_passwords.py` (hashing).
Run: `../../.venv/Scripts/python -m pytest` from this folder.
