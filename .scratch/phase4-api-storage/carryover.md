# Carried over from phase 3 (model adapters)

Source: the phase 3 final whole-branch review (merged to main at 09bbd4b). Read this before designing phase 4.

## Wiring the application must do

- The composition root (interfaces) wraps the counselor, not the application (phase 4 design 15.11): `TimedCounselor(VllmCounselor(...), settings.after_first_token_seconds)`. Q73's 30 s comes from settings.
- Run the 20 s first-token budget outside the graph (engine design 10.1). Nested asyncio timeouts are safe: `TimedCounselor` converts only its own deadline, and an outside cancel passes through as `CancelledError`.
- Settings:
  - A and B base URLs
  - served model names (`openit-a`, `openit-b`)
  - the prompt directory (`model-prompts/national-health-screening-1118`, phase 3 design §11.3)
  - the questionnaire directory
  - both prompt-token warning thresholds (`max-model-len − max_tokens`: 4320 and 3944)
  - the 30 s value
- The turn runner needs a catch-all for exceptions that are not port errors. The adapters raise them only for programming faults (phase 3 design §11.9).
- Close the counselor stream with `contextlib.aclosing` where the reply is collected.
- One `AsyncOpenAI` per server is enough. `with_options` copies share the connection pool, so the application owns the client's `aclose()`.
- The shared client policy (`adapters/llm/client_policy.py`) fixes the timeouts at read 60 s and connect 5 s. If phase 4 makes them configurable, change it there.

## Small follow-ups worth folding into phase 4 work

- `FakeOpenAIServer` ignores `first_delay`/`chunk_delay` for non-stream replies. Phase 4 needs a slow non-stream A to test the 20 s budget.
- The loader could reject a CHOICE field with no choices. Today the A schema would get `enum: []`. The committed questionnaire has none.
- Add a one-line `Draft202012Validator.check_schema` test for the A schema.
- The A request test uses a deny list of generation keys. Switch it to an exact key set, as the B test does.
- `TimedCounselor` closes only inner async generators. `getattr(chunks, "aclose", None)` would cover other iterators.
- If the e2e test is ever automated, wrap it in an overall `asyncio.timeout`.
