# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Source of truth

`NoneCommit/requirements.md` is the requirements baseline. Read it before any design or implementation. It is gitignored, so it exists only on this PC. `(Qn)` tags refer to the user's Q&A numbers. Section 15 lists superseded Qs; follow the section body, which already applies them.

The project is a self-hosted 문진 (medical intake questionnaire) service. Two fine-tuned Qwen3 models served by vLLM act together as the 상담원:
- **A (interpreter):** takes one patient utterance plus state and returns JSON (`values[]`, `action`, `next_item`, `targets`, ...).
- **B (counselor):** takes A's decided action and values and streams the reply text.

Definitions of action, status, field keys, and state come from the system prompts in the requirements appendix. Model input and output are defined by their shape (the keys and the kind of content under each key), and the training data is the authority on that shape. Build model input in that shape from the questionnaire data, with each key holding the right kind of content. Its content may differ from the training strings (Q80); do not reproduce training rows.

## Commands

```
uv sync                                         # install dependencies
uv run pytest                                   # all tests except container tests
uv run pytest tests/path/test_x.py::test_name   # one test
uv run pytest -q -m integration <file>          # container tests (Docker), one file at a time
OPENIT_VLLM_A_URL=… OPENIT_VLLM_B_URL=… uv run pytest -m e2e   # real-model tests (GPU server)
#   optional OPENIT_VLLM_A_MODEL / OPENIT_VLLM_B_MODEL: served model names (default openit-a / openit-b)
uv run ruff check . && uv run ruff format --check .
uv run mypy                                     # src and tests, strict
uv run lint-imports                             # layer dependency direction
uv run openit-serve                             # run the app
uv run openit-admin errors list                 # operator commands on the server
uv run openit-admin db upgrade                  # apply migrations
uv run openit-admin keys revoke --owner <id>    # delete all of one patient's API keys (Q86)
uv run openit-admin keys sweep [--delete]       # list (or delete) key clients the database has no row for (Q93)
uv run pytest -q -m integration tests/deploy/test_keycloak_realm.py  # Keycloak container test; OPENIT_TEST_KEYCLOAK_IMAGE overrides the image
uv run pytest -q -m integration tests/browser/<file>  # browser tests (browsers in Docker); OPENIT_TEST_PLAYWRIGHT_IMAGE overrides the image
uv run pytest -q -m integration tests/deploy/<file>   # install-bundle tests: whole compose project with a fake model server; OPENIT_TEST_*_IMAGE override images
OPENIT_TEST_MODELS_DIR=<weights dir> uv run pytest -q -m integration tests/deploy/test_models.py -k this_gpu  # optional vLLM smoke on this PC's GPU

deploy/new-env.sh test|prod [options]                # writes .env (random secrets; test: openit.localhost names, self-signed cert, 127.0.0.1 only); refuses an existing .env
cp deploy/openit.env.example .env && chmod 600 .env   # or fill the settings by hand; never commit .env
docker compose up -d --build --force-recreate        # first start and every update (Q49); plain `up -d` misses changed code, nginx files and certificates
docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>  # first admin, password shown once (Q59); --no-deps or the realm is applied again
docker compose exec backup /opt/openit/backup.sh now  # one backup round now (daily rounds run by the backup service, Q27)
deploy/restore.sh <round> [--yes]                    # restore both databases from one round (destructive; asks first)
deploy/release-check.sh <empty dir>                  # SBOMs and the HIGH/CRITICAL gate (Trivy); accepted findings go in deploy/trivyignore.yaml

npm --prefix web ci                             # web app (React) dependencies, from the lockfile only
npm --prefix web run dev:mock                   # every screen on a fake API (MSW), no server; see web/README.md
npm --prefix web test                           # component tests (Vitest)
npm --prefix web run lint && npm --prefix web run typecheck
npm --prefix web run build                      # writes web/dist
npm --prefix web run check:api                  # generated API types match web/openapi.json
uv run python -m openit.interfaces.export_openapi web/openapi.json  # after an API change, then gen:api
```

Every commit must also pass the web tests, lint and typecheck. Add npm dependencies with `--before=<date 7 days ago>`: npm older than 11.10 ignores `min-release-age`. Serve the web screens by setting `OPENIT_WEB_DIR` to the built `web/dist`.

The app needs the Keycloak settings to start: `OPENIT_KEYCLOAK_PUBLIC_URL`, `OPENIT_KEYCLOAK_INTERNAL_URL`, `OPENIT_WEB_CLIENT_SECRET`, `OPENIT_BACKEND_CLIENT_SECRET`, `OPENIT_PUBLIC_BASE_URL`, `OPENIT_SESSION_SECRET` and `OPENIT_ADDRESS_LIMITS` (`on` or `off`, no default: `on` on plain Linux, `off` on Docker Desktop, ADR 0014) (`src/openit/interfaces/settings.py`).

Operator procedures live in `docs/operations/` (install, runbook); `tests/test_operations_docs.py` checks every name they mention, so update both together. The bundle's compose project is `openit-intake`; each deploy test uses its own project name. Another project on this PC owns the `openit_*` containers and networks: leave them alone. Plain Linux needs Docker Engine 28 or later, or the master console on `127.0.0.1:8443` is reachable from the local network (ADR 0015).

## Data and path rules

