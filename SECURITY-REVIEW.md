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

The public `/auth/register` endpoint does not require authentication and currently accepts the caller-provided `role` and `branch_id` values.

- Because `role=data.role` is accepted directly, an unauthenticated caller can send `role: "super_admin"` and create an account with full super-admin privileges.
- Because `branch_id=data.branch_id` is accepted directly, a caller can also select a branch they are not authorized to join.
- The frontend registration form is not an access-control mechanism. Removing the role and branch fields from the frontend does not prevent direct API requests.
- A successful super-admin registration could expose all students, branches, fees, administrators, and administrative actions. It could also allow unauthorized account, branch, or password changes.

Remediation:

- Remove `role` and `branch_id` from the public registration request model.
- Always assign `UserRole.student` on the server.
- Validate that the selected branch exists and is active, or obtain branch membership through an approved registration or branch-request flow.
- Do not expose a public account-type or privileged-role field.
- Add a regression test that sends `role: "super_admin"` and verifies it is rejected or ignored.
- If role selection is ever needed, move it behind an authenticated super-admin-only endpoint.

Super-admin accounts should only be created or promoted through protected administrative workflows.

### 2. Validate admin passwords consistently

The super-admin admin-management UI and backend must enforce the same password policy for every admin account and password update.

Currently, password creation through the UI only checks that a value is present. The current [SuperAdminAdmins.jsx](/C:/Projects/Karate-School-App/frontend/src/pages/superadmin/SuperAdminAdmins.jsx) submission logic does not enforce a minimum length or the bcrypt-safe 72-byte limit before sending a password.

The backend admin creation and update models in [admins.py](/C:/Projects/Karate-School-App/backend/routers/admins.py) now use Pydantic password validation, but these controls must remain consistent across every admin password path:

- Admin creation
- Admin password updates
- Legacy `/auth/create-admin`
- Public and student registration

Required policy:

- Minimum: 8 characters.
- Maximum: 72 UTF-8 bytes because of bcrypt's underlying limit.
- Admin creation: require a password and reject weak or oversized values.
- Admin editing: require validation only when a replacement password is supplied; an empty password should continue to mean "keep the existing password."
- Frontend: provide matching `minLength`, `maxLength`, and UTF-8 byte validation where necessary.
- Backend: perform validation in Pydantic or a shared validator before calling `hash_password`.
- Unexpected hashing or database failures must return controlled 4xx/5xx responses, not uncaught exceptions.

Mirroring validation in the frontend improves the user experience but is not a security boundary. The backend remains authoritative.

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

## Remediation status

- Finding 1: Public registration now rejects every role other than `student` while retaining `branch_id`; the branch field remains available for student registration.
- Finding 2: Admin create/update password fields now have frontend length and UTF-8 byte checks plus backend Pydantic and bcrypt-byte validation.
- Public registration now verifies that `branch_id` belongs to an active branch and locks that branch row during account creation.
- Public registration now converts duplicate-email integrity failures into a controlled 409 response.
- Duplicate promotion-request route implementations were removed so each method/path has one reachable handler.
- Finding 3: Fixed by adding Pydantic password validation to admin create and update models.
- Finding 4: Fixed by deleting and flushing the Student before deleting the User within one rollback-handled transaction.
- Finding 5: Fixed by making legacy admin creation atomic with `db.flush()` and one commit.
- Finding 6: Fixed by enforcing password byte limits in Pydantic for login, registration, admin creation/update, and password-change routes, with database error rollback handling.
