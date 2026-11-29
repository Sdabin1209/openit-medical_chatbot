# Phase 7 Part 3: Operations — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Daily backups with a one-command restore, a first-admin command, master lockout, a release check, a request-smuggling test, and the install and operations documents, each proven by a test or a cited procedure.

**Architecture:** New compose service `backup` (pinned PostgreSQL image, own schedule loop) writing to a host directory; host script `deploy/restore.sh`; first-admin script run in the Keycloak image through `docker compose run --rm`; Trivy for SBOM and vulnerabilities; Korean documents in `docs/operations/`.

**Tech Stack:** Docker Compose, PostgreSQL 18.7 (`pg_dump`, `pg_restore`), Keycloak 26.8.2 kcadm, nginx 1.30.8, Trivy, pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-phase7c-operations-design.md` (read its "설계 확인 뒤 정한 것"). Background: `.scratch/phase7-deploy/carryover.md` ("For part 3"), `docs/security/asvs-5-l2.md`, `docs/adr/0015-*`.

## Global Constraints

- TDD. Deploy tests in `tests/deploy/`, marked `integration`, one file at a time, own compose project names, everything created is removed; nothing published on non-loopback addresses.
- Every commit passes `uv run pytest -q`, ruff, mypy, lint-imports; web checks unaffected.
- Images pinned by tag and digest; new images (Trivy) recorded in `docs/research/compose-bundle.md` §2 with the date checked.
- Required settings use `${VAR:?message}`; secrets reach containers only as environment variables, never on a command line or in a log.
- Backups: round folder 0700, files 0600, root-owned; 14 days kept; Korean time (`Asia/Seoul`).
- No path outside the repository in committed files. Never commit `NoneCommit/`, `.env`, certificates, keys, backups. Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md` (the controller does).
- An unexplained failure gets at most 15 minutes, then is recorded.

## Review Focus

1. A backup interrupted half-way must never look like a finished round (Task 1).
2. Restore with a round name that does not exist, or a partial round, must change nothing (Task 2).
3. Restore must not run while the app or Keycloak still serves (Task 2).
4. The first-admin password must not appear in `docker compose logs`, `ps`, or the shell history (Task 3).
5. A second first-admin run, including when the only admin is disabled, must refuse (Task 3).

---

### Task 1: The backup service

**Files:** `compose.yaml`, `deploy/backup/backup.sh` (create), `deploy/openit.env.example`, `tests/deploy/test_backup.py` (create), `tests/deploy/compose.test.yaml` if needed.

**Interfaces:**
- Settings: `OPENIT_BACKUP_DIR` (required, absolute host path), `OPENIT_BACKUP_TIME` (optional, `HH:MM`, default `03:00`, Korean time).
- Service `backup`: pinned PostgreSQL image, `internal` network only, depends on a healthy `postgres`, gets only `OPENIT_POSTGRES_PASSWORD` (as `PGPASSWORD`-style env), `restart: unless-stopped`; default command waits until the next `OPENIT_BACKUP_TIME` each day and runs one round.
- `docker compose exec backup /opt/openit/backup.sh now` runs one round at once and prints the round name.
- A round: `<OPENIT_BACKUP_DIR>/<YYYYMMDD-HHMMSS>/{openit.dump,keycloak.dump}` (`pg_dump -Fc`), written under a temporary name and renamed when both are complete; rounds older than 14 days removed after a successful round; an invalid `OPENIT_BACKUP_TIME` stops the service with a message naming it.

- [ ] Failing tests: compose refuses an unset `OPENIT_BACKUP_DIR`; `now` makes one round with both dumps that `pg_restore --list` reads; modes 0700/0600; a round older than 14 days is removed and a newer one kept; a failed dump (wrong password) leaves no round and exits non-zero; an invalid time is refused by name; the schedule's next-run calculation (unit-test the function in the script or a small helper).
- [ ] Implement. Commit "Back up both databases every day".

### Task 2: Restore in one command

**Files:** `deploy/restore.sh` (create), `tests/deploy/test_restore.py` (create).

**Interfaces:** `deploy/restore.sh <round> [--yes]` from the repository root with `.env` beside `compose.yaml`: checks the round is complete; without `--yes` shows the round and the two databases and asks; stops proxy, app and Keycloak; drops and recreates both databases with their owners; `pg_restore` both through the `backup` service's image; runs the update command; prints `openit-admin keys sweep` (listing only). Exit non-zero and changes nothing for a missing or partial round.