- Training data: `NoneCommit/openit-dataset1118/lora_{a,b}_{train,val,test}.jsonl`. These files are read-only and large (the A train file is about 137 MB). Stream them; never load a whole file at once. They define the shape of model input and output, plus the model's field keys and value codes. The questionnaire itself (items, sentences, choices, branching) comes from the official form (Q80, Q81).
- Model weights on this PC: `/home/user/sdabin/models/merged_{A,B}_1118_w4a16`. In deployment, the weights come from the private HF repo `Sdabin1209/OpenitModel`, pinned by commit hash.
- Code and tests take every external location (dataset, weights) from config or environment variables. Never write a path outside the repo into code, absolute or relative.
- `NoneCommit/` is never committed. The questionnaire data file is built from the official form (Q81) and is a service artifact that is committed.

## Architectural invariants

These come from requirements §0, §5, and §11. Each one constrains several modules at once:

- **The framework never checks or rewrites model logic.** The vLLM structured output enforces A's schema, which contains only allowed lists: question IDs plus `END`, field names, value kinds, and choices. A's output is parsed into Pydantic types and nothing more. The only format violation is a parse failure, which gets exactly one retry.
- **The framework does no interpretation or language processing.** Model input is built in the training shape from the questionnaire data; its content may differ from the training strings (Q80), and the framework does not reproduce training rows. The framework moves model output along, looks up phrases in the data, and applies only the data's own rules (order, branching). No grammar, particles, or number reading, and no Korean phrase strings, in `src/` (error messages excepted).
- **The official form is the authority for the questionnaire (Q81).** Items, fields, choices, and branching come from `docs/research/national-screening-form-2026.md`. The question sentences given to B (`phrases.yaml` `questions:`) keep the form's meaning and key terms but are written as speech, because B repeats them nearly verbatim (Q103, ADR 0021); the form's wording stays in `questionnaire.json`. Field keys and value codes follow the training data, but where the form is wider than the training data, the form wins.
- **The framework, not model A, decides the next item.** A's `next_item` is a model-building mistake: it stays in A's schema (to keep the trained output shape) but the service ignores it. The next item follows the questionnaire data's order and enable conditions (requirements §4 "다음 문항"). All questionnaire-specific rules (order, branching, wording) live in the questionnaire data file; none are hard-coded in the framework. The training data stays untouched.
- **Call the models under training conditions:** `enable_thinking=false`, generation settings from the model folder's `generation_config.json`, the chat template from `chat_template.jinja`, and output caps of A = 800 tokens and B = 1.5 × the maximum output length measured in the training data.
- **One domain module = one file = one LangGraph node function.** Each module has its own input and output schemas, sees only its own input, and has one reason to change. External systems (DB, model server) sit behind ports, and adapters live in the outer layer. Node modules never import each other; they meet only through their schemas. A pure function that several modules share lives in a shared pure-function module outside `openit/domain/turn/` (`enablement`, `progress`; design §9.4, requirements §11 supplement), and a shared constant or type lives in `types.py`. The lint-imports contract "Turn nodes do not import each other" checks this; add every new node module to it. Persistence and commit happen once, outside the graph, after it finishes. Types used by two or more modules live in a single shared-types file. Before relying on LangGraph's per-node input schema filtering, verify it against the installed version.
- **Layer direction is enforced by `lint-imports`:** `interfaces` → (`application` | `adapters`) → `domain`, and `application`/`adapters` never import each other. When a phase adds an external I/O library (fastapi, sqlalchemy, openai, httpx, authlib, ...), add it in the same commit to an import-linter `forbidden` contract for `openit.domain` (create that contract with the first such library).
- **Use one large standard tool for each job** (e.g., FastAPI) instead of composing small pieces, and never write a custom installer. Record the reason for every tool choice. `jinja2` was removed from the dependencies with the phrase layer and does not return: the web screens are a React app in `web/` (Q89, ADR 0013).

## Testing

- Write tests first (TDD). The TDD tests together form the E2E.
- Model-free tests run on this PC (WSL2). Run heavy tests one at a time with CPU and memory limits.
- Real-model tests run on a rented massedcompute GPU server, only after the non-model parts pass. The user opens the instance; agents never open one, and terminate it as soon as the tests finish.
- Dataset-backed tests read `OPENIT_DATASET_DIR`: they skip when it is unset or empty, and error (naming the problem) when it is set but not a directory or missing any `lora_*` file; select heavy tests with `-m dataset`, `-m integration`, or `-m e2e` and run them one at a time.

## Working process

Follow the superpowers flow: judge → design → review → execute (§13), and use the superpowers and mattpocock skills where they fit (the user's standing instruction). Take the recommended option without asking the user (requirements §13; reconfirmed by the user on 2026-11-28) and report results and the calls you made. Ask only for decisions that are truly the user's: spending money, opening external accounts or servers, irreversible or outward-facing actions.

- Give each reviewer `NoneCommit/requirements.md` and the user's decisions, and have them check that every decision traces to a requirement or a user decision.
- Never rewrite existing commits (no rebase, amend, or force-push). Fix mistakes with a new commit.
- Every commit must pass the test suite (`uv run pytest -q`) on its own.
- Run subagents in the background.

## Agent skills

### Issue tracker

Issues and specs are local markdown files under `.scratch/<feature>/` (chosen before the GitHub remote existed; switch via `docs/agents/issue-tracker.md` if issues move to GitHub). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default role strings (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`), recorded as a `Status:` line in each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
