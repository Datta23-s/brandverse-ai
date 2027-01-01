# BrandVerse AI — Project Audit

> **Audit scope:** Read-only code & documentation audit performed on **2026-12-23** against `c:\Brandverse` (companion data/logs directory: `c:\BrandverseData`). No source files, database records, or files under `evaluation/` were modified; no scripts, servers, tests, or paid API calls were run; no secret values from `.env` files were read or printed.
>
> **Active branch / commit:** `phase-01a-platform-runtime` at `7e1722a` (ahead 2 of `origin/phase-01a-platform-runtime` `128b356`; 1 pre-existing dirty file: `evaluation/rating/dryrun_20261201.opens.jsonl`). Unmerged branch `claude/sweet-mendel-344760` sits 3 commits ahead at `07c1b59` (`origin/claude/sweet-mendel-344760`). `main` is at `1c5e19b` (behind 16); `claude/brandverse-project-status-b0b242` is at `50078e7` (PR #2). Tag: `phase7-freeze-20261106`. `[Verified]`
>
> **Workspace note:** The open workspace `c:\BrandverseData` is NOT a git repository; it contains evaluation snapshots (`evaluation-snapshot/`, `evaluation-snapshot-backup/`, `snapshot-trial2/3/`), runtime logs (`logs/`), evaluation run checkpoints (`evaluation-runs/`), sealed blind-check verdicts (`sealed/`), Python environments (`py312/`, `venv312/`), and GSD tooling (`.agent/`, `.agents/`, `.gsd/`, `PROJECT_RULES.md`). The BrandVerse AI repository lives at `c:\Brandverse`. There is **no** root `README.md`, **no** `HANDOFF.md`, and **no** `.planning/` directory in `c:\Brandverse` — project tracking lives in `PRD.md`, `Architecture.md`, `Memory.md`, `Rules.md`, `Design.md`, `Phases.md`, `docs/decision-log.md`, `docs/evaluation-plan.md`, and `evaluation/STATUS.md`. `[Verified]`
>
> **Evidence tags:** Every finding is marked **`Verified`** (seen directly in code/config/git/files), **`Inferred`** (logical deduction from verified evidence), or **`Unknown`** (not read or cannot be determined without running code/querying live services).

---

## 1. What the Project Does (Plain Language + Analogy)

**Plain language:** BrandVerse AI is a multi-tenant web platform and research evaluation harness that turns a product's vetted facts ("claims") and a campaign brief into marketing copy (headline, body, call to action, plus mandatory legal disclaimers), checks that copy against deterministic claim/superlative/sector rules, pauses for a human approver to approve, edit out offending phrases, request revisions, or reject, and — once approved — stores reusable market insights and competitor messages as vector-embedded memory so future campaigns for the same brand can reuse prior knowledge instead of re-researching the web from scratch. It runs entirely on free-tier infrastructure (Gemini free-tier LLMs, local CPU embeddings, local Redis + SearXNG, Supabase free-tier Postgres) and includes an evaluation harness comparing three arms (`baseline_a`, `baseline_b`, `proposed`) under replayable web snapshots. `[Verified]`

**Analogy:** Think of BrandVerse AI as a **regulated advertising agency with a strict fact-checking legal desk and a locked filing cabinet**:
- Before any writer touches a keyboard, the **intake desk** (`admission.py`) refuses briefs lacking verified product facts or asking for forbidden claims.
- A **librarian** (`memory/recall.py` + `necessity.py`) checks the filing cabinet for past market/competitor notes and tells the **researcher** (`research/driver.py`) how deeply to search the web (`D0` = 1 fresh query, `D1` = 4 queries, `D2` = 8 queries).
- A **small team of 4 or 5 specialists** (`A1`, optionally `A2`, `A3`, `A6`, `A7`) drafts positioning, market notes, personas, copy, and an advisory risk opinion — all using the same mid-tier freelancer (`gemini-3.5-flash-lite`) rather than tiered specialists in practice.
- A **rulebook clerk** (`core/gates.py`, backed by `claim_classifier.py`) checks every factual statement against the product's claim ledger, flags or blocks superlatives, and staples mandatory disclaimers verbatim onto the footer.
- **Nothing enters the filing cabinet (`memory_items`) unless the human editor-in-chief (`approver`) signs off** — and even then, only derived third-party market/competitor facts (`insight` / `competitor`) are filed, never product claims or personas. `[Verified]`

**Important distinction from marketing/PRD framing:** The code today is primarily a **thesis-grade experimental backend + minimal operator UI** (no public landing page, no 3D hero, no live ad-network execution, no image generation, no live web search wired into the worker without a recorded snapshot). `[Verified]`

---

## 2. Tech Stack and Folder Map

### Tech Stack `[Verified]`

| Layer | Technology / Pinned Version | Notes |
|---|---|---|
| **Backend runtime** | Python `>=3.12,<3.13`, `uv` (`backend/pyproject.toml`, `backend/uv.lock`) | `SelectorEventLoop` enforced on Windows (`app/core/event_loop.py`) |
| **API framework** | FastAPI `>=0.143.3`, Uvicorn `>=0.54.0`, Pydantic Settings `>=2.16.0`, PyJWT `>=2.15.1`, cryptography `>=50.0.2` | 24 routes; local ES256 JWKS verification |
| **Orchestration** | LangGraph `>=1.2,<1.3`, `langgraph-checkpoint-postgres>=3.2.0` | `LANGGRAPH_STRICT_MSGPACK=true`; checkpoint schema in private `graph_checkpoints` |
| **Queue & worker** | ARQ `>=0.28.0`, Redis `7.4-alpine` (AOF, `127.0.0.1:6379`) | Single worker enforced by TCP lease (`127.0.0.1:47631`) |
| **LLM gateway** | LiteLLM `>=1.105.1` (library mode, NOT proxy) + PyYAML `>=6.0.3` | Free-tier Gemini only (`config/models.yaml`) |
| **Embeddings (local)** | `sentence-transformers>=6.1.0` (optional `embeddings` group), `BAAI/bge-base-en-v1.5` (768-dim, SHA-256 pinned) | CPU-only; `HashingEncoder` in CI |
| **Research & extraction** | `httpx>=0.28.1`, self-hosted SearXNG `2026.10.19-81371861f` (`127.0.0.1:8888`), `trafilatura==2.3.1` (optional `extraction` group) | Snapshot replay mode for evaluation |
| **Database** | PostgreSQL `17` (`pgvector/pgvector:pg17` in CI; Supabase PG `17.11` pgvector `0.8.2` per docs), `psycopg[binary,pool]>=3.3.6` | `vector` + `pg_trgm` extensions; 50 SQL migrations (`0001`–`0050`) |
| **Frontend** | Next.js `15.5.28` (App Router), React `19.1.10`, TypeScript `5.9.3`, Tailwind CSS `4.3.3`, TanStack Query `5.104.3`, `react-hook-form` `7.90.0`, `zod` `4.6.7`, `@supabase/supabase-js` `2.118.0` | Node `>=22` (`.nvmrc`). **No Three.js / WebGL packages installed.** |
| **Testing & QA** | `pytest>=9.1.1`, `pytest-timeout>=2.4.0`, `ruff>=0.17.0`, `mypy>=2.4.0`, Vitest `5.0.5`, Playwright `1.64.1`, ESLint `9.39.5` | 4-job GitHub Actions CI (`.github/workflows/ci.yml`) |

### Folder Map (`c:\Brandverse`) `[Verified]`

```text
c:\Brandverse/
├── PRD.md, Architecture.md, Memory.md, Rules.md, Design.md, Phases.md   # Canonical spec docs (no root README/HANDOFF)
├── compose.yaml                  # Local Redis 7.4 + SearXNG 2026.10.19 (localhost only)
├── package.json, package-lock.json  # Root npm workspace -> frontend/
├── .env, .env.e2e, .env.example  # Only .env.example is git-tracked (values never read)
├── .github/workflows/ci.yml      # 4 CI jobs: backend, database, frontend, e2e
├── .claude/                      # settings.json + hooks/block_source_rewrites.py (PreToolUse guard)
├── .claude/worktrees/            # 2 extra worktrees: sweet-mendel-344760, brandverse-project-status-b0b242
├── backups/                      # Gitignored local DB tarball & checkpoint backups
├── config/
│   ├── accounts.yaml             # Allowed project identities (Rules.md P17)
│   ├── dev_budget.yaml           # Dev DB call ceiling (700) + billing_unlinked_confirmed_on
│   ├── evaluation_budget.yaml    # Eval DB call ceiling (960 = 660 + 300)
│   ├── models.yaml               # Only allowed location for model IDs & free-tier rate limits
│   ├── scoring.yaml              # M-score, writeback, retrieval, necessity, research, source params
│   ├── prompts/                  # 17 YAML prompts + versions.lock (SHA-256 locked)
│   ├── sector_constraints/       # README.md only — NO YAML rule files exist yet
│   └── superlatives/             # v1.yaml (30 block, 11 flag) + versions.lock
├── infra/searxng/settings.yml    # 17 engines kept (comment erroneously says bing disabled)
├── supabase/
│   ├── migrations/0001..0050.sql # 50 SQL migrations (17 public tables + 4 graph_checkpoints + 24 app.* fns)
│   └── dry-runs/                 # Saved dry-run outputs (0037–0048) & exercise_*.py scripts
├── docs/
│   ├── approval-rubric.md        # Human approver rubric (v1.2; A1 draft, §8 blank)
│   ├── decision-log.md           # Chronological rulings 1.x–3.x, defects 7.x, limits V1–V25 (339 KB)
│   ├── erd.md                    # Canonical ERD (stale: stops at migration 0021)
│   ├── evaluation-plan.md        # Experimental protocol & Amendments 1–7d (280 KB)
│   ├── fetcher.md, searxng.md    # Research infra docs & limitations
│   ├── phase7-first-decision.md  # Necessity engine Registration 2 & Amendment 1
│   ├── runbook.md                # Evaluation runbook (partially stale)
│   └── rating/                   # HTML rating/rubric sheets & locked rubric amendments
├── evaluation/                   # DO NOT MODIFY — frozen test set, run order, subset, logs, drafts
│   ├── STATUS.md                 # Live status log (newest entry: 2026-12-09)
│   ├── test_set.yaml             # 10 brands × 3 requests (B09/B10 excluded by Reg 2)
│   ├── run_order.yaml            # Reg 2: 8 brands × 3 = 24 requests, 72 runs
│   ├── rating_subset.yaml        # v2: 15 requests (45 campaigns), stratified 5/5/5
│   ├── tuning_brands.yaml        # 10 tuning brands (names only, unresearched)
│   ├── brief_checks.json/.lock   # Frozen brief-check records
│   ├── outage_windows.yaml       # Manual pre-0047 outage entry (O-001)
│   ├── drafts/                   # Amendment 7c & 7d drafts + guard/dev test results
│   ├── generation/               # Round 1 logs, corrections.jsonl, revision_reruns.jsonl, 0049/0050 apply logs
│   ├── rating/                   # Blind queue JSON/JSONL records (seed 20261201 superseded, 20261202 active)
│   ├── relevance/                # Relevance pool & echo files (superseded reversed-order kept)
│   ├── rater_agreement/, fetch_cost/, planner_overlap/, probes/, regression/, search_rate/, snapshot_trial/, stage2/, dry_run/
├── backend/
│   ├── app/
│   │   ├── api/                  # FastAPI app (main, deps, health, tenancy, runs, campaigns, contracts)
│   │   ├── core/                 # Config, auth, db, redis, truth, sector_registry, admission, gates, claim_classifier, budgeted_run, call_budget, etc.
│   │   ├── agents/               # 5 real agents (A1, A2, A3, A6, A7) + BASELINE_A + mock stand-ins
│   │   ├── orchestrator/         # LangGraph 15-step graph, state, nodes, runner, adapters, checkpoint, progress
│   │   ├── memory/               # Local embeddings, scoring, necessity, retrieval, recall, injection, proposer, writeback
│   │   ├── research/             # Planner, search, cache, fetch, robots, extraction, source_scoring, driver, snapshot, recorder, rate_ramp
│   │   ├── llm/                  # Gateway, registry, ledger, prompts, schema, streaming, repetition_guard (dead), dev_budget, evaluation_budget
│   │   ├── evaluation/           # Metrics, generation, runner, blind, review_packet, strong_tier, sequence, reruns, etc. (NO statistics/kappa/cost/appendix on HEAD!)
│   │   ├── models/               # Pydantic v2 contracts (base, tenancy, claims, runs, campaigns, jobs)
│   │   ├── workers/              # ARQ worker, jobs, pipeline_factory, gate, lease, recovery, supervisor, fake_run
│   │   └── errors.py             # Domain exceptions & ABORTS tuple
│   ├── scripts/                  # ~65 operational, probe, evaluation, and review CLI scripts
│   └── tests/                    # 160 test_*.py files (49 tests/db/, 111 top-level) + fixtures
└── frontend/
    ├── src/app/                  # /, /sign-in, /sign-up, /runs/[runId], layout, globals, providers
    ├── src/components/           # Workspace, ProductClaims, StartRunForm, StartFakeRunForm, RunView, CampaignReview, PipelineStepper, ui, auth/*
    ├── src/contracts/            # Zod schemas synced to api-contracts.json (+ 4 contract tests)
    ├── src/lib/                  # api, config, supabase, sse, run-stream, run-view, use-run-stream, use-session (+ 4 tests)
    ├── security/bundle.test.ts   # Build-time client bundle secret scanner
    └── e2e/                      # 4 Playwright specs + support.ts
```

Companion data directory `c:\BrandverseData` holds `evaluation-snapshot/` (R01–R25 gzipped bodies + JSONL), `evaluation-snapshot-backup/` (same NVMe disk), `snapshot-trial2/`, `snapshot-trial3/`, `evaluation-runs/` (incl. `generation-checkpoint.jsonl`), `logs/`, `sealed/`, and `py312/`/`venv312/`. `[Verified]`

---

## 3. Architecture Diagram & Agent Table

### System Architecture (`Mermaid`) `[Verified]`

```mermaid
flowchart TB
    subgraph Browser["Frontend — Next.js 15 / React 19 (localhost:3000)"]
        UI["Workspace / Claims / StartRunForm / RunView / CampaignReview"]
        SupaAuth["Supabase Auth (publishable key, ES256 JWT)"]
    end

    subgraph API["FastAPI Gateway (127.0.0.1:8000, pool max 2)"]
        JWT["Local ES256 JWKS Verifier"]
        Routes["24 Routes: tenancy, claims, runs, campaigns, SSE"]
        Admit["Step 3 Pre-Admit (admission.py)"]
    end

    subgraph Infra["Local Backing Services (compose.yaml)"]
        Redis["Redis 7.4 (AOF) — ARQ Queue, SSE Streams, Search & Page Cache"]
        SearXNG["SearXNG 2026.10.19 (:8888) — NOT wired into worker without snapshot"]
        Snap["SnapshotStore (c:/BrandverseData/evaluation-snapshot)"]
    end

    subgraph Worker["Single ARQ Worker (lease port 47631, pool max 2 + checkpointer 1)"]
        Factory["pipeline_factory.py"]
        LG["LangGraph 15-Step Graph (strict msgpack)"]
        Enc["Local BGE-base-en-v1.5 (CPU, 768-dim)"]
        GW["LLMGateway (LiteLLM library + advisory-locked CallLedger)"]
        Gates["Deterministic Gates (gates.py + superlatives v1 + sector rules)"]
    end

    subgraph Agents["Specialist Agents (built: 5 + BASELINE_A; A4/A5 absent)"]
        A1["A1 ProductBrandAnalyst (Standard)"]
        A2["A2 MarketAnalyst (Standard; skipped at D0)"]
        A3["A3 PersonaAnalyst (Standard)"]
        A6["A6 CopyWriter (Standard)"]
        A7["A7 RiskReader Advisory (Standard)"]
        BA["BASELINE_A Single-Call Writer (Standard)"]
        CC["ClaimClassifier (Standard, or Strong on regulated w/o 7b)"]
    end

    subgraph DB["PostgreSQL 17 + pgvector (Supabase live 0001-0048; bv-pgtest eval 0001-0050)"]
        Public["public (17 RLS tables: truth, memory, runs, llm_calls, campaigns, approvals, audit_log, sources)"]
        Ckpt["graph_checkpoints (4 private LangGraph tables)"]
    end

    Gemini["Gemini Free-Tier API (3.1/3.5/3.8 Flash)"]

    UI --> SupaAuth
    UI -->|"Bearer JWT + REST / fetch SSE"| Routes
    Routes --> JWT
    Routes --> Admit
    Admit --> Public
    Routes -->|"XADD run.queued / enqueue ARQ"| Redis
    Routes -->|"XREAD SSE"| Redis
    Redis --> Worker
    Factory --> LG
    LG --> Ckpt
    LG -->|"Step 4 & 8 recall"| Public
    LG --> Enc
    LG -->|"Step 6 (replay only today)"| Snap
    SearXNG -.->|"record_session.py only (not wired in open_pipeline)"| Snap
    LG -->|"Step 7 fan-out"| A1 & A2 & A3
    LG -->|"Step 10"| A6
    LG -->|"Step 10 (baseline_a)"| BA
    LG -->|"Step 11"| CC
    LG -->|"Step 11 (advisory)"| A7
    A1 & A2 & A3 & A6 & A7 & BA & CC --> GW
    GW --> Public
    GW --> Gemini
    LG --> Gates
    LG -->|"Step 12 interrupt -> approve/revise/reject/edit-out"| UI
    LG -->|"Step 15 write_memory (approved insight/competitor only)"| Public
```

### Every Agent: Input, Output, Prompt & Model `[Verified]`

> **Critical reality check:** All 5 built specialist agents (`A1`, `A2`, `A3`, `A6`, `A7`) and `BASELINE_A` run on **`Tier.STANDARD` (`gemini-3.5-flash-lite`)**. `Tier.CHEAP` (`gemini-3.1-flash-lite`) is unused by any pipeline agent. `A4` and `A5` do **not** exist in code. Only `claim_classifier` can select `Tier.STRONG` (`gemini-3.8-flash`) — and Amendment 7b forces even that to `Tier.STANDARD` during evaluation.

| Agent ID / Class | File | Active Prompt | Model Tier (Code) | Output Cap / Mode | Inputs Read | Output Schema | Notes |
|---|---|---|---|---|---|---|---|
| **`A1`** `ProductBrandAnalyst` | `backend/app/agents/product_brand.py` | `a1_positioning@v2` (`@v3` when `AMENDMENT_7D=true`) | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 1024 tok, 60s, non-streamed | `truth_context` (active verified + deduced), `category`, `sector`, `brief` | `ProductBrandOutput` (`positioning`, `differentiators[:5]`, code-set `claim_inventory`, `dropped_unattributed`, optional `channels`, `messaging_pillars`) | Drops unattributed differentiators. **No brand-voice vector built.** No call if no usable claims. |
| **`A2`** `MarketAnalyst` | `backend/app/agents/market.py` | `a2_market@v1` | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 2048 tok, 60s, non-streamed | `findings` (non-`first_party` pages read via `ctx.evidence`: 0/6/10 pages for D0/D1/D2, 2500 chars each in `<page>` tags), `category`, `sector`, `brief` | `MarketOutput` (`category_conventions`, `competitor_messages`, `whitespace`, `for_copy[:8]`, `memory_facts`, `pages_read`, `dropped_unverifiable`, `dropped_unsafe`) | Verifies exact quotes; `safe_derived()` blocks markup/URLs/5-word copied runs. **Skipped at D0.** Only `for_copy` reaches A6. |
| **`A3`** `PersonaAnalyst` | `backend/app/agents/personas.py` | `a3_personas@v1` | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 4096 tok, 150s, `reasoning_effort="low"`, **streamed** | `truth_context`, `category`, `sector`, `brief`, finding **titles only** (max 10) | `CustomerOutput` (`personas[1..3]`: `id`, `summary<=240`, `jobs_to_be_done`, `objections`, `channels`) | Under default `AMENDMENT_7D=false`, `channels` has `default_factory=list` and was omitted from provider schema's `required` list (23/23 round-1 personas empty). |
| **`A6`** `CopyWriter` | `backend/app/agents/copywriter.py` | `a6_copy@v3` | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 1024 tok, 60s, non-streamed | `truth_context`, `strategy.positioning` (**ignores 7d `channels`/`pillars`**), persona summaries, `A2.for_copy`, `memory_block(injection)`, `brief`, `problems_text(validation)` | `CreativeOutput` (`copy`: `headline`, `body`, `call_to_action`, code-appended verbatim `footer` disclaimers) | On revision, reveals offending span only for `unsourced_claim` & `citation_lacks_term` (`REVEALS_SPAN`). |
| **`A7`** `RiskReader` | `backend/app/agents/risk.py` | `a7_risk@v2` | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 1024 tok, 60s, non-streamed | Copy dict only (no product claims) | `RiskAdvisory` (`source="model_opinion"`, `advisory_only=True`, quote-verified `flags`, `dropped_unverifiable`) | **Advisory only — never blocks and API omits it from approver view** (`models/campaigns.py:3-7`). |
| **`ADMISSION`** (brief check) | `backend/app/orchestrator/adapters.py:126` | `claim_extract@v3` (docstring says `v2`) | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 2048 tok, 60s, non-streamed | Request `brief` text | `list[Statement]` -> `brief_check` dict (`status`, `unbacked`, `backed`) | Flag & record only, never blocks. In eval mode, uses frozen `evaluation/brief_checks.json`. |
| **`A7`** (step-11 claim extractor) | `backend/app/core/claim_classifier.py` | `claim_extract@v3` (docstrings say `v1`/`v2`) | **`Tier.STRONG`** (`gemini-3.8-flash`) if `sector.regulated` & `claim_extraction_tier="by_rule"`; else **`Tier.STANDARD`** | Strong: 4096 tok, 150s, `reasoning_effort="low"`, **streamed**. Standard: 2048 tok, 60s, non-streamed. | Draft copy parts | `list[Statement]` (`text`, `claim_id`, `labelled_deduction`) | Logged as agent `"A7"`. Under Amendment 7b (`evaluation_generate.py`), forced to `Tier.STANDARD` for all arms. |
| **`BASELINE_A`** `BaselineWriter` | `backend/app/agents/baseline.py` | `baseline_a_copy@v1` | `Tier.STANDARD` (`gemini-3.5-flash-lite`) | 1024 tok, 60s, non-streamed | `truth_context`, `audience`, **`product.voice`** (`brands.voice_guidelines`), `brief`, `problems_text` | `CreativeOutput` via shared `creative_from_draft()` | **Only agent that reads `brands.voice_guidelines`!** No research, no memory, no A1/A2/A3/A7. |
| **`A4`**, **`A5`** | *Not present* | — | — | — | — | — | Deferred to Phase 9 (`Phases.md` §6.1, §9). |
| **Mocks** (`MockA1..7`, `MockBaselineWriter`, `lexical_extractor`) | `backend/app/agents/mock.py` | None | None (deterministic) | — | Same `state`/`ctx` | Same schemas | Used when `PIPELINE_AGENTS=mock` (CI E2E). |

---

## 4. One Campaign Request Traced End-to-End (UI → Final Output, File by File) `[Verified]`

Trace of a real **`POST /api/v1/runs`** campaign request through approval and memory write-back:

1. **Auth & Workspace** — `frontend/src/app/page.tsx` → `components/auth/AuthGate.tsx` → `lib/use-session.ts` + `lib/supabase.ts` (Supabase Auth session, ES256 JWT) → `components/workspace/Workspace.tsx` loads orgs/brands/products (`lib/api.ts`).
2. **Submit Run Form** — `frontend/src/components/StartRunForm.tsx` validates input against `frontend/src/contracts/runs.ts` (`runRequestSchema`; note UI only offers `depth: D0 | D1 | D2` and defaults `depth_policy: "requested"` — it has **no UI toggle** for `"necessity"`!) and calls `api.startRun()` (`POST /api/v1/runs` with `Authorization: Bearer <jwt>`).
3. **API Gateway Admission & Enqueue** — `backend/app/api/runs.py:163` (`start_run`):
   - `api/deps.py:40` + `core/auth.py:122` verify ES256 JWT locally via cached JWKS.
   - `_admit()` (`api/runs.py:67`) opens `as_user()` (`core/db.py:51`), checks `owner|editor` role, loads `core/truth.py:load_product_truth()`, and calls `core/admission.py:decide_admission()`. On refusal: audits `run.blocked` via backend pool and returns `409 RunBlocked` (**no `runs` row inserted**).
   - Inserts `runs` row (`status` forced to `'queued'` by DB trigger `0016`) as caller (`as_user`), links supersession (`link_supersession`), appends `RunQueued` to Redis stream (`core/run_events.py`), and enqueues `run_pipeline` ARQ job (`workers/jobs.py:pipeline_run_job_id`). Returns `202 {run_id, stream_url}`. *(Bug: `RunQueued` append is outside `try/except`, so Redis failure leaves an orphaned `'queued'` row.)*
4. **Live Stream Connection** — Browser redirects to `/runs/[runId]` (`frontend/src/app/runs/[runId]/page.tsx`) → `components/RunView.tsx` → `lib/use-run-stream.ts` → `lib/run-stream.ts` (fetch-based SSE with `Authorization` & `Last-Event-ID`) → `api/runs.py:263` checks `is_member(first.event.org_id)` and streams Redis entries via `EventSourceResponse` → folded by `lib/run-view.ts` into `components/PipelineStepper.tsx`.
5. **Worker Pickup** — `backend/app/workers/main.py` (single worker lease on port `47631`; `pipeline_factory.py` built `Pipeline` at startup) runs `workers/jobs.py:run_pipeline` inside `ExecutionGate.shared()` (`workers/gate.py`) and an `asyncio.timeout` deadline (`worker_job_timeout_s - margin`). Calls `orchestrator/runner.py:Pipeline.start()` → `graph.ainvoke()` (`orchestrator/graph.py`), emitting `StepEvent`s to Redis and checkpointing state after every node into `graph_checkpoints.*` (`orchestrator/checkpoint.py`).
6. **Steps 1–3 (Normalise, Load Context, Validate Truth)** — `orchestrator/nodes.py`:
   - Step 1 `normalise_request`: trims brief, sets `revision_round=0`.
   - Step 2 `load_product_context`: `orchestrator/adapters.py:pool_context_loader` loads product, `brands.voice_guidelines`, sector, claim counts, `brand_domains`.
   - Step 3 `validate_product_truth`: re-runs `decide_admission()` against live truth (ends `blocked` if restricted/missing), then runs `brief_check` (frozen record in eval mode, or `claim_extract@v3` on Standard tier via `adapters.py:brief_checker`; flag-and-record only).
7. **Steps 4–5 (Memory Recall & Research Necessity)** — `orchestrator/nodes.py`:
   - Step 4 `retrieve_memory`: For `proposed` only (baselines return empty), calls `adapters.py:memory_recaller` → `memory/recall.py:recall()` with `personas=None` (`C` omitted) → local `BAAI/bge-base-en-v1.5` query embedding (`memory/embeddings.py`) → `memory/retrieval.py` sets `hnsw.ef_search=100` and calls SQL RPC `app.match_memory` (RRF `k=60`, top-60 vec + top-60 FTS) → `memory/scoring.py` computes `M` and `memory_slots`.
   - Step 5 `assess_research_necessity`: `baseline_b` forced `D2`; `baseline_a` forced `D0` (`route_depth` → `"NONE"`); `proposed` calls `adapters.py:request_novelty` (`N` vs prior approved runs' `runs.request`) and `memory/necessity.py:decide()` (`R = (0.30 N + 0.25 U + 0.15 S) / 0.70`, `u_source="count"`, `D0 < 0.20 <= D1 < 0.32 <= D2`).
8. **Step 6 (Research)** — `orchestrator/nodes.py:research_node`:
   - `baseline_a` skips to `select_agents`.
   - `D0`→`fresh_research` (1 query), `D1`→`focused_research` (4 queries), `D2`→`deep_research` (8 queries).
   - **Critical caveat:** In `workers/pipeline_factory.py:158-176`, if `RESEARCH_SNAPSHOT_DIR` is **not** set, `_refuse_live_research` raises `LiveResearchNotEnabled` at **all** depths (`D0`, `D1`, `D2`). Only replay via `SnapshotStore` (`research/snapshot.py`) + `adapters.py:driver_research` → `research/planner.py` → `research/driver.py` → `research/extraction.py` (`trafilatura`) → `research/source_scoring.py` is wired. Findings store metadata/score only (no raw HTML/text in Postgres).
9. **Step 7 (Adaptive Agent Selection & Parallel Fan-out)** — `orchestrator/nodes.py:select_agents` & `fan_out`:
   - `baseline_a` emits step 6 `SKIPPED`, sets `selected_agents=["BASELINE_A"]`, jumps to `agents_join`.
   - Otherwise `A1` & `A3` always fan out via LangGraph `Send("run_agent", ...)`; `A2` runs iff `depth != "D0"`. Each agent calls `llm/gateway.py:LLMGateway.structured()` → `llm/ledger.py:admit()` (3 advisory locks, scope/run/org/RPD/RPM checks, writes `'pending'`) → LiteLLM `acompletion` → `llm/schema.py` validation (max 1 `structured_repair@v2`) → finishes `llm_calls` row. `A2` reads page bodies on demand via `adapters.py:PageEvidence` (in memory only). Any agent failure of an invalidating infrastructure kind routes `agents_join` → `invalidate_infrastructure` → `END` (`failed`, `invalidated=true`).
10. **Steps 8–9 (Personalise & Build Strategy)** — `orchestrator/nodes.py`:
    - Step 8 `personalise`: Extracts `A3.personas`; if `proposed` and personas present, **re-calls `memory/recall.py`** with persona summaries so `C` is included in `M` (`memory_persona_scored=True`).
    - Step 9 `build_strategy`: Calls `memory/injection.py:select_injection()` (`insight`/`competitor`, `M >= 0.65`, cap 12, sanitised) for `proposed` only; builds `strategy` dict (`positioning`, `claims`, `personas`, `market`, `gaps`, `injection`, `necessity`; plus `channels`/`messaging_pillars` only if `AMENDMENT_7D=true`).
11. **Steps 10–11 (Creative & Validation)** — `orchestrator/nodes.py`:
    - Step 10 `generate_creative`: Calls `A6` (`a6_copy@v3`) or `BASELINE_A` (`baseline_a_copy@v1`) → `creative_from_draft()` appends required sector disclaimers verbatim as `footer`.
    - Step 11 `validate_evidence`: Calls `core/claim_classifier.py:extract_statements()` (`claim_extract@v3`; `Tier.STRONG` on regulated unless Amendment 7b) → `core/gates.py:evaluate()` (claim, brand_voice/disclaimer, risk/restricted/prohibited/superlative gates). On `block`, audits via `adapters.py:gate_block_recorder`. Non-`baseline_a` arms also call `A7` `RiskReader` (`a7_risk@v2`), stored separately in `validation["advisory"]`.
    - `route_after_validation`: invalidating infra gap → `invalidate_infrastructure`; `block` with `revision_round < max_revisions` (2) → loops back to `generate_creative`; else → `await_human_approval`.
12. **Step 12 (Human Approval Interrupt)** — `graph.py` has `interrupt_before=["await_human_approval"]`. `runner.py:_park()` writes/updates `campaigns` (`PoolCampaignStore.park`), emits step 12 `started` (`awaiting_approval`), calls `budgeted_run.suspend_run()` (opens `run_waits` row, saves `runs` facts).
    - **UI Review:** `frontend/src/components/CampaignReview.tsx` fetches `GET /api/v1/runs/{runId}/campaign` (`api/campaigns.py:97` — **omits `advisory`**).
    - **Optional Edit-Out:** `POST /api/v1/runs/{runId}/edit-out` → `workers/jobs.py:edit_out_pipeline` → `runner.py:edit_out()` removes exact wording, drops removed statements, re-runs deterministic gates with no LLM call, audits `campaign.edited_out`.
    - **Decision:** `POST /api/v1/runs/{runId}/{approve|revise|reject}` (`api/campaigns.py:206-226`) checks `approver` role, writes `approvals` row (hash-chained, 1 decision per round), updates `campaigns.status` on approve/reject, enqueues `resume_pipeline` → `runner.py:resume()` closes `run_waits`, updates LangGraph state, resumes graph.
    - If `revise` → loops back to Step 10 (`generate_creative`) and parks again.
13. **Steps 13–15 (Assemble, Feedback, Memory Write-back)** — `orchestrator/nodes.py`:
    - Step 13 `assemble_campaign`: Sets `campaign` dict (`approved` or `rejected`).
    - Step 14 `record_feedback`: Stores `{decision, by, reason, revision_round, findings count}` (no live ad metrics).
    - Step 15 `write_memory`: Baselines skip. `proposed` re-runs deterministic gates against current live truth (`_gate`), then calls `adapters.py:writeback_step()` → `memory/proposer.py:propose()` (only approved `A2.memory_facts` `insight`/`competitor`, **`reused=[]`**) → `memory/writeback.py:write_memory()` screens candidates (blocks deduced, prices/dates/PII, >400 tok, score <0.40) and stages into `MemoryStage`.
    - `runner.py:_drive()` calls `core/budgeted_run.py:end_run()` which aggregates `llm_calls` totals & active latency, commits staged memory in the same transaction under org advisory lock (`memory_items` + `memory_item_sources` + `memory_item_personas`), updates `runs.status='completed'`, and emits `RunCompleted` to Redis SSE. `[Verified]`

---

## 5. Database, API Endpoints & Environment Variable Names

### Database Schema Summary (`supabase/migrations/0001`–`0050`) `[Verified]`

- **Extensions:** `vector`, `pg_trgm`. **Total tables:** **21** (`17` in `public`, all RLS-enabled; `4` private in `graph_checkpoints`, RLS-enabled with no policies). **Functions:** `24` in `app.*` (all pin `search_path = ''`). **Custom roles:** `app_org_creator` (`0012`), `app_audit_writer` (`0019`).
- **Live vs Eval DB status:** `Architecture.md` §9 records `0001`–`0048` applied to live Supabase; **`0049` and `0050` are applied to local `brandverse_evaluation` (`bv-pgtest`) only, NOT live Supabase**.

| Table (`schema.name`) | Key Purpose / Columns | Notable Constraints, Indexes & Triggers | Delete / Truncate (API roles) |
|---|---|---|---|
| `public.sectors` | 9 seeded sectors (`health-supplements` only regulated) | `rules_provenance` (`illustrative\|authoritative`); read-only auth | No / No |
| `public.sector_constraints` | Versioned `required_disclaimer` / `prohibited_phrase` rules | 4 synthetic `health-supplements` rules (`0021`); immutable trigger except `retired_at` | No / No |
| `public.organisations` | Tenants, budget caps (`$50`/mo), rate limits, `is_practice`, `is_test` | `create_organisation` RPC via `app_org_creator`; auth UPDATE limited to 4 cols | No / No |
| `public.org_members` | Multi-role RBAC (`owner, editor, approver, viewer`), soft revoke | PK `(org_id, user_id, role)`; no trigger prevents last-owner revoke | No / No |
| `public.brands` | Brands, `sector`, `voice_embedding vector(768)`, `domains text[]` | Audits sector (`0019`) & domains (`0039`); `domains` not exposed in API | Owner / No |
| `public.products` | Products (`brand_id, name, category, attributes jsonb`) | Composite FK `(brand_id, org_id)` | Owner / No |
| `public.product_claims` | `verified\|deduced\|restricted` claims + provenance + retirement | Trigger `0017` derives `created_by='human'`, `entered_by=uid`; one-time retire; no edits | No / No |
| `public.runs` | Run ledger, `arm`, `status` (6 states), `timings`, `failure`, `facts`, `supersedes_run_id` | Trigger `0016` resets 20 server cols on API INSERT; `brief_check` (`0038`) | No / No |
| `public.llm_calls` | 24-col append-only LLM call & cost ledger (`outcome`: 9 states, `partial` jsonb) | All I/U/D/T revoked from ALL API roles incl. `service_role`; idx `(org_id, created_at)` | No / No |
| `public.memory_items` | 768-dim embedded facts, `confidence`, `source_score`, `evidence_first_party_only`, revocation | **HNSW** (`m=16, ef_c=64`) + **GIN** FTS; `confidence >= 0.30` while live; derived triggers (`0028`/`0040`) | No / No |
| `public.campaigns` | Strategy, creative, validation, `status`, `revision_round`, `approved_by` | Generated `approver_role='approver'` FK + active-approver trigger; API I/U revoked (`0043`) | No / No |
| `public.approvals` | Per-round decisions (`approve\|revise\|reject\|undecided`), `kind`, hash chain | Partial UQ 1 eval decision/round (`0041`); hash chain (`0042`); **no append-only trigger** | No / No |
| `public.audit_log` | Immutable audit events, hash chain (`chain_seq, prev_hash, row_hash`) | Append-only + no-truncate triggers + `z_chain_stamp` (`0042`); owner SELECT only | No / No |
| `public.sources` | Org-scoped web URL registry (`url, host, published_on`) | Append-only + no-truncate triggers; `service_role` INSERT only | No / No |
| `public.memory_item_sources` | Link table `(memory_item_id, source_id)` with `score, components, first_party` | Triggers derive `memory_items.source_score` (max) & `evidence_first_party_only` | No / No |
| `public.run_waits` | Tracks human-approval park/resume wait intervals (`0036`) | Partial UQ 1 open wait/run; all privileges + seq revoked from API roles | No / No |
| `public.memory_item_personas` | Persona summaries + 768-dim embeddings per touched memory item (`0037`) | Append-only + no-truncate triggers; `service_role` INSERT only | No / No |
| `graph_checkpoints.*` (4) | `checkpoint_migrations` (v0–9), `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` | Private schema (`0034`); **not in `test_table_posture.py`; `service_role` not revoked** | Unknown / No |

**Key RPCs (`app.*`):** `member_org_ids()`, `has_role()`, `create_organisation()` (`SECURITY DEFINER`, owner `app_org_creator`), `match_memory()` (`SECURITY INVOKER`, RRF `k=60`, top-60 vec + top-60 FTS, `p_include_seed` default false), `chain_stamp()`, `chain_verify()` (`service_role` only). `[Verified]`

### API Endpoints (24 routes) `[Verified]`

| Method | Path | Auth / Role | Org / DB Scope | Status Codes | File:Line |
|---|---|---|---|---|---|
| `GET` | `/health` | None | None | 200 | `api/health.py:41` |
| `GET` | `/health/ready` | None | Redis ping + DB `select 1` *(ignores `verifier=None`)* | 200 / 503 | `api/health.py:46` |
| `GET` | `/api/v1/me` | JWT | `as_user`, member orgs | 200 | `api/tenancy.py:57` |
| `POST` | `/api/v1/organisations` | JWT | `as_user`, `app.create_organisation` | 201 / 422 / 500 | `api/tenancy.py:77` |
| `GET` | `/api/v1/sectors` | JWT | `as_user`, platform table | 200 | `api/tenancy.py:98` |
| `GET` | `/api/v1/brands?org_id=` | JWT + member | `as_user`, explicit `org_id` | 200 / 404 | `api/tenancy.py:111` |
| `POST` | `/api/v1/brands` | JWT + `owner\|editor` | `as_user`, role check | 201 / 403 / 404 / 422 | `api/tenancy.py:126` |
| `PATCH` | `/api/v1/brands/{brand_id}/sector` | JWT + `owner\|editor` | `as_user` **(blocked cross-origin: `PATCH` missing from CORS!)** | 200 / 403 / 404 / 422 | `api/tenancy.py:142` |
| `DELETE` | `/api/v1/brands/{brand_id}?org_id=` | JWT + `owner` | `as_user`, role check | 204 / 403 / 404 / 409 | `api/tenancy.py:163` |
| `GET` | `/api/v1/products?org_id=&brand_id=` | JWT + member | `as_user`, explicit `org_id` | 200 / 404 | `api/tenancy.py:188` |
| `POST` | `/api/v1/products` | JWT + `owner\|editor` | `as_user`, composite FK | 201 / 403 / 404 | `api/tenancy.py:206` |
| `DELETE` | `/api/v1/products/{product_id}?org_id=` | JWT + `owner` | `as_user`, role check | 204 / 403 / 404 / 409 | `api/tenancy.py:225` |
| `GET` | `/api/v1/products/{product_id}/claims?org_id=` | JWT + member | `as_user`, explicit `org_id` | 200 / 404 | `api/tenancy.py:259` |
| `POST` | `/api/v1/products/{product_id}/claims` | JWT + `owner\|editor` | `as_user`, trigger `0017` | 201 / 403 / 404 / 422 | `api/tenancy.py:281` |
| `POST` | `/api/v1/products/{product_id}/claims/{claim_id}/retire` | JWT + `owner\|editor` | `as_user`, one-time retire | 200 / 403 / 404 / 409 | `api/tenancy.py:316` |
| `POST` | `/api/v1/runs/fake` | JWT + `owner\|editor` | Mounted iff `FAKE_RUNS_ENABLED`; no `runs` row | 202 / 403 / 404 / 409 / 503 | `api/runs.py:119` |
| `POST` | `/api/v1/runs` | JWT + `owner\|editor` | `_admit` before INSERT; caller picks `arm` & `depth_policy` | 202 / 403 / 404 / 409 / 503 | `api/runs.py:163` |
| `GET` | `/api/v1/runs/{run_id}/stream` | JWT + member | Auth checked at open only; `Last-Event-ID` resume | 200 SSE / 204 / 401 / 404 | `api/runs.py:263` |
| `GET` | `/api/v1/runs/{run_id}/campaign` | JWT + member (RLS) | `as_user` (relies on RLS; omits `advisory`) | 200 / 404 | `api/campaigns.py:97` |
| `GET` | `/api/v1/campaigns/{campaign_id}` | JWT + member (RLS) | `as_user` (relies on RLS; omits `advisory`) | 200 / 404 | `api/campaigns.py:104` |
| `POST` | `/api/v1/runs/{run_id}/approve` | JWT + `approver` | `_approver_org`, backend records approval & enqueues resume | 202 / 403 / 404 / 409 / 422 / 503 | `api/campaigns.py:206` |
| `POST` | `/api/v1/runs/{run_id}/revise` | JWT + `approver` | Same; requires non-blank `reason` | 202 / 403 / 404 / 409 / 422 / 503 | `api/campaigns.py:213` |
| `POST` | `/api/v1/runs/{run_id}/reject` | JWT + `approver` | Same; requires non-blank `reason` | 202 / 403 / 404 / 409 / 422 / 503 | `api/campaigns.py:220` |
| `POST` | `/api/v1/runs/{run_id}/edit-out` | JWT + `approver` | `_approver_org`; no status pre-check; random nonce | 202 / 403 / 404 / 503 | `api/campaigns.py:227` |

*(Note: No API endpoints exist for `brands.domains`, `memory_items` read/revoke, `runs` list/history, `llm_calls`/cost dashboards, `audit_log` reading, or DPDP export/deletion.)* `[Verified]`

### Environment Variable Names (Values Never Read/Printed) `[Verified]`

**Backend `Settings` (55 fields in `backend/app/core/config.py:31-304`):**
- *Runtime / API / Logging:* `ENVIRONMENT`, `LOG_LEVEL`, `API_HOST`, `API_PORT`, `CORS_ORIGINS`
- *Redis / Events:* `REDIS_URL`, `REDIS_MAX_CONNECTIONS`, `RUN_EVENTS_TTL_S`, `RUN_EVENTS_MAXLEN`, `RUN_EVENTS_BLOCK_MS`
- *Postgres:* `DATABASE_URL` (rejects port `6543`), `DB_CONNECTION_BUDGET`, `DB_POOL_API_MAX_SIZE`, `DB_POOL_WORKER_MAX_SIZE`, `DB_POOL_CHECKPOINTER_RESERVED`, `DB_POOL_TIMEOUT_S`
- *Worker / Pipeline:* `WORKER_MAX_JOBS`, `WORKER_LEASE_PORT`, `WORKER_JOB_TIMEOUT_S`, `WORKER_TORCH_THREADS`, `FAKE_RUNS_ENABLED`, `PIPELINE_AGENTS`, `MAX_REVISION_ROUNDS`, `RESEARCH_STEP_TIMEOUT_S`, `RESEARCH_SNAPSHOT_DIR`, `AMENDMENT_7D`, `EVALUATION_RUN`, `CLAIM_EXTRACTION_TIER`, `TUNING_ORG_ID`
- *Auth / Supabase:* `SUPABASE_URL`, `JWT_AUDIENCE`, `JWKS_TTL_S`, `JWKS_MIN_REFETCH_INTERVAL_S`, `JWT_LEEWAY_S`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`
- *LLM / Budgets / Retries:* `MODELS_CONFIG_PATH`, `PROMPTS_DIR`, `GOOGLE_API_KEY`, `EVALUATION_BUDGET_PATH`, `MAX_LLM_CALLS_PER_RUN`, `MAX_COST_PER_RUN_USD`, `LLM_CALL_TIMEOUT_S`, `LLM_MAX_RATE_LIMIT_WAITS`, `LLM_MAX_RATE_LIMIT_WAIT_S`, `LLM_UNAVAILABLE_RETRIES`, `LLM_UNAVAILABLE_BACKOFF_S`, `LLM_CIRCUIT_BREAKER_STREAK`, `LLM_UNAVAILABLE_TOTAL_CAP`, `LLM_PENDING_EXPIRY_S`, `LLM_ALLOW_STRONG_TIER`, `LLM_STRONG_TIER_ORG_ID`, `LLM_STRONG_TIER_MAX_CALLS`
- *Research:* `SEARXNG_URL`, `SEARCH_TIMEOUT_S`

**Additional env vars in `.env.example` / `.env` / `.env.e2e` / `frontend/.env.example` / `compose.yaml`:**
- `.env` (actual keys present): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `DATABASE_URL`, `GOOGLE_API_KEY`.
- `.env.example` (adds unused/legacy keys): `LITELLM_MASTER_KEY` (**unused** — LiteLLM runs as a library!), `LANGGRAPH_STRICT_MSGPACK` (also `setdefault` in `orchestrator/__init__.py`).
- `.env.e2e`: `E2E_A_EMAIL`, `E2E_A_ORG_ID`, `E2E_A_PASSWORD`, `E2E_B_EMAIL`, `E2E_B_ORG_ID`, `E2E_B_PASSWORD`.
- `frontend/.env.example` & `frontend/.env.local`: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.
- `compose.yaml`: `SEARXNG_SECRET`.
- Hardcoded `os.environ.setdefault` in `app/`: `LITELLM_LOCAL_MODEL_COST_MAP`, `LITELLM_MODE`, `LANGGRAPH_STRICT_MSGPACK`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_TRACING`.
- Comment-referenced (read by torch): `OMP_NUM_THREADS`, `MKL_NUM_THREADS`.

---

## 6. Feature Table

| Feature | Status | File Path(s) & Reality |
|---|---|---|
| Multi-tenant org/brand/product CRUD + RLS | **done** (with CORS bug) | `api/tenancy.py`, `migrations/0003–0004`, `0012`, `0019`, `0039`. Cross-origin `PATCH /brands/{id}/sector` blocked by missing `PATCH` in `api/main.py:91`. |
| Product Truth Registry (`verified`/`deduced`/`restricted`) | **done** | `models/claims.py`, `core/truth.py`, `migrations/0004`, `0017`, `ProductClaims.tsx`. **No `unverified`/`prohibited` types.** |
| Sector constraints registry | **partial** | Engine fail-closed (`core/sector_registry.py`, `migrations/0002`, `0021`), but **all 9 sectors are `illustrative`**, only 4 synthetic rules seeded (`health-supplements`); `config/sector_constraints/` has no YAML rules. |
| Brand first-party domains (`brands.domains`) | **partial** | DB trigger & `core/first_party.py` exist, but **no API endpoint or UI** to read/set `brands.domains`; `_first_party_sole` never triggers for API-created brands. |
| Hybrid memory retrieval (vector + FTS + RRF) | **done** | `memory/embeddings.py`, `memory/retrieval.py`, `memory/recall.py`, `migrations/0022`, `0031`, `0040`. Local BGE 768-dim. Precision@10 **not met**. |
| M-score & reuse bands | **partial** | `memory/scoring.py`, `config/scoring.yaml`. Weights untuned; `adjacent_sectors: []` (0.6 unreachable); `reuse`/`adapt` bands never observed on real data (only `support`). |
| Memory injection into generation | **partial** | `memory/injection.py` injects `insight`/`competitor` (`M >= 0.65`, cap 12) into **`A6` only** (not A1/A3/A7). |
| Memory write-back & proposer | **partial** | `memory/proposer.py`, `memory/writeback.py`, `orchestrator/adapters.py:388`. Proposes `insight`/`competitor` only (no claim/persona/creative/sector items). **`reused=[]` hardcoded — reuse bumps dead.** Correction staging unbuilt. |
| Research Necessity Engine (`R` → D0/D1/D2) | **partial** | `memory/necessity.py`, `config/scoring.yaml`. `F` & `E` dropped; switched `floor -> count` (ignores `0.55` floor). UI `StartRunForm.tsx` cannot select `depth_policy="necessity"`. |
| Missing-knowledge research (SearXNG + fetch + extraction) | **partial** | `research/*.py` built & tested; **live research NOT wired in `workers/pipeline_factory.py:158-176`** (replay snapshot only!). PDFs & SPAs unsupported; N2 `<5 min` unachievable live (~16 min for 8 searches). |
| Adaptive agent selection (claimed: 3–7 of 7) | **partial / narrowed** | `orchestrator/nodes.py:338-375`. Only 5 agents exist (`A4`/`A5` absent); only `A2` toggles off at `D0` → **4 or 5 agents**, never 3–7. |
| Model routing across 3 tiers | **stub / partial** | `config/models.yaml` defines 3 tiers, but **all agents & `BASELINE_A` run on `Tier.STANDARD`**. `Tier.CHEAP` unused. `Tier.STRONG` used only by `claim_classifier` on regulated sectors — overridden to `STANDARD` by Amendment 7b in eval. |
| Pre-flight cost & call governance | **partial** | `llm/ledger.py`, `llm/dev_budget.py`, `llm/evaluation_budget.py`, `core/call_budget.py`. **TPM unenforced**, **global scope lock race across orgs**, **quota exhaustion fails run instead of downgrade/defer** (diverges from Rules C4/C9), non-`ABORTS` budget refusals misclassified as `gate_error` blocks. |
| Deterministic claim / disclaimer / superlative gates | **partial** | `core/gates.py`, `config/superlatives/v1.yaml`. **Superlative bypass bug** (`gates.py:419-425`). Brand-voice similarity half **missing**. |
| 8 predatory anti-pattern blocking (Rules T5) | **missing** | `core/gates.py:13-16`, `agents/risk.py:4-14`. Explicitly unimplemented; `A7` is advisory model opinion only and hidden from approver. |
| Campaign strategy (`positioning`, `channels`, `pillars`) | **partial** | `agents/product_brand.py`, `nodes.py`. Round 1 stored 0 channels / 0 pillars & 0/23 persona channels. Fix (`Amendment 7d`) sits behind `AMENDMENT_7D=false`; `A6` still ignores `channels`/`pillars`. |
| Human approval gate + revision loop + edit-out | **done** | `orchestrator/graph.py`, `runner.py`, `api/campaigns.py`, `CampaignReview.tsx`, `migrations/0009`, `0032`, `0041`, `0043`. `edit-out` lacks status pre-check & idempotent nonce. |
| Performance feedback (step 14) | **stub** | `orchestrator/nodes.py:725-734`. Stores approval metadata only — no real channel/ad outcome metrics. |
| Live SSE pipeline progress view | **done** | `api/runs.py:263`, `lib/run-stream.ts`, `lib/run-view.ts`, `PipelineStepper.tsx`. Missing `MemoryCard`, `DepthBadge`, `ClaimChip`, `CostMeter`, `AgentGrid`, `EvidencePanel`, print `CampaignReport`. |
| Public marketing site + 3D hero (M11, N4–N6) | **missing** | `frontend/src/app/page.tsx` goes straight to `<AuthGate><Workspace /></AuthGate>`. No Three.js / WebGL packages in `frontend/package.json`. |
| Image / poster generation (C2 / P8) | **missing** | `config/models.yaml` (`media: null`); no free-tier model. |
| Admin usage/routing/cost dashboard (M1, §12) | **missing** | No API endpoint or UI page. |
| Evaluation harness & statistical reporting (M12) | **partial** | Generation + blind review + §4 metrics on `phase-01a-platform-runtime`. **§5 stats, §6 κ, §7.1 cost, appendix exist only unmerged on `claude/sweet-mendel-344760`.** LLM-judge **missing**. Round 1 approvals incomplete (14/24); Rounds 2–3 not started. |
| Production deployment (P11) | **missing** (scaffolding on branch) | `frontend/vercel.json` + `docs/deploy-phase11.md` exist only on `claude/sweet-mendel-344760`. |
| DPDP export / deletion endpoints | **missing** (out of scope) | Declared out of scope in `PRD.md` §4.3. |
| Memory revocation & browsing API/UI | **missing** | DB policy `memory_revoke` exists (`0006`), no API route or UI screen. |
| `app/llm/repetition_guard.py` | **dead code** | Dropped after Amendment 7c tests failed; never imported by `gateway.py`. |

---

## 7. Status of Each Core Objective (with Evidence)

| # | Core Objective | Status | Evidence (`Verified`) |
|---|---|---|---|
| **1** | **Product Truth Registry (`verified` / `restricted` / `unverified` / `prohibited`)** | **PARTIAL (taxonomy differs + bugs)** | Built claim types are **`verified`, `deduced`, `restricted`** (`models/claims.py:16`, `migrations/0004:36`) — **there are NO `unverified` or `prohibited` claim types** (prohibited wording lives separately in `sector_constraints.kind = 'prohibited_phrase'`, seeded with 4 synthetic rules only). Provenance & immutability triggers (`0017`) and restricted-claim filtering from model prompts (`claim_classifier.py:83`) are solid. Gaps: no `brands.domains` API/UI (so `first_party_sole` never fires via API), superlative bypass bug (`gates.py:419-425`), and **no deterministic anti-pattern blocking (T5)**. |
| **2** | **Memory retrieval scoring past knowledge for reuse vs. re-research** | **PARTIAL (built, uncalibrated, weak reuse loop)** | Hybrid RRF (`app.match_memory`, `0022`/`0031`/`0040`) + local `BAAI/bge-base-en-v1.5` + M-score (`memory/scoring.py`) + two-stage recall (step 4 without `C`, step 8 with `C`) + injection (`memory/injection.py`, `A6` only) all exist. Gaps: **Precision@10 NOT MET** (2026-10-25 labels discarded); weights untuned (`defaults-2026-10-18`); `reuse` (`>=0.90`) and `adapt` (`0.80–0.89`) bands never triggered on real confirmation runs (only `support` 0.660–0.743); proposer writes only `insight`/`competitor`; **`reused=[]` hardcoded in `adapters.py:388`** so reuse confidence bumps never fire; correction staging unbuilt; **0 memory items written in Round 1 so far** (only 2/14 final approvals done, 12 rejected). |
| **3** | **Research-necessity score (`none` / `focused` / `deep`)** | **PARTIAL (amended mid-project, UI unwired)** | Implemented as **`D0` / `D1` / `D2`** (`memory/necessity.py`, `config/scoring.yaml`): `R = (0.30 N + 0.25 U + 0.15 S) / 0.70` (`F` & `E` dropped). Two key realities: (a) **`D0` is NOT `none`** — `graph.py:46-47` routes `D0` to `fresh_research` (1 query), while `pipeline.py:7` and `StartRunForm.tsx:96` still wrongly claim "no search"; (b) original `FLOOR` mode (`S >= 0.55`) was inert (always `D2` in stage-2 interim) and switched to **`u_source: count`** on 2026-11-06 (`decision-log.md` 2.43), counting **every** recalled item regardless of similarity — risking irrelevant memory artificially lowering depth! Also `StartRunForm.tsx` doesn't expose `depth_policy="necessity"`. |
| **4** | **Adaptive agent selection and model routing** | **STUB / MINIMAL** | **Agent selection:** `nodes.py:338-375` has only 5 built agents (not 7; `A4`/`A5` absent). `A1`, `A3`, `A6`, `A7` always run; only `A2` skips at `D0` → **4 or 5 agents** (never 3–7). **Model routing:** `models.yaml` declares 3 tiers (`cheap`, `standard`, `strong`), but **every agent (`A1`, `A2`, `A3`, `A6`, `A7`, `BASELINE_A`, `ADMISSION`) is hardcoded to `Tier.STANDARD`**. `Tier.CHEAP` is completely unused. `Tier.STRONG` (`gemini-3.8-flash`, Flash not Pro, 20 RPD) is only reachable in `claim_classifier.py:91` for regulated sectors — and **Amendment 7b disables even that during evaluation** (forced to `Tier.STANDARD`). Daily-quota downgrade/deferral (C4/C9) is unbuilt. |
| **5** | **Evaluation against single-LLM and fixed multi-agent baselines (cost, latency, quality)** | **IN PROGRESS (no final results)** | Arms implemented in code: `baseline_a` (1-call writer, no research/memory), `baseline_b` (5 agents, always `D2`, no memory), `proposed` (4–5 agents, `D0/D1/D2` necessity, memory). Test set cut from 30→**24 requests / 72 runs** (Reg 2, `B09`/`B10` dropped). **Round 1:** 24/24 generated (`245` non-refused eval calls, `11` strong in DB; `14/54` envelope incl. 3 failed smoke calls), **15 invalidated/failed attempts**; approvals: **14/24 final (2 approved, 12 rejected)**, 7 awaiting final, 3 revise re-runs parked; C3.1 failed across arms due to missing strategy channels/pillars. **Rounds 2 & 3:** NOT started (blocked by Round 1 approvals + sequence integrity!). **Rating (2 blind humans, κ, 15-request subset):** NOT completed. **Reporting code gap:** `phase-01a-platform-runtime` lacks §5 stats, §6 κ, §7.1 cost, and appendix (all sit unmerged on `claude/sweet-mendel-344760`), and `metrics.py:868` compares `A` vs `B` instead of `Proposed` vs `A`. **LLM-judge:** not built. |

---

## 8. Tests: What Exists and What It Actually Covers `[Verified]`

*No tests were executed during this audit. Counts are static file/function inspections (plus one commit-message claim noted explicitly).*

- **Backend (`c:\Brandverse\backend\tests\`):** **160 `test_*.py` files** (**49** under `tests/db/`, **111** top-level).
  - **Strong real-logic coverage:**
    - `test_orchestrator_graph.py` (911L): LangGraph 15-step ordering, fan-out, revision loop, interrupt/resume, `edit_out`, `recover()`, `PageEvidence` + `SnapshotStore`, `gates.evaluate`. *(Uses `InMemorySaver` + mock agents + `OfflineSearch`, not real Postgres/Gemini.)*
    - `tests/db/test_rls.py` (80 tests) & `tests/db/test_table_posture.py` (9 tests): Real Postgres (`pgvector/pgvector:pg17` in CI) running all 50 migrations byte-for-byte against `supabase_platform_stub.sql`. Covers cross-tenant RLS, RBAC, delete/truncate posture for all 17 `public` tables, all 24 `app.*` functions, `llm_calls` column grants, custom roles.
    - Pure unit suites with zero/minimal mocks: `test_gates.py`, `test_memory_scoring.py`, `test_necessity_engine.py`, `test_arms.py` (replays live JSON), `test_evaluation_metrics.py`, `test_amendment7*.py` (incl. offline `VertexGeminiConfig.map_openai_params` verifying `budget_tokens` dropped!), `test_ci_has_no_live_credentials.py`, `test_account_posture.py`, `test_schema_doc_sync.py`, `test_event_loop.py`, `test_diagnostic_settings.py`, `test_source_rewrite_hook.py`.
    - `conftest.py` enforces 3-layer real-call guard (strips provider keys, blocks `acompletion`, blocks `LocalEncoder.load`); only 1 test allowlisted in `REAL_PROVIDER_TESTS` (`test_llm_request_body.py`).
  - **What backend tests do NOT cover:**
    - `graph_checkpoints` schema is excluded from `test_table_posture.py` (and `service_role` revoke missing).
    - `test_table_posture.py` checks `INSERT`/`UPDATE` column grants only on `llm_calls`, not the other 16 `public` tables or sequences.
    - `supabase_platform_stub.sql` still has `TODO(project creation)` for `auth.uid()` parity (partially mitigated by `prosrc` checks).
    - `target_guard.py` blocks `supabase.co`/`supabase.com`/`localhost`, not `supabase.net`/`supabase.in`.
    - `test_event_loop.py` line-start regex can miss mid-line `asyncio.run(` calls.
    - `test_ci_has_no_live_credentials.py` catches `eyJ`/`sb_secret_` only, not arbitrary credential shapes.
    - `test_orchestrator_graph.py` fixture uses `'consumer_electronics'` (underscore) while `0018` seeds `'consumer-electronics'` (hyphen).
    - **Zero** CI test of live SearXNG response parsing, live Gemini calls, or live `BAAI/bge-base-en-v1.5` encoder (`embeddings` & `extraction` groups are excluded from CI!).
    - Commit `07c1b59` on `claude/sweet-mendel-344760` *claims* `pytest -q -m "not db" -> 2020 passed, 20 skipped, 756 deselected` (not re-run by us).
    - Contents of the other 47 `tests/db/*.py` files were not inspected (`Unknown`).
- **Frontend (`c:\Brandverse\frontend\`):**
  - **8 unit test files:** 4 contract-sync tests (`campaigns`, `claims`, `runs`, `tenancy` vs `api-contracts.json`) + 4 lib tests (`config`, `sse`, `run-view`, `run-stream`).
  - **1 security test:** `security/bundle.test.ts` (scans `.next/static` & `.next/server/app` for secrets/legacy `service_role` JWT; misses other `.next/server/` subdirs if any).
  - **4 E2E Playwright specs (`frontend/e2e/`):** `approval.spec.ts` (3 tests, **entirely skipped outside `stub` auth mode**), `auth-and-setup.spec.ts` (7 tests, 1 stub-only), `run-view.spec.ts` (6 tests), `tenancy.spec.ts` (1 test).
  - **Frontend test gaps:** **Zero `.test.tsx` tests** across all 11 components and 6 pages; no unit tests for `lib/api.ts`, `lib/supabase.ts`, `lib/use-run-stream.ts`, `lib/use-session.ts`, `contracts/schema-compare.ts`; no E2E for real-run start in `supabase` mode, brand sector/domain editing, viewer/editor RBAC UI, or agency org switch.

---

## 9. Current Phase According to the Plan — and Where Plan and Code Disagree

**Current phase:** **Phase 10 (Evaluation)** — specifically mid-Round-1 human approval sittings (**14/24 final**, **7 awaiting final**, **3 revise re-runs parked**), with **Amendment 7d** registered (`2026-12-09`) and coded behind `Settings.amendment_7d=false` on HEAD `7e1722a`, waiting before Round 2. `[Verified]`

### Plan vs. Code / Reality Disagreements `[Verified]`

| # | Area | Plan / Doc Claim | Code / Observed Reality |
|---|---|---|---|
| 1 | `Phases.md` checkboxes | P0 (0/4), P3 (2/4), P4 (3/4), P5 (1/5), P6 (0/4), P7 (0/9) look unstarted/incomplete; P3 says "no generator exists" | P1–P7 prose & code are built and frozen; P6 produced & approved a real campaign + killed-worker recovery; P7 engine/injection are wired. |
| 2 | Adaptive agents | `PRD.md` M5: "3 to 7 of 7 agents"; `PRD.md` §8: "Baseline B = 7-agent workflow" | Only 5 agents exist (`A1, A2, A3, A6, A7`); Baseline B runs 5; Proposed runs **4 or 5** (only `A2` toggles off at `D0`). |
| 3 | Model routing | `PRD.md` M6: "at least three cost tiers"; `Rules.md` T4: regulated claim verification on Strong | All specialist agents + `BASELINE_A` run on `Tier.STANDARD`; `Tier.CHEAP` unused; `Tier.STRONG` disabled in eval via Amendment 7b. |
| 4 | `D0` meaning | `core/pipeline.py:7,36`, `StartRunForm.tsx:96`, `StartFakeRunForm.tsx:21`: "D0 = memory only (no search) / Step 6 skipped" | `graph.py:46-47` routes `D0` to `fresh_research` (1 query); only `baseline_a` skips step 6. |
| 5 | Live production readiness | `workers/pipeline_factory.py:10-12` says recall is off and "real run works at D0 today" | Recall **is** wired (`:196-206`), and without `RESEARCH_SNAPSHOT_DIR`, **all** depths including `D0` raise `LiveResearchNotEnabled`. |
| 6 | Quota / budget rules | `Rules.md` C4/C9: exhausted daily quota degrades/defers; run aborts `partial` | `llm/ledger.py` raises `QuotaExhausted` → **fails run** (`status='failed'`); no downgrade or deferral. |
| 7 | Admission flow | `core/admission.py:21-24`: insert `runs` row first, mark refused runs `'blocked'` | `api/runs.py:171-186`: calls `_admit()` *before* inserting `runs` — refused runs create only an `audit_log` row. |
| 8 | Anti-patterns (T5) & Voice | `PRD.md` / `Rules.md` T5: 8 predatory anti-patterns blocked; `Design.md` / `PRD.md` §7.1: brand-voice check | Anti-pattern detector **missing** (`A7` advisory only & hidden). Voice vector/similarity **missing**. |
| 9 | `PRD.md` N2 latency | D2 end-to-end `< 5 min` | Unachievable live (8 searches × 120s gap = ~16 min search alone); replay only. |
| 10 | Evaluation scope & amendments | `Phases.md` P10 & `evaluation-plan.md` §6 still mention 30 requests / 90 runs / 18–24 strong calls; Amendment 4 missing as a heading in `evaluation-plan.md` | Registration 2 cut to **24 requests / 72 runs**; rating subset is **15 requests** (stratified, though `metrics.py:828` calls it "random"); Amendment 7b cut strong calls to **0 going forward** (14/54 spent). |
| 11 | Doc drift across specs | `Architecture.md` §4.1 lists `gemini-embedding-2`; §8.3 says 29 block superlatives; §11 lists `LITELLM_MASTER_KEY`; `docs/erd.md` stops at `0021`; `docs/runbook.md` says `WORKER_JOB_TIMEOUT_S=1800`; `claim_classifier.py`/`adapters.py`/`risk.py` docstrings cite `v1`/`v2`; `infrastructure.py:4` says "5 kinds" | Local BGE replaced Gemini embeddings; `v1.yaml` has **30** block superlatives; `LITELLM_MASTER_KEY` unused; schema at `0050` (0049–0050 eval DB only); timeout is `1920`; active prompts are `claim_extract@v3`, `a7_risk@v2`; `INFRASTRUCTURE_FAILURES` has **8** kinds. |
| 12 | `memory_items` reuse & M-score | `Memory.md` §6.3: reuse bumps confidence `+0.02`; `PRD.md` M3 / `Memory.md` §3.2: 6 required slots | `adapters.py:388` hardcodes `reused=[]`; `config/scoring.yaml` reduced `required_slots` to 2 (`[insight, competitor]`). |
| 13 | Branch split | Active branch `phase-01a-platform-runtime` lacks §5/§6/§7.1 reporting & Phase 11 config | All exist unmerged on `claude/sweet-mendel-344760` (`0f88e6b`, `e1ae371`, `07c1b59`). |
| 14 | `baseline_a` voice parity | `PRD.md` §8: floor baseline receives no extra advantage | `adapters.py:259` loads `brands.voice_guidelines` for **`BASELINE_A` ONLY** (`A1`/`A6` ignore it — moot only while test brands have none). |
| 15 | Public site & `Design.md` | `PRD.md` M11 / `Design.md` §7–§9: public marketing site, 3D hero, 9 components | Zero marketing page, zero Three.js, only `PipelineStepper` & `ApprovalBar` equivalents built; `text-bv-faint` fails WCAG AA contrast. |

---

## 10. Top 10 Risks (Security, Bugs & Viva / Professor Challenges)

1. **[VIVA-CRITICAL] Central memory-benefit claim is currently unproven and at risk of blocking Round 2 (`Verified`).** Only 2 of 14 decided Round-1 campaigns were approved (`0` of `12` rejections write memory); `STATUS.md` notes any rejected position-1 `proposed` campaign blocks its brand's Round 2 under sequence integrity (`generation_runner.py:322`). Plus `Precision@10` is **NOT MET**, `reuse`/`adapt` bands never fired on real runs, and `reused=[]` disables reinforcement bumps.
2. **[VIVA-CRITICAL] "Tiered multi-agent + adaptive selection" does not match what actually runs (`Verified`).** Every agent runs on **`Tier.STANDARD`**, `Tier.CHEAP` is unused, `Tier.STRONG` was turned off for the evaluation (Amendment 7b), `A4`/`A5` don't exist, and only `A2` toggles (4 vs 5 agents). A professor will immediately ask: *"What is actually tiered or adaptive here beyond D0/D1/D2 and skipping A2?"*
3. **[VIVA-CRITICAL] Single-model / single-author evaluation & baseline confounds (`Verified`).** Strong tier is Flash (not Pro); `baseline_a` alone reads `brands.voice_guidelines`; `u_source` switched from `floor` to `count` after seeing stage-2 interim data (risking irrelevant memory reducing depth); Round 1 failed `C3.1` in every arm (30/36 non-approvals) due to missing channels/pillars; `Amendment 7d` changes `A1`/`A3` mid-evaluation (Round 2+ only, and `A6` still ignores pillars); `approval_20261202.decisions.jsonl` omits `arm_inferred`; blind review leaks `baseline_a`'s missing `NOT_PRODUCED` sections; no human rater κ yet (`V21`, **1 rater = Datta Sable** via stand-in approver IDs).
4. **[BUG / SAFETY] Superlative gate bypass (`Verified` — `backend/app/core/gates.py:419-425`).** `_superlatives.supported(phrase)` authorizes **every** uncited occurrence of a superlative anywhere in the copy if *any single* statement cites a verified claim containing that phrase — without checking that the statement passed `_term_check`/`_first_party_sole` or appears in `copy`.
5. **[BUG / RUNTIME] Broken cross-origin `PATCH`, orphaned `queued` runs, and misclassified budget refusals (`Verified`).**
   - `api/main.py:91` omits `"PATCH"` from CORS `allow_methods`, breaking `PATCH /api/v1/brands/{brand_id}/sector` from browser origins.
   - `api/runs.py:196` calls `events.append(RunQueued(...))` outside `try/except` — Redis failure leaves an undeletable stuck `'queued'` row.
   - `errors.py:119` omits `DevBudgetRefused`, `EvaluationBudgetRefused`, `StrongTierCapReached`, `StrongTierDisabled` from `ABORTS` — step-11 catches them as `gate_error` **blocked copies** in `audit_log`.
6. **[SECURITY] Unimplemented T5 anti-pattern blocking + missing `brands.domains` API + DNS rebinding + unrevoked JWTs (`Verified`).** The 8 predatory anti-patterns are NOT blocked (`A7` advisory is hidden). Without a `brands.domains` endpoint, `first_party_sole` never fires in normal app use. `research/fetch.py` documents residual DNS rebinding exposure and ignores `Crawl-delay`. Local JWKS JWT verification allows up to 3600s post-revocation access (and open SSE streams stay open after org removal). `POST /api/v1/runs` lets any `owner`/`editor` choose `arm` and `depth_policy`. `approvals` has no append-only trigger (relies on REVOKEs only), `org_members` lacks last-owner protection, and `anon`/`authenticated` retain default unused table-level grants on several tables.
7. **[SECURITY / TOOLING] `block_source_rewrites.py` hook bypasses + unmitigated exposure window (`Verified`).** `.claude/hooks/block_source_rewrites.py` has a Windows backslash self-protection bypass (L52), leaves `.claude/settings.json` unprotected, splits quoted paths containing spaces (L73), and fails on nested parens in `open(...)` (L29). Also `Architecture.md` §4.4 notes an **open exposure window** (`2026-10-17` to `2026-11-03`) where importing LiteLLM loaded `.env` and provider-side counts were never reconciled; `config/accounts.yaml` notes 4 *closed* billing accounts exist on the owner's Google account (only point-in-time `billingEnabled: false` checked).
8. **[BUDGET / ACCOUNTING] Global budget race, unenforced `TPM`, stale breaker, and `orphaned` omission (`Verified`).** `llm/ledger.py:255-268` locks `(org_id, run_id, model.id)` — no global lock for `dev_budget`/`evaluation_budget` (`N-1` concurrent org overrun possible). `tpm: 250000` is never enforced. `rpd` is per-DB only (invisible across throwaway DBs). `daily_report()` drops `'orphaned'` rows. In-memory circuit breaker stays open in long-lived workers. `config.py:265` skips `max_llm_calls_per_run >= worst` check when `evaluation_run=True` (only `production`). `strong` tier list prices **double on `2027-01-01`** ($0.75/$3.75 → $1.50/$7.50).
9. **[DATA LOSS / INFRASTRUCTURE] Single-disk backup & unapplied live migrations (`Verified`).** `C:\BrandverseData\evaluation-snapshot-backup` sits on the **same physical NVMe disk** (`--allow-same-disk` waiver; `yep` engine has been down since 28 Oct, making recapture near-impossible). Migrations `0049`–`0050` are **not** applied to live Supabase; Supabase auto-pauses free projects after 1 week; laptop Wi-Fi AX201 + Modern Standby caused 18 DNS/disconnect failures in session 3; live D2 search latency (~16 min) breaks PRD N2 (<5 min).
10. **[UI / ACCESSIBILITY / COMPLETENESS] Missing marketing site/3D hero, misleading `D0` UI copy, WCAG contrast fail, and unmerged branch (`Verified`).** No public landing page or Three.js hero (`M11`, `N4`–`N6`). `StartRunForm.tsx` falsely labels `D0` "no search" and omits `depth_policy="necessity"`. `--bv-text-faint` (`#5c6484`) measures **3.47:1** on `--bv-void`, **3.32:1** on `--bv-deep`, **3.11:1** on `--bv-surface` — failing WCAG 2.2 AA `4.5:1` (`N9`). Phase 10 §5/§6/§7.1 reporting & Phase 11 scaffolding live unmerged on `claude/sweet-mendel-344760`, and active `metrics.py:868` compares `A` vs `B` instead of `Proposed` vs `A`.

---

## 11. What I Did Not Read or Could Not Verify

### Files Not Read in Full
- Full line-by-line contents of the 47 `backend/tests/db/*.py` files other than `test_rls.py`, `test_table_posture.py`, `conftest.py`, `target_guard.py` (`Unknown` individual assertions).
- Remaining ~95 top-level `backend/tests/test_*.py` files not listed in §8 (`Unknown`).
- Individual bodies of most ~65 `backend/scripts/*.py` files (classified via static pattern scan only — inspect before running!).
- Full prose of `docs/decision-log.md` entries `1.x`, `2.1–2.49`, `4.x–10.x` (339 KB total; headings + `2.55–2.82`, `2.14/2.15/2.19`, `3.1–3.5` read directly).
- Full prose of `docs/evaluation-plan.md` middle sections (280 KB total; §1–§2 amendments, §5–§6, P@10, M-score read directly).
- Large raw JSONL/HTML evaluation artifacts (`evaluation/rating/*.review.json`, `*.order.json` **intentionally skipped** to preserve blinding, `evaluation/relevance/label.html`, `pool_payload.json`, `c:\BrandverseData\evaluation-snapshot\bodies\**`, full `c:\BrandverseData\logs\*.log`).
- Secret values in `.env`, `.env.e2e`, `frontend/.env.local` (**intentionally never read** — variable names only).
- Contents of `c:\Brandverse\backups\` (`bv-pgtest-volume-2026-11-29.tgz` and checkpoint backups).
- Worktree `c:\Brandverse\.claude\worktrees\brandverse-project-status-b0b242` beyond `git log` (18 commits, older PR #2 snapshot).
- Older git history before commit `8b99a78` (429 total commits across branches; recent ~120 inspected via `git log`).
- `docs/rating/*.html` and `docs/rating/rubric-amendment-*.md`.

### Things That Could Not Be Verified Without Running Code / Live Services
- Whether local Postgres (`bv-pgtest`), Redis, SearXNG, or live Supabase are currently up, paused, or drifted (`0049`/`0050` status on live Supabase relies on `Architecture.md` §9).
- Exact current contents/counts inside `brandverse_evaluation` DB (e.g., `arm_inferred` values, exact `proposed` approved/rejected count — sealed until 24th decision).
- Actual test pass/fail status, coverage percentage on `app/core`, `app/memory`, `app/llm` (target 80%), or live CI status on HEAD `7e1722a`.
- Actual runtime behaviour of `BAAI/bge-base-en-v1.5` encoder and `trafilatura` (optional groups).
- Whether Google AI Studio billing remains unlinked right now, or whether the `2026-10-17` to `2026-11-03` exposure window sent unexpected calls.
- Whether any brand in `evaluation/tuning_brands.yaml` shares a parent company with `B01`–`B10` (RQ2b).
- What caused the 1-line uncommitted modification in `evaluation/rating/dryrun_20261201.opens.jsonl`.

### Scripts / Tests / Servers NOT Run (Ask Before Running!)
Per safety rules, none of the following were executed:
- **Paid/Free-API LLM + DB + Redis (mutating):** `backend/scripts/evaluation_generate.py` (default mode), `blind_review.py` (`serve --worker`), `rerun_revision.py` (`--go`/`--requeue`), `phase7_stage2.py`, `evaluation_dry_run.py`, `chunk_f_*.py`, `amendment7_smoke.py`, `amendment7d_dev_test.py`, `capture_a3_answers.py`, `chunk_b_*.py`, `demo_tier_switch.py`, `llm_smoke.py`, `precompute_brief_checks.py`, `provider_probe.py`, `schema_confirm.py`, `v2_probe.py`.
- **Live Web / SearXNG (network + snapshot writes):** `record_session.py`, `fetch_probe.py`, `fetch_cost_probe.py`, `planner_overlap_probe.py`, `searxng_*_probe.py`, `classify_result_types.py`, `rate_probe_lib.py`, `summarise_search_rate.py`.
- **DB Writes (no LLM):** `apply_corrections_seq4.py`, `apply_sector_constraints.py`, `e2e_prepare_db.py`, `e2e_fake_auth.py`, `e2e_grant_approver.py`, `ensure_e2e_users.py`, `flag_test_organisation.py`, `live_migration_dry_run.py`, `tuning_org.py`, `blind_presentation.py`, `a3_answer_length.py`, `repetition_guard_offline_test.py`.
- **Local servers / suites:** `uv run pytest`, `npm run test:e2e`, `app.api`, `app.workers`, `docker compose up`.
- **Read-only inspection scripts you could approve running safely:** `evaluation_generate.py --verify-only`, `evaluation_generate.py --envelope-status`, `evaluation_metrics.py` (without `--json`), `a3_first_try_report.py`, `account_posture.py`, `chain_head.py`, `live_posture.py`, `project_state.py`, `uv run pytest -m "not db"`.

---

## 12. Questions for You

1. **Evaluation Round 2 & rejected Round-1 `proposed` campaigns:** With 12 of 14 decided Round-1 campaigns rejected (0 memory written), how many of the 8 position-1 `proposed` campaigns are on track to be rejected — and if any are rejected, will you amend the sequence-integrity rule (`generation_runner.py:322`), allow synthetic/carried-over memory, or report Round 2/3 as blocked/null for those brands?
2. **Branch merge (`claude/sweet-mendel-344760`):** Do you want `0f88e6b`, `e1ae371`, and `07c1b59` (§5 stats, §6 Cohen's κ, §7.1 cost, raw appendix, Phase 11 scaffolding) merged into `phase-01a-platform-runtime`? And for §5's normality gate (`gate=None`), will you use a Shapiro-Wilk threshold (requiring `scipy` or stdlib) or report Wilcoxon only?
3. **Human raters & viva timeline:** Who will serve as the **second blind human rater** for Cohen's κ on the 15-request rating subset (`V21`)? And are you keeping the **10-week thesis-critical scope** (no `A4`/`A5`, no 3D hero, no live web research, no image generation) explicitly framed as declared scope reductions in the dissertation?
4. **Tiered routing & `Amendment 7b` / `7d` framing:** How do you want to frame "tiered multi-agent + model routing" in your final report now that all agents run on `Tier.STANDARD`, `Tier.CHEAP` is unused, and Amendment 7b disabled `Tier.STRONG` for evaluation? Should `A6` be updated to read `Amendment 7d`'s `channels` and `messaging_pillars`, or kept reading `positioning` only?
5. **Priority fixes before final demo / submission:** Which of the verified code bugs should be fixed first (once you lift read-only mode):
   - `gates.py:419-425` superlative bypass?
   - `api/main.py:91` missing `PATCH` in CORS?
   - `api/runs.py:196` `RunQueued` outside `try/except`?
   - `errors.py:119` non-`ABORTS` budget refusals misclassified as `gate_error` blocks?
   - `StartRunForm.tsx` misleading `D0 · no search` label + exposing `depth_policy="necessity"`?
   - `adapters.py:388` hardcoded `reused=[]`?
6. **Live Supabase vs local eval DB:** Do you plan to apply migrations `0049` and `0050` to live Supabase (`waftkvzmftsuotelbcwp`), or keep the demo/evaluation strictly on local Postgres (`bv-pgtest`)? And do you want an off-disk backup of `C:\BrandverseData\evaluation-snapshot`?
7. **Core Objective #1 taxonomy:** Do you want to update your dissertation/requirements wording to match the code (`verified` / `deduced` / `restricted` claims + `prohibited_phrase` sector rules), or is an `unverified` / `prohibited` claim type actually expected?
8. **Pre-existing dirty file & open security item:** What is the 1-line edit in `evaluation/rating/dryrun_20261201.opens.jsonl` (keep or revert)? Have you checked the Google Cloud request count for the `2026-10-17` to `2026-11-03` LiteLLM `.env` exposure window (`Architecture.md` §4.4)?