- [ ] Failing test (one bundle): patient, session with answers, API key; backup `now`; change data (new answer, delete the key); restore; the old answers are back, the key works again, the new answer is gone, sweep output printed. Plus: a missing round and a partial round change nothing.
- [ ] Implement. Commit "Restore both databases with one command".

### Task 3: First admin and master lockout

**Files:** `deploy/keycloak/first-admin.sh` (create), `deploy/keycloak/set-master-url.sh`, `compose.yaml` (mount), `tests/deploy/test_first_admin.py` (create), `tests/deploy/test_realm_apply.py`.

**Interfaces:**
- `docker compose run --rm keycloak-master /opt/openit/first-admin.sh <username>`: refuses when `openit-admins` has any member (enabled or not); creates the user in openit, adds it to `openit-admins`, sets a random temporary password and the required actions update password and configure OTP; prints the username and the password once to standard output; exit codes documented in the script.
- `set-master-url.sh` also sets on master the openit realm's lockout values (`bruteForceProtected`, `permanentLockout`, `failureFactor`, `bruteForceStrategy` and the wait values as in `openit-realm.json`).

- [ ] Failing tests: the command makes a working account whose first login demands the password change and OTP setup; the password is in neither `docker compose logs` nor the container list afterwards; a second run refuses, also when the first admin is disabled; master locks a user after `failureFactor` wrong passwords and the setting survives a second apply.
- [ ] Implement. Commit "Make the first admin with one command and lock out guessing on master".

### Task 4: Request smuggling through the proxy

**Files:** `tests/deploy/test_proxy.py`, `deploy/nginx/` only if a case gets through.

- [ ] Failing-or-pinning tests on both hosts: `Content-Length` with `Transfer-Encoding: chunked`; two `Content-Length` values; a malformed chunk size; an HTTP/2 request whose body length differs from `content-length`. Each is refused (400) by the proxy itself and reaches neither app nor Keycloak (their logs or a counter show no request). Fix nginx only if a case passes through. Commit "Check that the proxy refuses smuggled requests".

### Task 5: The release check

**Files:** `deploy/release-check.sh` (create), `docs/research/compose-bundle.md` (§2 Trivy pin), `tests/deploy/test_release_check.py` (create).

**Interfaces:** `deploy/release-check.sh <output dir>` runs the pinned Trivy image on `uv.lock`, `web/package-lock.json` and every image pinned in `compose.yaml` and `Dockerfile`: writes a CycloneDX SBOM per target and a vulnerability report; exits non-zero when a HIGH or CRITICAL vulnerability with a fixed version exists. Before writing it, confirm the pinned Trivy reads `uv.lock` (cite the release note) and check its recent advisories.

- [ ] Failing tests: the script names every pinned image in `compose.yaml` and `Dockerfile` (static); one integration run on this PC writes the SBOMs and the report (network allowed for Trivy's database; send nothing about the user or the project).
- [ ] Implement. Commit "Check dependencies and images before a release".

### Task 6: Install and operations documents

**Files:** `docs/operations/install.md`, `docs/operations/runbook.md` (create, Korean), `tests/test_operations_docs.py` (create).

- [ ] Write both from the carryover's "For part 3" (install document, runbook additions, GPU checklist results, the release check, backup and restore, first admin, master admin by `kc.sh bootstrap-admin user`, secret rotation, account incident order, password list criteria and how to build it, NTP, Prometheus attach, log driver override). State untested advice as untested.
- [ ] Failing test first: every `OPENIT_` name and every `deploy/` path and `openit-admin` subcommand the documents mention exists (settings sample, files, CLI help). Commit "Write the install and operations documents".

### Task 7: Records

**Files:** `docs/security/asvs-5-l2.md`, `docs/adr/0016-*.md`, `.scratch/phase7-deploy/carryover.md`.

- [ ] ASVS: the 17 rows still 7단계 몫 become 충족 or 예외, each citing a test or a section of `docs/operations/`; appendix K's vLLM line from `docs/research/gpu-real-model-e2e.md`. ADR 0016: backups by an in-bundle service (options and why). Carryover: strike what part 3 did, leave the rest with a pointer. Commit "Record part 3".
