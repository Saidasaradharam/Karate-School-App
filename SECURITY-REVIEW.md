# Security Review Summary

Date: 2026-12-14

This document summarizes the broad security review of the student deletion and password-management changes.

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🔴 CRITICAL | backend/routers/auth.py | 97-107 | Public registration accepts a caller-selected `UserRole`, including `super_admin`, and attacker-selected branch. | 10/10 |
| 2 | 🟠 HIGH | frontend/src/pages/superadmin/SuperAdminAdmins.jsx | 444 | Admin creation UI only requires a non-empty password; it does not enforce the backend minimum password policy. | 9/10 |
| 3 | 🟠 HIGH | backend/routers/admins.py | 15-25, 77, 138 | Admin create/update password fields lack centralized Pydantic length and bcrypt-byte validation. | 9/10 |
| 4 | 🟡 MEDIUM | backend/routers/students.py | 213-215 | Student deletion should explicitly flush student deletion before bulk-deleting the related user record, and database operations should share one protected rollback boundary. | 9/10 |
| 5 | 🟡 MEDIUM | backend/routers/auth.py | 68-94 | The legacy `/auth/create-admin` route uses separate commits for the user and Student profile, allowing a partial admin account if profile creation fails. | 9/10 |
| 6 | 🟡 MEDIUM | backend/auth/utils.py | 5-8 | The centralized bcrypt hasher raises `ValueError` for oversized passwords; direct callers without validation can receive an uncaught 500 response. | 8/10 |

## Findings requiring follow-up

### 1. Restrict public registration

The public `/auth/register` endpoint should hard-code new accounts as students or remove role selection entirely. The server should validate or restrict branch membership independently of user input.

### 2. Validate admin passwords consistently

Apply the same eight-character minimum and 72-byte maximum used by student password flows to:

- Admin creation
- Admin password updates
- Legacy `/auth/create-admin`
- Public and student registration

Mirror these constraints in the frontend and return validation responses rather than uncaught hashing errors.

### 3. Make student deletion transactional

Delete and flush Student-dependent records and the Student before deleting the User. Keep the complete operation under explicit SQLAlchemy rollback handling.

### 4. Make legacy admin creation atomic

Use one database transaction for the user and Student profile. Create both records with `db.flush()` and add no second commit. Roll back on database or hashing failures.

### 5. Centralize password validation

Pydantic models should prevent oversized passwords before they reach `hash_password`. Any unexpected hashing failure should be converted to a controlled API error.

## Verification limitations

- No test suite or test files were found.
- Runtime PostgreSQL constraint and transaction behavior was not exercised.
- Frontend browser flows were not exercised through an automated end-to-end test.
- Password-generation hash behavior was smoke-tested; the correct password succeeded and an incorrect password failed.
- Backend compilation and frontend production build passed during implementation verification.
