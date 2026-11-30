# Login Theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keycloak's login, sign-up and other login-flow pages of the openit realm take the app's look through a child theme of `keycloak.v2`.

**Architecture:** One theme folder `deploy/keycloak/themes/openit/login/` (theme.properties, `resources/css/openit.css`, `resources/img/` with copies of the two logos), mounted read-only into the keycloak service at `/opt/keycloak/themes/openit`; the realm file selects it (`loginTheme`) and names the realm for the title (`displayNameHtml`). Static tests tie the copies and colours to the web app's files.

**Tech Stack:** Keycloak 26.8.2 (pinned image), PatternFly 5 CSS variables, Docker Compose, pytest, Playwright (browsers in Docker).

**Spec:** `docs/superpowers/specs/2026-11-30-login-theme-design.md`

## Global Constraints

- Facts read from the pinned image (`org.keycloak.keycloak-themes-26.8.2.jar`, `theme/keycloak.v2/login/theme.properties`): `parent=base`, `import=common/keycloak`, `styles=css/styles.css`, `stylesCommon=vendor/patternfly-v5/patternfly.min.css vendor/patternfly-v5/patternfly-addons.css`, `darkMode=true`. The header is `<header id="kc-header"><div id="kc-header-wrapper" class="pf-v5-c-brand">` holding the sanitized `realm.displayNameHtml`.
- Child theme: `parent=keycloak.v2`, `import=common/keycloak`, `styles=css/styles.css css/openit.css`, `darkMode=false`; do not override templates (`.ftl`).
- Colours in `openit.css` equal the tokens in `web/src/styles/tokens.css` (`--color-accent #002878`, `--color-accent-text`, `--color-surface #f2f2f2`, `--color-background`, `--color-text`, `--color-text-muted`, `--color-focus`, `--color-line`); a test enforces equality; font stack equals `--font-body`.
- The two logo files equal `web/src/assets/brand/yonsei-seal.png` and `openit-logo.png` byte for byte (test).
- No behaviour, field, message or security setting of Keycloak changes; strict CSP unaffected (same-origin CSS and images only).
- WCAG 2.2 AA: text 4.5:1, non-text 3:1, visible focus; logos decorative (CSS background).
- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports, and the web checks. Container tests one file at a time with `-m integration`.
- Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`. Do not touch Docker containers/networks named `openit_*`.

## Review Focus

1. The theme folder not found at runtime (wrong mount path or name) silently falls back to the default theme.
2. A realm re-apply by keycloak-config-cli resets `loginTheme` or the display name.
3. Dark mode or a narrow (320px) window breaking the look or contrast.
4. Error messages, required-field marks and password-visibility buttons losing contrast under the new colours.
5. The browser tests' Keycloak selectors (`#kc-login`, `#kc-registration a`) still found.

---

### Task 1: The openit login theme

**Files:** create `deploy/keycloak/themes/openit/login/theme.properties`, `.../resources/css/openit.css`, `.../resources/img/yonsei-seal.png`, `.../resources/img/openit-logo.png`, a static test (e.g. `tests/deploy/test_keycloak_theme.py`); modify `compose.yaml` (keycloak volumes), `deploy/keycloak/openit-realm.json` (`loginTheme`, `displayName`/`displayNameHtml`), an existing container test that loads the login page (add: the page links `/resources/.../login/openit/css/openit.css` and that URL answers 200; also the registration page), `tests/browser/test_web_flow.py` (add `watch.shot` beside the existing Keycloak `watch.screen` calls), `docs/operations/install.md` or runbook if they describe Keycloak's look or files (and `tests/test_operations_docs.py` stays green), `docs/adr/0018-*.md` (change note).

- [ ] Failing static tests; implement theme and config; static tests pass.
- [ ] Container test (the one file that covers the login page) passes with `-m integration`.
- [ ] Browser test file passes; screenshots of Keycloak login and registration (wide and 320) saved to `OPENIT_SCREENSHOT_DIR` for the controller.
- [ ] Commit "Dress Keycloak's login pages in the app's look".
