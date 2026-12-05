# Support Agent – Backend

FastAPI service: RAG + tool-calling support agent with human approval, guardrails and OTel tracing.

## Quickstart

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
cp .env.example .env            # set LLM_API_KEY (free Gemini key) or use the Ollama profile
docker run -d -p 5432:5432 -e POSTGRES_USER=support -e POSTGRES_PASSWORD=support \
  -e POSTGRES_DB=support pgvector/pgvector:pg16
alembic upgrade head
python -m app.cli ingest data/sample_policies
uvicorn app.main:create_app --factory --reload
```

Dev token: `POST /v1/dev/token {"subject":"cust_alice","role":"customer"}` (only when `APP_ENV=dev`).
Mock orders: `cust_alice` → ORD-1001 (delivered), ORD-1002 (placed), ORD-1003 (delivered, outside refund window); `cust_bob` → ORD-2001 (shipped).

## Tests / quality

```bash
pytest --cov=app && ruff check . && ruff format --check . && mypy app
```

Unit/API tests use SQLite + a scripted `FakeLLM` (no network, no Postgres). pgvector retrieval and the migration need Postgres (see quickstart).

## Environment variables

See `.env.example`. `EMBED_DIM` fixes the `chunks.embedding` column size; changing embedding model/dimension requires a new migration and re-ingest. `JWT_SECRET` is mandatory unless `APP_ENV=dev`.

## API

| Method          | Path                                    | Role          |
| --------------- | --------------------------------------- | ------------- |
| POST            | `/v1/conversations`                     | customer      |
| GET             | `/v1/conversations/{id}`                | owner / staff |
| POST            | `/v1/conversations/{id}/messages` (SSE) | owner         |
| POST/GET/DELETE | `/v1/documents`                         | admin         |
| GET             | `/v1/approvals`                         | agent/admin   |
| POST            | `/v1/approvals/{id}/decision`           | agent/admin   |
| GET             | `/healthz`                              | –             |

SSE events: `guardrail`, `intent`, `tool_call`, `tool_result`, `approval_required`, `citation`, `token`, `done`, `error`. Errors are RFC 7807 `application/problem+json`.

## Design notes

- **Agent loop** (`app/agent/loop.py`): guard → classify → retrieve → (decide → tool)\* → respond/escalate, step-capped.
- **Source of truth**: ownership checks, refund/cancel rules (`app/policies/rules.py`) and approvals live in backend code; the LLM only proposes.
- **Approval**: `initiate_cancellation` only records a pending approval; execution happens in `ApprovalService.decide` after a human decision, re-checking eligibility.
- **Streaming**: answers are validated by output guardrails first, then emitted as `token` events (post-validation streaming, not raw model streaming).
- **Tracing**: set `OTEL_ENABLED=true` plus standard `OTEL_EXPORTER_OTLP_*` vars (Langfuse accepts OTLP).

## Known limitations

No frontend/compose/CI/eval suite in this folder yet; NeMo Guardrails not integrated (regex/heuristic layer only); mock commerce is in-memory; no rate limiting beyond a per-conversation token budget; LLM model names in `.env.example` must be verified against the provider; real-LLM quality is unmeasured.
