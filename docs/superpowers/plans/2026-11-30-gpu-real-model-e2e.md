# GPU Real-Model E2E Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the install bundle with the real models on the GPU server, complete one whole visit as the patient, measure the 20-second first-character budget, record the results and terminate the server.

**Architecture:** Two small code tasks on this PC (the real-model test takes the model key; a loopback-only compose override for the GPU server; a turn-by-turn visit tool over `/api/v1`), then server tasks the controller runs itself over `ssh massedcompute`.

**Tech Stack:** Docker Compose, vLLM 0.34.0, httpx, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-11-30-gpu-real-model-e2e-design.md`. Background: `.scratch/phase7-deploy/carryover.md` (GPU checklist), `compose.yaml`, `deploy/openit.env.example`.

## Global Constraints

- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports. Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- On the server the proxy publishes only on `127.0.0.1`; nothing listens on a public address.
- Only the read token (`~/.claude/hf-token-read`) is used, only in the server's `.env` (mode 600). No token, password or patient text in logs that leave the server, commits or notifications.
- `OPENIT_VLLM_GPU_MEMORY_UTILIZATION=0.225` (24 GB × 0.45 on a 48 GB card); `OPENIT_ADDRESS_LIMITS=on`.
- No path outside the repository in committed files.
- Terminate only after results and logs are on this PC and nothing remains to run on the server.

## Review Focus

1. The visit tool must time from sending the turn to the first counselor text event, not to the first byte of the response or a keep-alive (Task 2).
2. An expired access token during a long visit must not end the visit (Task 2: the tool gets a fresh token per command).
3. A turn that fails (409 out of date, 5xx, a stream that ends without text) must be printed as a failure with its problem type, never as an empty reply (Task 2).
4. The override must not let the proxy publish on all interfaces when merged with `compose.yaml` (Task 1).
5. The real-model test must send the key the servers require (Task 1).

---

### Task 1: The real-model test takes the key; the GPU override

**Files:** Modify `tests/e2e/test_real_vllm.py`; create `tests/deploy/compose.gpu.yaml`; test in `tests/deploy/test_compose_static.py`.

**Interfaces:**
- `test_real_vllm.py` sends `OPENIT_VLLM_API_KEY` (default `"EMPTY"`) to both clients.
- `compose.gpu.yaml`, used as `docker compose -f compose.yaml -f tests/deploy/compose.gpu.yaml`: proxy ports `127.0.0.1:443:443`, `127.0.0.1:8443:8443`, `127.0.0.1:80:80` (`!override`); `vllm-a` and `vllm-b` keep the real image and add `127.0.0.1:8001:8000` / `127.0.0.1:8002:8000`.

- [ ] Failing tests: the merged config publishes only on `127.0.0.1` (every port of every service) and vllm-a/b keep `vllm/vllm-openai:v0.34.0@sha256:…`; the real-model test module reads the key from the environment (a test that sets the variable and checks what the module would send, without a server).
- [ ] Implement; checks pass. Commit "Run the real models on the GPU server from loopback".

### Task 2: The visit tool

**Files:** Create `tools/real_visit.py`; test `tests/tools/test_real_visit.py` (create the package if needed).

**Interfaces:** `uv run python -m tools.real_visit --state <file> <command>` against `https://<domain>` through a host and port given by `--connect host:port` (the proxy on the server's loopback):
- `setup --username U --password P`: creates and approves a patient in the openit realm (Keycloak admin API on 8443 with the install's config service client, the same way `tests/deploy/proxy_support.py` approves), logs in through the web flow, issues an API key, writes client id and secret to the state file (mode 600).
- `start`: creates a session over `/api/v1/sessions`, then prints the first counselor reply.
- `turn TEXT`: posts one turn, reads the SSE stream, prints the reply, `first_text_s` (from sending to the first counselor text event), `total_s`, and the failure's problem type if any.
- `form`: prints the questionnaire's answered fields.
- A fresh bearer token for each command (client credentials).
- Pure functions with unit tests: the SSE event reader and `first_text_seconds(events, sent_at) -> float | None`.

- [ ] Failing tests: the timing ignores comments/keep-alives and non-text events; a stream with no text yields a printed failure, not an empty reply; a 409 prints `/problems/turn-out-of-date`; one end-to-end test runs `start` and `turn` against the app with a fake model (existing `tests/support` fakes, no Docker).
- [ ] Implement; checks pass. Commit "Add a tool to run a visit turn by turn".

### Task 3 (controller, server): bring-up

- [ ] Copy the repository at HEAD to the server; `.env` from the example with random secrets (letters, digits), `openit.test` / `auth.openit.test`, a self-signed certificate for both names, the test password list, `OPENIT_HF_REPO`/`OPENIT_HF_REVISION` (full commit hash)/`OPENIT_HF_TOKEN`, the constraints' two values, `OPENIT_VLLM_API_KEY`.
- [ ] `docker compose -f compose.yaml -f tests/deploy/compose.gpu.yaml up -d --build`; record: fetch duration and sizes, each vLLM's load time, KV cache size and max concurrency from the logs, B waiting for A, GPU memory per process, readiness of the app.

### Task 4 (controller, server): the visit

- [ ] `OPENIT_VLLM_A_URL=http://127.0.0.1:8001/v1 OPENIT_VLLM_B_URL=http://127.0.0.1:8002/v1 OPENIT_VLLM_API_KEY=… uv run pytest -q -m e2e tests/e2e/test_real_vllm.py` on the server.
- [ ] One whole visit with the tool, answering as a patient until the questionnaire ends; every turn's `first_text_s` ≤ 20.
- [ ] `on` limits: repeated wrong logins reach 429.

### Task 5 (controller): records and terminate

- [ ] Copy logs and measurements to this PC (no secrets); write `docs/research/gpu-real-model-e2e.md`; update the carryover's GPU checklist; commit.
- [ ] Terminate the instance through the API; confirm it is gone; report.
