# BrandverseAI — Architecture

| Field | Value |
|---|---|
| Document | Architecture.md |
| Version | 1.0 |
| Date | 14 October 2026 |
| Depends on | `PRD.md` |

---

## 1. Architectural stance

Three commitments decide every structural choice:

1. **Deterministic orchestration, adaptive execution.** The graph of steps is fixed and auditable. What varies is *depth*: which agents run, how much research happens, which model answers. An LLM never decides the control flow of the pipeline — it decides content within a step. This is what makes runs reproducible and debuggable.
2. **Evidence travels with the claim.** A sentence of ad copy is never separated from the source that justifies it. Provenance is a first-class column, not a log line.
3. **Cost is a pre-flight constraint.** Budget is checked before spending, not reported after.

---

## 2. Layer map

```
┌──────────────────────────────────────────────────────────────────┐
│ 1. USERS — Marketers │ Analysts │ Business Users │ Admins        │
├──────────────────────────────────────────────────────────────────┤
│ 2. WEB APPLICATION — Next.js 15 + TypeScript + React 19 (Vercel) │
├──────────────────────────────────────────────────────────────────┤
│ 3. API GATEWAY — FastAPI (laptop)                                │
├────────────────────────────┬─────────────────────────────────────┤
│ 4a. AUTHORIZATION          │ 4b. JOB MANAGEMENT                  │
│     Supabase Auth + RLS    │     Redis + ARQ worker queue        │
├────────────────────────────┴─────────────────────────────────────┤
│ 5. AGENT ORCHESTRATOR — LangGraph 1.2 StateGraph                 │
├─────────────────┬──────────────────┬─────────────────────────────┤
│ 6a. MEMORY      │ 6b. RESEARCH     │ 6c. LLM                     │
│ Postgres +      │ SearXNG +        │ LiteLLM gateway →           │
│ pgvector        │ Trafilatura      │ Gemini 3.x / OSS fallback   │
├─────────────────┴──────────────────┴─────────────────────────────┤
│ 7. SPECIALIST AGENTS — A1 … A7                                   │
├──────────────────────────────────────────────────────────────────┤
│ 8. VALIDATION ENGINE — claim check, voice (registry only), risk  │
├──────────────────────────────────────────────────────────────────┤
│ 9. CAMPAIGN INTELLIGENCE — assembly + scoring                    │
├──────────────┬──────────────────┬────────────────────────────────┤
│ 10a. Reports │ 10b. Creative    │ 10c. Analytics                 │
├──────────────┴──────────────────┴────────────────────────────────┤
│ 11. SUPABASE — Postgres + Storage + Auth (unified data store)    │
└──────────────────────────────────────────────────────────────────┘
```

---

## 3. Technology selection and justification

| Layer | Choice | Why this, not the alternative |
|---|---|---|
| Frontend | Next.js 15, React 19, TypeScript, Tailwind | Server components reduce client JS; Vercel deploy is free at this scale |
| 3D | Three.js r17x via react-three-fiber + drei | Declarative scene graph composes with React state; raw Three.js would fight the component model |
| Backend | FastAPI, Python 3.12 | The agent and ML ecosystem is Python; async-native; automatic OpenAPI schema |
| Orchestration | **LangGraph 1.2.x** | Explicit graph with durable checkpoints. A plain async function chain cannot resume a failed 5-minute run; LangGraph can. |
| LLM gateway | **LiteLLM** | One OpenAI-compatible surface over every provider, with native per-key budgets and fallback chains — exactly the cost governance the PRD demands |
| Models | **Gemini 3.x family** | Cost/quality fit and a 1M-token context for long research packs |
| Database | Supabase Postgres + pgvector | Relational data, vectors, auth and storage in one managed service. Separate vector DB would add a second consistency problem for no benefit at this scale. |
| Search | Self-hosted SearXNG | Metasearch over many engines, JSON API, no per-query cost, no vendor lock |
| Extraction | Trafilatura | Highest-accuracy open main-content extractor; strips boilerplate that would poison embeddings |
| Queue | Redis + ARQ | Runs exceed HTTP timeout; jobs must survive a dyno restart |

### 3.1 Why not a simpler architecture

A single prompt with web search would produce *a* campaign. It would not produce a campaign that costs less the second time, cites its sources, or refuses to invent a product feature. Those three properties require memory, provenance and validation respectively, and each needs real infrastructure. **This is the argument for the whole build — rehearse it.**

---

## 4. Model layer and routing

> ### Model selection and drift
> Gemini 3.x is pinned for better cost/capability than 2.5 — **not** because 2.5 has an announced shutdown (as of 14 Oct 2026, Google's deprecations page lists no end date for it; an earlier draft of this document wrongly stated one, from a stale search result rather than the live page). Provider deprecation pages and prices change without much notice. Verify current IDs, prices and shutdown dates at `ai.google.dev` before every deploy, and never hardcode a model ID outside `config/models.yaml`.

### 4.1 Routing tiers

All tiers run on the Gemini API **free tier** (`Rules.md` C0). Rate limits were read from the
project's AI Studio account on 2026-10-14 and are hard constraints; IDs, limits and prices live
only in `config/models.yaml`.

| Tier | Model (Oct 2026) | Used for | Free tier RPM / TPM / RPD | List price in / out per 1M (not paid) |
|---|---|---|---|---|
| **Cheap** | `gemini-3.1-flash-lite` | Classification, summarisation, query rewriting, metadata extraction, relevance pre-filter | 15 / 250K / 500 | $0.25 / $1.50 |
| **Standard** | `gemini-3.5-flash-lite` | Product intelligence, persona analysis, campaign planning, most agent work | 15 / 250K / 500 | $0.30 / $2.50 |
| **Strong** | `gemini-3.8-flash` | Conflicting evidence, high-risk claims, final strategy arbitration | **5 / 250K / 20** | $0.75 / $3.75 (from 2027-01-01: $1.50 / $7.50) |
| **Embedding** | `gemini-embedding-2` | Memory and retrieval embeddings, 768 dims | 100 / 30K / 1000 | $0.20 / — |
| **Fallback** | OSS model via LiteLLM (Hugging Face / local) | Provider outage, quota exhaustion | — | — |

**Three tiers, not four.** No Pro model is available on the free tier (every Pro model, including
`gemini-3.1-pro` and `gemini-2.5-pro`, is 0 / 0 / 0), so there is no fourth, stronger tier. A
fourth "strong-with-retry" tier was rejected: it is the same model as Strong, adds no capability,
and its retries would spend the scarcest quota (20 requests/day); retries are governed by
`Rules.md` C8, not by a tier. `PRD.md` M6 asks for at least three cost tiers.

**No media tier.** Image-generation models are listed only for paid tiers, so no image is
generated: A6 produces poster prompts as text and `max_media_generations` is effectively 0. This
conflicts with Phase 8's "generated images render in the campaign report"; that criterion cannot
be met at zero cost.

> ### Stated limitation — the strong tier is a Flash model
> The routing design assumed a large capability gap between Standard (Flash) and Strong (Pro).
> On the free tier Strong is `gemini-3.8-flash`, a newer Flash model, against a Flash-Lite
> Standard: the gap is much smaller than designed. `Rules.md` T4 still routes regulated-sector
> work to Strong, but that buys less extra correctness than the design assumed. This **weakens the
> model-routing part of the Phase 7 contribution**: any quality or safety difference attributed to
> routing is bounded by a narrow tier gap, and a null routing effect may reflect the free-tier
> model line-up rather than the routing policy. It is reported as a limitation
> (`docs/evaluation-plan.md` §4), not hidden. The registry makes the tier a one-line change, so a
> paid Pro tier could be evaluated later without code changes — outside this project's
> zero-cost constraint.

### 4.2 Routing policy

Route on five signals, in this order of precedence:

```python
def route(task) -> Tier:
    if task.risk == "high" or task.has_conflicting_evidence or task.t4_required:
        tier = Tier.STRONG            # correctness outranks cost
    elif task.complexity == "trivial" or task.is_structural:
        tier = Tier.CHEAP
    elif budget.remaining_usd < budget.reserve_floor:
        tier = Tier.CHEAP             # degrade rather than abort
    elif task.prior_failures >= 1:
        tier = escalate(task.last_tier)
    else:
        tier = Tier.STANDARD
    return daily_quota.admit(task, tier)   # Rules.md C9: may downgrade or defer, with a reason
```

**No agent defaults to Strong** (`Rules.md` C5: start at the cheapest tier that can do the job;
escalate, do not start high). Strong is reached only through the first branch:

- `task.t4_required` — `Rules.md` T4, by function: the call performs **claim verification or risk
  assessment on regulated-sector output** (health, finance, children's products), whichever agent
  performs it;
- `task.risk == "high"` — the **draft copy** cites or attempts a restricted claim, in any sector
  (`Rules.md` T9: set from the claim gate's report on a generated statement, never from the claims a
  product has on file; defined 2026-10-28, before the strong calls per run were measured);
- `task.has_conflicting_evidence` — sources disagree on a fact the output relies on.

All other calls in a regulated-sector run keep their default tier, and the sector constraint
registry applies to everything regardless of tier. The rule names a function, not an agent, so it
holds unchanged when A4 ships or agents are renumbered. In practice A7 (and A4, where built) runs
on Standard in an ordinary run and escalates call by call.

`daily_quota.admit` applies the per-day budget (`Rules.md` C9). It counts every call per model
since the last RPD reset (midnight Pacific; limits are per Google Cloud project, so development and
test calls count too). A call that would breach its model's RPD is **downgraded** to the next lower
tier with available quota, and the downgrade and its reason are written to `llm_calls.route_reason`
— the run degrades, it does not fail. **Exception:** a call that `Rules.md` T4 or the high-risk rule
requires on Strong is **deferred** until the quota resets, not downgraded, because a downgraded
mandatory safety check would break T4; the run waits with a recorded note. If every tier is
exhausted, the run ends as a partial result flagged `budget_exhausted` (`Rules.md` C4).

Every routing decision is persisted to `llm_calls` with its reason. The evaluation harness reads that table directly.

### 4.3 Rate-limit-aware scheduling

Free-tier RPM limits are low (Strong 5, Standard and Cheap 15, Embedding 100 per minute), and the
Phase 6 parallel agent fan-out would exceed them. All LLM and embedding calls go through one
scheduler per model that holds a token bucket sized to that model's RPM and TPM, so concurrent
agents queue rather than collide. A `429` that still occurs is waited out — honouring the
`retryDelay` Google returns, otherwise exponential backoff with jitter — and retried.

**A rate-limit wait is not a failure.** Waiting on a `429` does not count toward `Rules.md` C8's
cap of two retries for failed calls, and the retried request is the same request, not a new prompt.
Each call records its rate-limit wait time separately from its latency, so the evaluation can
report latency with and without free-tier waits (`docs/evaluation-plan.md` §4). A wait that would
push the run past its latency budget ends the step as a partial result, never a crash.

### 4.4 The call path as built (Phase 2 chunk A, 2026-10-17)

- **One gateway** (`backend/app/llm/gateway.py`): the only code that calls a model
  (`Rules.md` P6). LiteLLM is used **as a library** (`litellm.acompletion`, imported only through
  `app/llm/_litellm.py`), not as the LiteLLM proxy: the proxy's per-key budgets would be a second
  counter beside `llm_calls`, which the budget rule below forbids. `LITELLM_MASTER_KEY` (a proxy
  setting, §11) is therefore unused. LiteLLM's import-time network fetch of its price map is
  switched off; its prices are not used.
- **Tiers, not models, in code.** Code names `cheap` / `standard` / `strong`; the registry
  (`app/llm/registry.py`) reads `config/models.yaml` and derives LiteLLM's model string
  (`<provider>/<id>`). Switching a tier's model is one edited line; `test_llm_registry.py` edits
  exactly one line and checks the call goes to the new model, and fails if any model ID appears
  in code. Cost is computed from the registry's list prices, including dated price changes.
- **Structured output, always.** `structured(schema, ...)` returns a validated Pydantic instance,
  never a string. Output that does not validate gets **one** repair call — a different prompt that
  quotes the validator's errors (`repair-v1`) — then `StructuredOutputInvalid` is raised. At most
  two calls per request (`Rules.md` C8).
- **No hidden retries.** LiteLLM's and the HTTP client's retries are off on every call. A `429` is
  waited out (Google's `retryDelay`, else exponential backoff with jitter) and the same request
  re-sent, at most `llm_max_rate_limit_waits` times and `llm_max_rate_limit_wait_s` seconds in
  total; then the call ends `rate_limited`. Any other provider error ends `error` and is not retried.
- **Budgets are queries of `llm_calls`, never a counter** (`Rules.md` A1; `app/llm/ledger.py`).
  Before each call, one short transaction under an advisory lock reads the run's calls and cost
  (C3), the model's calls since the daily reset — midnight in the zone `models.yaml` names,
  computed by Postgres — (C9) and in the last 60 s (RPM, C10), then refuses (writing a `refused`
  row with the reason), asks the caller to wait for the RPM window, or writes the call's row as
  `pending`. The pending row is the reservation, so concurrent calls cannot both pass a check that
  only one should (`test_llm_ledger.py` fails without the lock). The row is completed with tokens,
  list-price cost, latency, `rate_limit_wait_ms` and outcome when the call returns (migration 0013).
- **Stated limitations.** Google counts quota per Cloud project across every client of the key;
  the ledger sees only calls logged in its own database. Pending calls in a run count toward its
  cost cap at the current call's estimate. An exhausted daily quota fails the run instead of
  degrading it — a divergence from `Rules.md` C4 and C9, stated below. Importing LiteLLM adds about 14 s to a Python process's start (measured 2026-10-17).
- **Admission locks: per organisation, per run and per model, nothing broader.** Three
  transaction-scoped advisory locks, org then run then model (one fixed order, so no deadlock).
  They are held only for the admission transaction — one aggregate query and one insert — never
  during the model call. Parallel agents in one run serialise their admissions but call the model
  concurrently. Admissions in different organisations on different models never wait for each
  other (`test_locks_are_per_org_run_and_model_not_global`). The org lock (added 2026-10-17 for the
  monthly cap below) means admissions across runs of ONE organisation serialise too — every
  organisation has a cap (`monthly_budget_cap_usd` is NOT NULL), so a race-free cap needs it. The
  model lock has no day component: only the current day is ever admitted, so it is the same lock
  in effect. Accepted cost: admission throughput per organisation and per model is bounded by that
  short transaction — far above the free tier's 15 RPM.
- **Organisation monthly cap — enforced at admission** (2026-10-17; it was documented in §9,
  "Organisation budget and rate limits", but not built until then). The org's list-price cost this
  UTC calendar month, from `llm_calls` (refusals and abandoned reservations excluded; pending calls
  at this call's estimate), plus this call's estimate must fit `organisations.monthly_budget_cap_usd`.
  A breach is `BudgetExceeded`, logged as a refusal, and ends the run `partial` with
  `budget_exhausted` exactly as the run caps do. Tested in `test_llm_ledger.py` (whole org, current
  month only, refusals/abandoned/other orgs ignored, 30 concurrent runs) and
  `test_budgeted_run.py`.
- **Abandoned reservations expire after 900 s** (`llm_pending_expiry_s`). A `pending` row older
  than that stops counting toward caps and quotas, so a crashed process cannot tighten a cap for
  ever; it stays in the log and is reported as abandoned. 900 s, not less: a live call can stay
  pending at most (waits + 1) × timeout + total wait = (3 + 1) × 60 + 90 = 330 s at the defaults,
  and `Settings` refuses an expiry at or below that bound, so an in-flight call is never miscounted
  as abandoned. Not more: a crash then costs at most 15 minutes of one slot. Caveat: an abandoned
  call may have reached Google, so excluding it can undercount real usage by one call per crash.

#### Development and smoke calls — invisible to the live ledger

Calls made while developing and smoke-testing are logged to a **throwaway local database**
(`scripts/e2e_prepare_db.py`), never to the live project, whose `llm_calls` and `runs` rows can
never be deleted (0010, 0011). The live ledger cannot see them, yet Google counts them against the
same per-project quota (§4.3), so the live daily count can run below actual usage. They are
therefore tallied here by hand, and every live-verification call is added to this table:

| Date (UTC) | Script | Database | cheap | standard | strong |
|---|---|---|---|---|---|
| 2026-10-17 10:35 | `scripts/llm_smoke.py` (cap 2) | local `brandverse_e2e` | 1 | 0 | 0 |
| 2026-10-18 02:22–02:29 | `scripts/v2_probe.py` (cap 10; approved: 10 strong) | local `brandverse_v2_probe` | 0 | 0 | 10 |
| 2026-10-18 02:58–11:07 | `scripts/schema_confirm.py` (cap 3 across runs; approved: 3 cheap) | local `brandverse_v2_probe` | 3 | 0 | 0 |
| 2026-10-29 17:33 | `scripts/chunk_b_live.py` (cap 6; approved: 6 standard, tuning organisation) | local `brandverse_chunk_b` | 0 | 4 | 0 |
| 2026-10-29 17:35 | `scripts/chunk_b_a7_probe.py` (cap 1, within the same 6) | local `brandverse_chunk_b` | 0 | 1 | 0 |
| 2026-10-30 16:22 | `scripts/chunk_b_d1_replay.py` (cap 10; approved: 10 standard, tuning organisation) | local `brandverse_chunk_b` | 0 | 7 | 0 |
| 2026-10-30 17:03 | `scripts/chunk_b_revision_run.py` (cap 3; the remaining 3 of the 10) | local `brandverse_chunk_b` | 0 | 3 | 0 |
| 2026-10-30 17:41 | `scripts/chunk_b_revision_run.py --mode x` (cap 5; of the 12 approved for the V11 re-run) | local `brandverse_chunk_b` | 0 | 2 | 0 |
| 2026-10-30 17:46 | `scripts/chunk_b_revision_run.py --mode x --cap 3` | local `brandverse_chunk_b` | 0 | 3 | 0 |
| 2026-10-30 17:46 | `scripts/chunk_b_revision_run.py --mode y` (stopped by the system after its first call) | local `brandverse_chunk_b` | 0 | 1 | 0 |
| 2026-10-31 03:43 | `scripts/chunk_b_revision_run.py --mode y --cap 6` (rerun; completed) | local `brandverse_chunk_b` | 0 | 4 | 0 |
| 2026-10-31 03:5x | `scripts/precompute_brief_checks.py --requests all --max-calls 30` (approved: 30 standard) | local `brandverse_chunk_b` | 0 | 30 | 0 |
| 2026-10-31 04:19 | `scripts/chunk_b_revision_run.py --mode z --cap 6` (approved: 6 standard; 2 used) | local `brandverse_chunk_b` | 0 | 2 | 0 |
| 2026-11-01 | `scripts/chunk_f_first_campaign.py --max-calls 10` (chunk F, the first real campaign: R10 at D1, research REPLAYED from the snapshot, through `POST /api/v1/runs`, the real worker and an approver's `POST .../approve`; 7 of the 10 capped, all `ok`) | local `brandverse_chunk_f` | 0 | 7 | 0 |
| 2026-11-01 | `scripts/chunk_f_killed_worker.py --max-calls 14` (chunk F, the killed-worker run: R10 at D1, replayed research; worker 1 force-killed after 2 calls with A3 and A2 in flight, worker 2's start-up sweep recovered the run; 12 rows: 10 `ok` + 2 abandoned `pending`, counted as spent because they may have reached the provider) | local `brandverse_chunk_f_kill` | 0 | 12 | 0 |
| 2026-11-01 | `scripts/chunk_f_agreement_round.py --max-calls 12` (the 10 campaigns for the 8 November rater-agreement round: fictional products, depth D0, no research; 70 rows: 69 `ok` and 1 `invalid_output` that was repaired; ADMISSION 10, A1 10, A3 11, A6 13, A7 26; list price $0.043) | local `brandverse_agreement` | 0 | 70 | 0 |
| **Total** | | | **4** | **146** | **10** |

**Standing budget (owner, 2026-10-31): 60 Standard-tier calls in the tuning organisation for Phase 6 chunks D, E and F;
no strong tier without asking; the running tally is reported in every report.** Counted against the 60 so far: the V11
re-runs X and Y (10 calls: 2 + 3 + 1 + 4 in the rows dated 2026-10-30) and the revision test z (2), plus chunk F's first real campaign (7, 2026-11-01) and the killed-worker run (12, counting 2 abandoned reservations) = **31 of 60 spent**; the agreement round's 70 calls (ordered by the owner
on 2026-11-01, outside the original chunk D/E/F scope) take the project's development total to 101, **over the 60. New ceiling (owner, 2026-11-01): 250 calls of any tier, CONDITIONAL on written confirmation that no
billing account is linked to the project; enforced in the ledger (`config/dev_budget.yaml`, `app/llm/dev_budget.py`), every call refused until the condition is recorded. 101 spent, 149 remaining.** Not counted against it: the 30 calls of the brief-check precompute (approved separately), and everything
before the standing budget (chunk B's earlier live runs: the rows through the first full D1 run and its first forced
revision). The 4 unused calls of z's approval are folded in with no separate accounting. The table counts calls made.

2026-10-29, Phase 6 chunk B, `gemini-3.5-flash-lite` (standard), 5 of the 6 approved calls, all `ok`, none refused, no
rate-limit wait: one run at depth D0 on a non-regulated product in a throwaway tuning (practice) organisation: A3 446 in / 227
out, A6 505 / 83, the claim classifier 418 / 124, A7 445 / 5 (copy clean: no flags), $0.0016 list price in all; then one A7
call on a PLANTED copy, 443 / 238. The run parked at the approval step as designed. Outputs:
`evaluation/probes/chunk_b_live_20261029T173345Z.json`, `chunk_b_a7_planted_20261029T173528Z.json`. One call of the six remains.

2026-10-30, Phase 6 chunk B, `gemini-3.5-flash-lite` (standard), 7 of the 10 approved calls, none refused, no rate-limit
wait: ONE FULL D1 RUN of the graph on request R10 (footwear, non-regulated) with the research step REPLAYING the evaluation
snapshot (98 findings from 4 replayed searches, zero live searches or fetches). A1 492 in / 167 out, A3 711 / 290 (`invalid_output`)
then its one repair 1,064 / 226, A2 3,919 / 750, A6 745 / 94 (33.2 s), the claim classifier 529 / 274, A7 465 / 5; $0.0069 list
price in all. The copy passed every gate on the first draft, so no revision round ran and none was forced. The run parked at
the approval step. Report (holds A2's quotations, so outside the repository):
`C:\BrandverseData\evaluation-runs\d1_replay_R10_20261030T162218Z.json`. The other three of the ten calls were used the
same evening, forcing a revision round: the claim classifier (`claim_extract@v2`) 720 in / 483 out, A6's revision
752 / 102, the classifier again 718 / 587, $0.0036 list price; a fourth call (A6, round 2) was refused by the run's cap of
three. Report: `C:\BrandverseData\evaluation-runs\revision_R10_20261030T170333Z.json`.

2026-10-18, V2 probe: all ten strong-tier calls ended `error` and produced no result — eight
`400 INVALID_ARGUMENT`, one client timeout at 90 s, one `503 UNAVAILABLE`. Whether Google counted
the failed requests against the 20/day strong quota is not known; the tally assumes it did. The
script ran on after the first `400`, a systematic error; it should have stopped there
(`evaluation/probes/v2_adversarial_2026-10-18.json`; `docs/evaluation-plan.md`, V2).

2026-10-18, schema fix confirmation (`app/llm/schema.py`), all on `gemini-3.1-flash-lite`:
call 1, classifier schema with nullable type lists and `maxItems` — `400`; call 2, control
(yesterday's flat smoke request through today's gateway) — `ok`, 19 in / 27 out; call 3, classifier
schema with nullables optional and no item counts — `ok`, 343 in / 82 out, 2,343 ms. The budget of
three was not exceeded.

Counts are read from the throwaway database's `llm_calls`, not from the script. 2026-10-17: one
`ok` row on `gemini-3.1-flash-lite`, valid on the first call (no repair); 19 input / 27 output
tokens, $0.000045 list-price equivalent, latency 12,265 ms, no rate-limit wait; the row was
completed 24 ms after the call returned.

The key belongs to a dedicated Google Cloud project (`brandverse-ai`) that nothing else uses
(stated by the user 2026-10-17), so the only calls the live ledger cannot see are the ones in this
table. The same day the user re-read the free-tier limits for that project: 15/500 (cheap),
15/500 (standard), 5/20 (strong), 100/1000 (embedding) RPM/RPD — identical to `config/models.yaml`.

**No development, test or smoke call ever reaches the strong tier, on any database.** Enforced, not
left to discipline: the gateway refuses the strong tier unless `llm_allow_strong_tier` is set
(default false; set only for evaluation runs), before admission and before any provider call, and
records the refusal (`test_the_strong_tier_is_refused_unless_explicitly_allowed`). The smoke script
constructs its gateway with the strong tier off whatever the settings say.

**The one scoped exception: the tuning organisation (owner, 2026-10-28), to measure `s`.** The strong
calls a run takes cannot be measured without making them, so `llm_strong_tier_org_id` enables the strong
tier for ONE organisation, and only while it is flagged `is_practice`: the gateway refuses a strong call from
any other organisation, and from the named one if it is not (or no longer) flagged, before admission and before
any provider call, on every call (`organisation_is_practice`, read from the database each time). Setting it
overrides `llm_allow_strong_tier`: it can only narrow, never widen. Every call is logged to `llm_calls` and
counted against the 20/day like any other. The `is_practice` flag keeps the runs out of every evaluation read
(`app/evaluation/*`). Proven by `tests/test_llm_gateway.py` (`scoped` tests: other organisation refused with
and without the global flag; unflagged refused; cheap tier unaffected), with each guard shown to fail when
removed, and `tests/db/test_llm_ledger.py`. The tuning organisation does not exist yet and the setting is
unset: nothing is enabled until the tuning runs are scheduled.

**Split and capped (owner, 2026-11-01).** `llm_strong_tier_org_id` decided both which organisation derives `tuning` approvals
and whether the strong tier is live. They are two settings now: `tuning_org_id` is IDENTITY (it enables nothing, so the real
calibration record is written at `kind = 'calibration'` with no strong-tier spend), and `llm_strong_tier_org_id` is PERMISSION.
A permission carries a cap, enforced where the call is made and not remembered: `llm_strong_tier_max_calls` is required with
it (Settings refuses one without), a gateway scoped to an organisation refuses to be built unless its ledger carries the cap
for that same organisation, and `CallLedger.admit` counts the organisation's strong calls that were not refused, under the
organisation's lock, and refuses the call after the last one (`StrongTierCapReached`). Driven to the limit in
`tests/db/test_llm_ledger.py` (six admitted, the seventh and the eighth refused and recorded; ten concurrent calls with a cap
of three admit exactly three).

**Strong-tier billing check (2026-11-01), written before any strong call.** *Verified from Google's documentation
([billing](https://ai.google.dev/gemini-api/docs/billing), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)):*
a paid tier exists only when a billing account is linked and prepaid credit added (a minimum of $5), the API serves paid
requests only with a positive prepay balance, and a linked billing account makes usage chargeable irrespective of earlier free
limits. *From this repository:* the strong model `gemini-3.8-flash` is registered at the FREE tier's 5 per minute and 20 per
day, read from the project's own AI Studio account on 2026-10-14 and again 2026-10-17 (a linked billing account would have shown
paid-tier limits); list price $0.75 per 1M input and $3.75 per 1M output tokens through 2026-12-31. *Six calls* of at most about
4,000 input and 1,000 output tokens each are at most 24,000 input and 6,000 output tokens: about **$0.04 at list price**, which is
a figure for the cost report and not a charge if the project is on the free tier. *What cannot be verified from here and decides
the answer:* **whether a billing account is linked to Cloud project `brandverse-ai` today.** The two readings above are dated
weeks ago. If one is linked, a single request is billable and the answer is no. The strong-tier calls are therefore NOT made until
the owner confirms, from AI Studio or the Cloud console, that no billing account is linked to the project.

**If billing turns out to be linked, the damage is retroactive and is recorded here now, before the answer.** Google's documentation
says a linked billing account makes usage chargeable irrespective of earlier free limits, so every model call this project has
made since the account was linked was billable, not only the strong-tier calls to come: the **31 Standard calls of the standing
budget (12 + the 7 of chunk F's first real campaign + the 12 of its killed-worker run), the 30 brief-check precompute calls, the 15 earlier chunk B calls, and the 4
Cheap and 10 Strong calls of the earlier probes (the tally above, 76 Standard, 4 Cheap, 10 Strong in all)**, at list prices that put
the whole tally well under one US dollar. The zero-budget constraint (`Rules.md` C0) would then have been breached retroactively, by
an amount the tally can state and the billing account would show. The owner is checking (2026-11-01).

**UPDATE, 4 November 2026 (later): the condition is CONFIRMED by gcloud and `billing_unlinked_confirmed_on` is 2026-11-04.**
- **Project found.** `gcloud projects list` shows display name `brandverse-ai` = project ID **`gen-lang-client-0622579315`** (number 905001837844, created 2026-10-17 10:27 UTC). The name was right; the ID is what the commands need. The "unverified" entry below is corrected: it is verified to exist under the account `dattasable1213`.
- **Clear false.** `gcloud billing projects describe gen-lang-client-0622579315` printed `billingEnabled: false`, `billingAccountName: ''`. Basis of the date: this gcloud reading, with the owner's statement (no card, no free trial) as corroboration.
- **Two limits stated.** (1) It is the state AT THE READING; billing history is not shown, so linkage between 2026-10-17 and now is not excluded by it (the free-tier limits read 2026-10-14 and 10-17 and the zero-spend tally argue against it, nothing more). (2) `gcloud billing accounts list` is NOT empty: four accounts exist ("My Billing Account", "… 1", "… 2", "… 3"), **all closed** (OPEN False), none listing this project; one lists `project-e946952a-b9bd-4108-a13`. That contradicts "no billing account ever existed" in the owner's statement (the accounts were presumably created by a trial offer on this Google account); it does not contradict the condition, which is about this project. Reported to the owner, not resolved here.

**Account audit COMPLETE (4 November 2026): no non-Datta project credential.** Machine-read: gcloud (sole credentialed account `dattasable1213@gmail.com`), the Cloud project `gen-lang-client-0622579315` and the Gemini key's parent (sole `roles/owner` `dattasable1213@gmail.com`), the git author, the origin remote (`Datta23-s`). **Attested by the owner, not machine-checked:** the Supabase project `brandverse-ai` (ref `waftkvzmftsuotelbcwp`) sits in "Datta23-s's Org" on the free plan, authenticated through the GitHub account `Datta23-s`, which is `dattasable1213@gmail.com` (recorded in `config/accounts.yaml` `attested`; upgrade if a reading is found). Out of scope by Kundan's ruling (`Rules.md` P17): the Claude Code login and Claude's connectors.

**Billing condition: provenance of the evidence (4 November 2026, earlier the same day; superseded by the update above). `billing_unlinked_confirmed_on` was still null when this was written.**
- **The project name is UNVERIFIED.** `brandverse-ai` is the name the user stated on 2026-10-17 (above); no console, AI Studio page or command has
  shown it to be the project that owns the key. On 2026-11-04 `gcloud billing projects describe brandverse-ai` run as `dattasable1213@gmail.com`
  returned "does not have permission … (or it may not exist)": that is neither a false nor a true, and nothing was set from it. It may mean the
  project belongs to another account, or the name is wrong. To be confirmed by Kundan from AI Studio's API keys page.
- **The narrower fact the condition needs** is "does any billing account exist", because one cannot exist without a payment method being entered.
  The owner asked Kundan on 2026-11-04 whether he ever added a card or accepted a free trial on any Google account.
  - *If no:* the date is set with the basis recorded here as **the owner's statement that no payment method was ever added, NOT a console
    verification**. The weaker basis stays visible in this section and is upgraded if a console reading is later found.
  - *If yes:* it stays null, every call stays refused, and the whole spend position is reassessed, including the window below.
- **Exposure window, OPEN (neither closed nor a breach).** From 2026-10-17 16:07 IST (LiteLLM gateway committed, d8905fb; the `.env` with a live
  key had existed since 15:59) to 2026-11-03 17:37 IST (8c15d47 stopped LiteLLM loading `.env` and added the test guard), importing LiteLLM
  copied the key into every local test process. Before the development gate (44e6977, 2026-11-03 16:47 IST) a test gateway built on the real
  provider call, or any call outside the gateway, was not refused. After it, a real call without a development budget raises at construction,
  and test databases are not in `config/dev_budget.yaml`, so they are refused. Whether a call was made in the window is decided only by
  comparing the provider-side request count for the key over that window with the ledger's 146 Standard, 4 Cheap and 10 Strong, which needs
  the owner's console. Not resolved on inference.

#### Prompts — versioned templates, recorded per call (Phase 2 chunk B, 2026-10-17)

- **Templates are files**, `config/prompts/<prompt_id>/<version>.yaml`, each naming its own id
  and version (which must match its path), its variables and its system/user text, with
  `string.Template` placeholders (`$name`) — no inline f-strings, no expressions. The gateway
  accepts only a `RenderedPrompt` (`app/llm/prompts.py`); callers name the version explicitly
  (there is no "latest"). The repair prompt is a template too (`structured_repair@v1`).
- **A released version is immutable.** `config/prompts/versions.lock` holds each version file's
  SHA-256 (line endings normalised); the library refuses to load if a file is edited, unlocked
  or missing. A change is a new version file, a new lock line and a caller naming it. Stated
  limitation: someone could edit a file *and* its lock line; that is a deliberate act visible in
  the diff, not an accident.
- **The call configuration is locked with the text.** A prompt file may set `temperature:` (the
  classifier and A7 run at 0, `decision-log.md` 2.8); it is a field of the file, so it is under the
  same hash, and a changed temperature is a new version. The gateway passes it to the provider and to
  the repair of that prompt; a prompt that sets none is called at the provider's default.
- **Every `llm_calls` row records `prompt_id` and `prompt_version`** (migration 0014, NOT NULL),
  refusals included. A repair call records the repair template; its `route_reason` names the
  prompt it repaired.
- **A mid-evaluation prompt change is detectable.** `app/evaluation/prompt_versions.py` reads
  `llm_calls` joined to `runs.arm` for the evaluation organisations (practice organisations
  excluded), optionally bounded by time, and flags a prompt used in more than one version within
  an arm (`mixed_within_arm`) or in different versions by arms that both use it
  (`differs_across_arms`). Refusals count: they show what the code would have sent.
  Tested in `tests/db/test_prompt_versions.py`.

#### Decision — the run executor and the run statuses (2026-10-17)

**Context.** `Rules.md` C4 requires a budget breach to return a partial result flagged
`budget_exhausted`, and the Phase 2 exit criterion needed a run to show it. No document defined
how a run ends or what `runs.status` may hold (0005 declares it `text not null default 'queued'`,
with no check). Both were decided in Phase 2 chunk B, by the implementation, not by the documents;
they are recorded here so they are not reinvented.

**Decision.**
- **One executor: `app/core/budgeted_run.py`.** It runs a run's LLM steps in order, each seeing the
  outputs before it. When the ledger refuses a call with `BudgetExceeded` — the run's call or cost
  cap (C3) or the organisation's monthly cap — the run stops there and returns a `RunOutcome`: the
  completed steps' outputs, the steps not run, the refusal's reason, `budget_exhausted = true`.
  It is the only code that writes a run's end (`end_run`): `status`, `budget_exhausted`,
  `completed_at`, and `llm_call_count` / `total_cost_usd` derived from `llm_calls` in the same
  statement (never a counter, `Rules.md` A1; `total_cost_usd` is rounded to its 4 decimals, so
  `llm_calls` stays the source).
- **Statuses.** `queued` (the column default, written when the run row is created), then exactly
  one of:

  | Status | Meaning | `budget_exhausted` |
  |---|---|---|
  | `completed` | Every step ran | false |
  | `partial` | Stopped by a budget refusal; the completed steps' output is kept and returned | true |
  | `failed` | Any other error, cancellation included; re-raised to the caller | false |
  | `blocked` | A truth or safety gate stopped the run (0015, `app/core/admission.py`); a result in its own right | false |

  And one non-terminal status, added 2026-10-29 (Phase 6 chunk A, migration 0033):

  | Status | Meaning | Written by |
  |---|---|---|
  | `awaiting_approval` | The graph is suspended at the human-approval interrupt (§5.3), its state held in the checkpoint. Not terminal: the run leaves it by resuming to one of the four terminal statuses above (an approval, a rejection, or a failure on resume). `completed_at` stays null. | `suspend_run` in `app/core/budgeted_run.py`, the executor's own module: the graph never writes `runs.status` |

**Reasoning.** `partial` is separate from `completed` because C4 forbids a silent truncation and
`Rules.md` A2 requires capped runs to be counted in the evaluation, not to vanish into
"completed". It is separate from `failed` because a partial run has usable, validated output and a
failed one has none; the evaluation reports them differently. `budget_exhausted` stays a column of
its own (0005) beside the status: it says *why* a run is partial, and §4.3 already names a second
way to be partial (a step ending at the latency budget), which will have to be told apart.
`QuotaExhausted` is deliberately not a budget breach: C9 says it should downgrade or defer, which
is not built (next section), so it fails the run rather than being disguised as `partial`.

**Consequence — binding on Phase 6.** The LangGraph pipeline **must** run its LLM steps under this
executor — as `Step`s, or by ending the run through `end_run` with a `RunOutcome` — and must not
write `runs.status` itself or build a second executor (`Phases.md` Phase 6 deliverables). New
statuses (for example a running state for the UI, or one for a latency-budget stop) are added
here, in this table, before any code writes them. **The database enforces the list:** `runs_status_check`
(0015, replaced by 0033 to add `awaiting_approval`) refuses any other value, so a writer cannot invent
a status; the rule above decides who writes the ones that exist. (This section said until 2026-10-29
that `runs.status` had no CHECK. It has had one since 0015; the sentence was stale.)

Tested with a mocked provider in `tests/db/test_budgeted_run.py`: run call cap, run cost cap,
organisation monthly cap (each `partial`, flagged), within budget (`completed`), another error
(`failed`, re-raised).

#### Known divergence from Rules.md C4 and C9 — an exhausted daily quota fails the run

**`Rules.md` C9** (approved 2026-10-14): a call that would breach its model's daily quota (RPD) is
downgraded to a lower tier with the reason logged in `llm_calls.route_reason`; only a strong-tier
call that `Rules.md` T4 requires is deferred until the quota resets; the run degrades rather than
fails. **`Rules.md` C4**: a breach returns a partial result, never a hard failure.

**What the code does (Phase 2, 2026-10-17):** the ledger refuses the call (`QuotaExhausted`,
logged as a refusal with its reason) and the executor **fails the run** (`runs.status =
'failed'`). Neither downgrade nor deferral exists. Both need the routing policy — which tier is
"lower" for a given call, and which calls T4 binds to the strong tier — and that is Phase 7
(`Phases.md` Phase 7, "Close the C4/C9 daily-quota gap"). **Until Phase 7 lands, a run that
exhausts a daily quota fails rather than degrading**, and nothing written about this project may
claim otherwise.

#### Cost visibility — measured (2026-10-17)

From the provider's reply reaching the gateway to a separate connection reading that call's
cost: **20 mocked calls against local Postgres, min 9.5 ms, median 11.3 ms, max 19.4 ms**
(`test_cost_is_in_the_database_within_one_second_of_every_call`, which asserts every interval is
under 1 s). The one real call (above) completed its row 24 ms after the reply. Production writes
go through the Supavisor session pooler instead: a read-only transaction of the same shape as
`ledger.finish()` (BEGIN, one statement, COMMIT) took **min 35 ms, median 36 ms, max 48 ms** over
20 runs from the laptop. That is a proxy measurement; no row was written to the live project.

Live tier switch, mocked provider (`scripts/demo_tier_switch.py`, 2026-10-17): one edited line
in a copy of `config/models.yaml` (`id: gemini-3.1-flash-lite` → `id: mock-switched-model`);
the provider received `gemini/gemini-3.1-flash-lite` before and `gemini/mock-switched-model`
after, the `llm_calls` rows recorded each, and the other tiers were unchanged. Rows went to their
own throwaway database (`brandverse_tier_switch_demo`), not to `brandverse_e2e`, so mocked calls
never enter the real-call tally.

---

## 5. Orchestration

### 5.1 Graph shape

```
START
  │
  ├─ normalise_request          (step 1)
  ├─ load_product_context       (step 2)
  ├─ validate_product_truth     (step 3)  ──► [blocked] ──► END
  ├─ retrieve_memory            (step 4)
  ├─ assess_research_necessity  (step 5)
  │     │
  │     ├─ D0 ──────────────────────────────┐
  │     ├─ D1 ──► focused_research          │   (step 6)
  │     └─ D2 ──► deep_research             │
  │                                          │
  ├─ select_agents  ◄───────────────────────┘  (step 7a)
  ├─ run_agents     [parallel fan-out]         (step 7b)
  ├─ personalise                               (step 8)
  ├─ build_strategy                            (step 9)
  ├─ generate_creative                         (step 10)
  ├─ validate_evidence                         (step 11)
  │     └─ [fail & rounds_left] ──► generate_creative
  ├─ await_human_approval        [interrupt]   (step 12)
  ├─ assemble_campaign                         (step 13)
  ├─ record_feedback                           (step 14)
  └─ write_memory                              (step 15)
END
```

### 5.2 State schema

```python
from typing import Annotated, Literal, TypedDict
from operator import add

class RunState(TypedDict):
    run_id: str
    org_id: str
    request: dict
    product: dict | None
    truth: dict | None                      # verified / deduced / restricted
    memory_hits: list[dict]
    memory_coverage: float                  # 0..1
    research_score: float                   # R
    depth: Literal["D0", "D1", "D2"]
    findings: Annotated[list[dict], add]    # reducer: agents append concurrently
    selected_agents: list[str]
    agent_outputs: Annotated[dict, merge_dicts]
    personas: list[dict]
    strategy: dict | None
    creative: dict | None
    validation: dict | None
    revision_round: int
    approval: dict | None
    budget: dict                            # spent, remaining, caps
    errors: Annotated[list[dict], add]
```

`findings` and `agent_outputs` use reducers because agents run concurrently. Without reducers, parallel writes to the same key raise `InvalidUpdateError` — this is the single most common LangGraph mistake.

### 5.3 Durability and human-in-the-loop

- **At-least-once.** A worker killed inside a node resumes from the last checkpoint and runs that node again; nodes must be safe to repeat, and the model calls a repeated node makes are told apart in the log by `(step, revision_round, execution_id)` (migration 0035). What the evaluation does with them, and the audit of every other effect of a re-run, is `docs/evaluation-plan.md` "Re-executed steps".
- Compile with a Postgres checkpointer: `graph = builder.compile(checkpointer=saver, interrupt_before=["await_human_approval"])`
- Every run carries `config={"configurable": {"thread_id": run_id}}`
- The approval interrupt suspends the graph. The frontend polls run status; approval resumes from the checkpoint with `graph.invoke(None, config)`. No state is held in memory between the two.
- Set `LANGGRAPH_STRICT_MSGPACK=true`.

---

## 6. Research layer

### 6.1 Research Necessity Engine

```
R = wₙN + wᵤU + w_fF + wₛS + wₑE
```

| Symbol | Meaning | Source |
|---|---|---|
| `N` | Novelty of request vs memory | 1 − max cosine similarity to prior runs |
| `U` | Uncertainty | fraction of required knowledge slots unfilled |
| `F` | Freshness requirement | from request type: pricing/competitor = high, brand voice = low |
| `S` | Sector risk | regulated sectors (health, finance) score high |
| `E` | Evidence requirement | claims needing external proof |

Default weights `wₙ=0.30, wᵤ=0.25, w_f=0.20, wₛ=0.15, wₑ=0.10`. **Weights live in `config/scoring.yaml` and must be tuned and reported in Phase 10 — publishing untuned defaults as findings is not acceptable.**

| R range | Depth | Behaviour |
|---|---|---|
| `R < 0.35` | **D0** | Reuse memory plus **ONE fresh query** (the forced fresh slot, `Memory.md` section 9; decision-log 2.36, 2.38): not zero searches. A2 does not run at D0, so the query surfaces new sources to A3 as evidence titles and writes no new memory: **the freshness floor is PARTIAL**, which sustained production use at D0 would expose (production-hardening list). SRR counts the query. |
| `0.35 ≤ R < 0.70` | **D1** | Focused research: the planner's first pass, 4 queries, one per facet |
| `R ≥ 0.70` | **D2** | Deep research: the planner's whole list, 8 queries (4 facets × 2). Multi-hop was considered and dropped on scope (`docs/evaluation-plan.md` §8); q = 8 stands: the within-facet overlap measured 0.10 (cross-facet 0.01), `docs/evaluation-plan.md` §8 |

**6.1a As built (Phase 7, 2026-11-06; decision-log 2.35 to 2.45). Where this differs from the design above, this is what runs.**
- **R**: `R = (0.30 N + 0.25 U + 0.15 S) / 0.70`; `F` and `E` are dropped (no source; decision-log 2.18). `N = 1 − max cosine` between the request and the organisation's earlier APPROVED requests (1 with none; local encoder, no model call). **`U = 1 − min(1, n/12)`, n = every recalled item (`necessity.u_source: count`, Registration 2 Amendment 1, `docs/phase7-first-decision.md` 7b)**; the original definition counted only items at semantic match 0.55 and was inert. `S = 1` for a regulated sector. **Depth bands: D0 below 0.20, D2 from 0.32** (frozen terciles of coverage, not the 0.35 / 0.70 above). Computed at step 5 (`app/memory/necessity.py`); R, each input, the depth advised and the depth used are logged with the run and kept in the campaign's strategy.
- **Depth policy**: a request carries `depth_policy`: `requested` (baselines, tuning: the run does the depth named) or `necessity` (the Proposed arm: R chooses it). A run that asks for the engine on a pipeline without it fails; it never quietly keeps the requested depth.
- **D0 is ONE fresh query, not zero searches** (the forced fresh slot, `Memory.md` 9; the table row above). **A2 runs iff the depth is not D0** and reads 0 / 6 / 10 pages at D0 / D1 / D2 (`PAGES_BY_DEPTH`); the reason for each pool agent is stored with the run (`agent_rationale`).
- **Memory injection** (step 9, `app/memory/injection.py`): items banded by M (reuse ≥ 0.90, adapt 0.80 to 0.89, support 0.65 to 0.79; below 0.65 nothing), `insight` and `competitor` only, best M first, **at most 12**, shown to **A6 only** (`a6_copy@v3` for every arm). Only the `support` band occurred in real data. See `Memory.md` 3.2.
- **Budgets**: the evaluation has its own call budget (`config/evaluation_budget.yaml`, 660 + 300 for re-runs, disjoint from the development ceiling); a production or evaluation worker with real agents refuses to start without `RESEARCH_STEP_TIMEOUT_S` in 60 to 1140 s, and the per-run call cap must cover the worst case of 19 (decision-log 2.39).
- **Failure classification**: a request is a sequence of attempts; if any attempt in a sequence that ENDS in failure was an infrastructure failure, the whole sequence is classified as it (`docs/evaluation-plan.md` Amendment 2); a success after a provider retry is kept, flagged, and checked for sensitivity.

### 6.2 Pipeline

`query planning → SearXNG (JSON) → dedupe by canonical URL → fetch → Trafilatura extract → source scoring → chunk → embed → stage as findings`

**Source scoring** combines domain authority, recency and specificity to the query (`backend/app/research/source_scoring.py`, weights and threshold in `config/scoring.yaml` `source:`). **Corroboration count is not modelled** (decided 2026-10-25, `Memory.md` §3.1): it would need a bonus with no principled value, and is future work. An item backed by several pages carries the maximum of their scores. Findings below threshold are discarded, not passed to agents — unscored sources are how hallucinated authority enters a system.

**Zero-retention.** Raw fetched page bodies live in Redis with a TTL and are never written to Postgres. Only extracted, scored, attributed findings persist. This is the implementable core of the paper's privacy boundary.

**The one scoped exception: the evaluation page snapshot (owner, 2026-10-28).** For the evaluation, page bodies are frozen so that every arm of a request reasons over the same pages (`docs/evaluation-plan.md` section 8). Those frozen bodies may live on disk, outside Redis, under these conditions, and nowhere else does the rule bend: (1) **an evaluation namespace only**: the store is a separate directory the product pipeline never reads or writes, and a test refuses raw bodies written anywhere else; (2) **not in the repository** (third-party content, as for the search snapshot): the repository holds only the manifest and hashes; (3) **retained on the laptop and one backup** for as long as the thesis stands, because reproducibility claims depend on the store existing; (4) **not published or shared**: it is a working corpus of other people's pages, held for research and not redistributed. The exception exists because the bodies are public pages fetched by queries made of category terms, in an evaluation that handles no customer data; it does not touch the production path, where the rule is unchanged and Postgres still never holds a page body (`Rules.md` P11).

**Where the store lives, and the backup (a condition, not a to-do; owner, 2026-10-28).** *The store:* `C:\BrandverseData\evaluation-snapshot` on the laptop's internal disk, outside the repository (the code refuses a path inside it, `app/research/snapshot.py`); disposable test captures go to `C:\BrandverseData\snapshot-trial`. *The backup:* **an external drive or a second local disk, never a cloud service**, because roughly 0.7 GB of third-party page bodies on someone else's servers is a different thing from a working corpus on the researcher's own machine, whatever the privacy settings. The copy tool (`scripts/backup_snapshot.py`, `app/research/snapshot_backup.py`) refuses, with no switch, a destination inside the repository, inside a cloud-synced folder (OneDrive, Dropbox, Google Drive, iCloud, Box, Nextcloud, pCloud, MEGA and others), overlapping the store, or on the same physical disk as the store, or one whose disk it cannot determine. It copies additively (bodies are immutable; an index file in the backup must be a prefix of the store's or the two have diverged and nothing is overwritten), then hashes every file on both sides and writes `BACKUP-VERIFIED.json` in the backup. Run it after every recording session that committed requests: `PYTHONPATH=. uv run python scripts/backup_snapshot.py --store C:/BrandverseData/evaluation-snapshot --to <drive>:/brandverse-backup`. **The real recording cannot start without a destination:** `scripts/record_session.py` refuses a run without `--backup-to` (the only exception is `--trial`, a disposable store), checks the destination before the first search and backs up after the session. **STATUS 2026-10-28: PARTIALLY MET (owner's choice).** The backup destination is **a folder on the same physical disk** as the store, `C:\BrandverseData\evaluation-snapshot-backup`: this laptop has one physical disk (an internal NVMe, disk 0) and the owner chose not to attach another. *What that protects against and what it does not:* a same-disk copy protects against accidental deletion or corruption of the store, and **not against disk failure. If that disk fails, the snapshot is unrecoverable and the evaluation's results become unreproducible, because the web state cannot be re-captured.** So the retention condition attached to the zero-retention exception is only partly met, and nothing in the thesis may describe the snapshot as backed up off-device. *How the override is kept deliberate:* the refusal of a same-disk destination is NOT removed. `scripts/backup_snapshot.py` and `scripts/record_session.py` accept it only behind `--allow-same-disk`, which prints that sentence and requires it typed back exactly (`--same-disk-confirmation` supplies it to a job with no keyboard; the flag is still required and the text must still match); anything else, including a closed stdin, refuses. Every use is appended to `backup-waivers.jsonl` in the store and the backup's `BACKUP-VERIFIED.json` carries `"same_disk": true` and the same warning, so a same-disk copy cannot be mistaken for an off-device one. The other refusals (inside the repository, a cloud-synced folder, overlapping the store, a disk it cannot identify) have no override. *To close the condition:* attach an external drive and run the same tool with `--to <drive>:/brandverse-backup`; no flag is then needed, and the certificate will say `"same_disk": false`.

---

## 7. Specialist agents

All seven share one contract:

```python
class Agent(Protocol):
    id: str
    name: str
    required_inputs: list[str]
    output_schema: type[BaseModel]       # Pydantic, strictly validated
    default_tier: Tier
    async def run(self, state: RunState, ctx: AgentContext) -> BaseModel: ...
```

| ID | Agent | Produces | Default tier | Phase |
|---|---|---|---|---|
| **A1** | Product & Brand Intelligence | Positioning, differentiators, claim inventory. *Brand voice vector: specified, NOT IMPLEMENTED (§8)* | Standard | 6 |
| **A2** | Market & Advertisement Intelligence | Competitor ads, category conventions, whitespace | Standard | 6 (live research); 9 (persistent ad repository) |
| **A3** | Customer Behaviour Intelligence | Personas, jobs-to-be-done, objections, channel affinity | Standard | 6 |
| **A4** | Sector & Evidence Intelligence | Sourced proof, evolving regulatory context. *Required disclaimers and prohibited phrasings are not A4's: they are rules in the sector constraint registry (§8.1).* | Standard; escalates to Strong only where `Rules.md` T4 or the high-risk rule requires it (§4.2) | 9 |
| **A5** | Growth, Pricing & Offer Intelligence | Offer architecture, price framing, incentive design | Standard | 9 |
| **A6** | Creative Campaign Intelligence | Copy, headlines, hooks, scripts, storyboards, poster prompts | Standard + Media | 6 |
| **A7** | Trust, Risk & Campaign Evaluation | Claim verification, risk flags, brand-safety score | Standard; escalates to Strong only where `Rules.md` T4 or the high-risk rule requires it (§4.2) | 6 |

**Adaptive selection.** A1, A6 and A7 always run — they are the floor (know the product, make the thing, check the thing). A2–A5 are selected by request type, sector risk and memory coverage. A run therefore uses **3 to 7 agents**, and the selection rationale is persisted for the evaluation.

**Failure policy.** An agent failure is recorded in `errors` and the run continues with a declared gap. One failing agent must never abort a campaign.

---

## 8. Validation engine

Three independent gates. Any `block` stops publication.

| Gate | Checks | Outcome |
|---|---|---|
| **Claim** | Every factual assertion maps to a `verified` claim or a scored source. **Registry:** a claim matching a `prohibited_phrase` rule for the brand's sector is blocked even if `verified` — a manufacturer stating something does not make it permissible to advertise. A claim matching a `required_disclaimer` rule's trigger must carry that disclaimer. | `pass` / `flag` / `block` |
| **Brand voice** | **Similarity half: specified, NOT IMPLEMENTED** (no brand voice vector is built, A1 does not produce one, and no similarity is computed; same treatment as the anti-patterns below and `Rules.md` T5; `docs/decision-log.md` 3.5). It would be the cosine distance between generated copy embedding and brand voice vector. **Registry half, which DOES run:** required disclaimer text must appear verbatim; any rewording of it for voice is a block. | Runs today: `block` on altered disclaimer. Not run: `pass` if above threshold |
| **Risk** | Restricted claims, regulated-sector language, superlatives without proof, 8 predatory marketing anti-patterns (**specified, not implemented** — no detector exists; `Rules.md` T5 is unmet; §8.3, `Phases.md` Phase 3). **Registry:** full copy scanned for every active `prohibited_phrase`; every applicable `required_disclaimer` must be present. | `pass` / `block` |

### 8.1 Sector constraint registry

The deterministic half of regulated-sector safety. It replaces A4 for required disclaimers and
prohibited phrasings (`Phases.md` §6.1; `Rules.md` T4). Table: `sector_constraints` (§9).

| Property | Rule |
|---|---|
| Content | Per sector and jurisdiction: `required_disclaimer` (text that must appear) and `prohibited_phrase` (wording that must not). Each row cites the regulation or guidance it comes from. |
| Authorship | Humans only. Rows are written by platform admins through a reviewed path; no agent or LLM output ever writes a row. An LLM may *suggest* a candidate to a human; the suggestion is not a rule until a human enters it. |
| Matching | Deterministic: case-insensitive phrase match or a stored regular expression. Never an LLM judgement. |
| Scope | Platform-wide reference data, not tenant data — the same rules apply to every organisation in a sector. Readable by all authenticated users; writable only by admins. |
| Fail closed | A brand whose sector is marked `regulated` but has no active registry rows **blocks the run**. Missing rules are never read as "no constraints". |
| Sector keys | `brands.sector` references a `sectors` table, so a misspelled sector cannot silently bypass the registry. |
| Change control | Rows are versioned by `effective_from` / `retired_at`, never edited in place (trigger); every change is written to `audit_log`. Binds the application roles, not the table owner (§9, stated limitation). |
| Provenance (0021, 2026-10-17) | Every sector states where its rules come from: `sectors.rules_provenance` is `authoritative` (cited from regulation) or `illustrative` (synthetic). Default `illustrative`, backend-settable only. A synthetic rule is marked by its source alone — `source_url` null and `source_note` exactly "Synthetic rule, not derived from any regulation. Illustrative only." — nothing citation-like; a cited rule needs a URL and a human author and may not use that sentence. A synthetic rule can only belong to an illustrative sector, and a sector with active synthetic rules cannot be marked authoritative (triggers). **Every report that names a sector prints its provenance** (`Sector.describe()`, the API's `Sector.rules_provenance`, the UI label), so an illustrative rule is never mistaken for a regulatory one. |

**What the research claims about the registry — and what it does not.** The claim is that the
mechanism enforces whatever rules it is given: deterministically, fail-closed, verbatim for
disclaimers. It is **not** that the rules shipped are legally correct. The one regulated sector,
health supplements, ships with **four synthetic rules** (0021: two prohibited phrasings, a phrase
and a regex; two required disclaimers, one on all output and one triggered by "protein"), written
to exercise every path of the mechanism — never derived from FSSAI, ASCI or any other source.
Substituting a real, cited rule set is a **deployment step, outside the research contribution**:
retire the synthetic rows, enter cited ones through the authoring path, then mark the sector
`authoritative` (the trigger refuses this while synthetic rules are active).

The anti-pattern blacklist (from AMAD-MS gap G6): false scarcity, fabricated social proof, undisclosed paid endorsement, vulnerability targeting, dark-pattern consent, unsubstantiated health claims, price anchoring on fictional prices, confirmshaming. **Status (2026-10-18): specified, not implemented.** No detector for any of the eight exists, none appears in the gates' outcome table, and `Rules.md` T5 is unmet until one does. Until then the only check is the human approver's (`docs/approval-rubric.md` S2.1; threat V3 in `docs/evaluation-plan.md`).

### 8.2 Product truth store and run admission — as built (Phase 3 chunk A, 2026-10-17)

**What the three claim types mean, as constraints a test asserts** (migration 0017;
`backend/tests/db/test_product_claims.py`). Stated at the database because members can write
`product_claims` through the REST API directly:

| Type | Database rule | Meaning |
|---|---|---|
| `verified` | `created_by = 'human'` (so `entered_by` is a user) **and** `evidence_url ~ '^https?://\S+$'` | A fact a person entered with a source a reader can open. No agent row is ever verified. |
| `deduced` | `confidence is not null` **and** (an evidence URL **or** a non-blank note) | An inference with its confidence and what it rests on. Shown as a deduction, never as fact (`Rules.md` P9). |
| `restricted` | a non-blank `evidence_note` (the reason) | Must never reach generated copy (`Rules.md` T2). May carry the URL that states it: a manufacturer saying it does not make it sayable. |

Who entered a claim, and who retired it and when, are written by the trigger from the JWT, never
from the request (§9, "Trust-deciding columns"). Claims are never edited or deleted: a wrong claim
is retired, once, with a reason, so a campaign that cited it keeps a true source trail.

**Memory eligibility (`Memory.md` §6.1, condition 2).** A claim may back a memory item only if it
is `verified`, or `deduced` with a *scored* source. Source scoring arrives in Phase 5, so until then
no deduced claim is eligible — the gate fails closed, it does not treat "no score" as a pass.

**Run admission (steps 2–3; `backend/app/core/admission.py`).** A run is admitted only if the
product has an active verified claim, the brand's sector is covered by the registry (no sector
blocks; a regulated sector with no active rules blocks — fail closed), and the brief asks for no
restricted claim of the product and uses no wording a registry rule for the sector prohibits.
Every failing check is reported together. **How it fails: blocked, never warned** (`Rules.md` T2):
the API answers `409` with every reason, nothing is queued, and an `audit_log` row
(`action = 'run.blocked'`, actor `service`/`run_admission`, the requesting user and the reasons in
`details`) is appended by the backend's own role. A failure to write that row is logged as an error
and the run stays blocked. Wired into the fake-run endpoint from Phase 3; Phase 6's
`POST /api/v1/runs` must insert the runs row first, call the same functions, and end a refused run
with status `blocked` (0015), so every gate-blocked run is counted per arm
(`backend/app/evaluation/run_outcomes.py`).

**Matching is deterministic and literal** (`backend/app/core/text_match.py`): case- and
punctuation-insensitive whole-word phrase match, or a stored regex; never an LLM judgement. **It
cannot catch a paraphrase of a restricted claim.** That gap is threat V2
(`docs/evaluation-plan.md`). `docs/approval-rubric.md` T1.3 ("in any form, including
paraphrase") is unchanged and correct: it tells the human approver what to look for, and a human
can catch a paraphrase. It is not a claim about what the code detects; until the classifier
(chunk C) is measured, the approver is what covers paraphrase.

### 8.3 Output gates and the authoring path — as built (Phase 3 chunk B, 2026-10-17)

**The gates** (`backend/app/core/gates.py`) judge generated copy against the product's truth and
the sector's active rules, deterministically:

| Gate | Checks | Findings |
|---|---|---|
| Claim | Each factual statement (an exact quote from the copy, with what it cites) is labelled from its citation, never by a model | resolves to a source (verified); `deduced_labelled` (flag); `unrepeated_quantity` (flag: the cited claim states a quantity the statement does not repeat — a resolved citation does not show entailment, `docs/evaluation-plan.md` V4; `backend/app/core/quantities.py`); `unsourced_claim`, `cites_unknown_claim`, `cites_retired_claim`, `cites_restricted_claim`, `deduced_unlabelled`, `statement_not_in_copy` (block) |
| Risk | The whole copy | `restricted_claim_in_copy`, `prohibited_phrase`, `missing_disclaimer`, superlatives in two tiers (Rules.md T3; a superlative passes only in a statement citing a verified claim whose own text states it): unambiguous ones unsupported → `unsupported_superlative` (block); context-dependent ones ("leading", "the only", "ultimate") unsupported → `context_superlative` (**flag** for the reviewer — raised for a person, neither silently permitted nor wrongly blocked), `registry_coverage`, `registry_rule_invalid`. **Not the eight anti-patterns (T5)**: no detector exists, so none is in the outcome table — T5 is unmet (`Phases.md` Phase 3) |
| Brand voice, registry half | Required disclaimers | `altered_disclaimer` — present but with case or punctuation changed, distinct from `missing_disclaimer`; `voice_scoring_text` strips disclaimer text before Phase 6's similarity, which is not built here |

`SEVERITY` is closed and immutable: every finding kind blocks except `deduced_labelled`,
`context_superlative` and `unrepeated_quantity`, which flag; an exception anywhere is a `gate_error` block. A blocked report
is appended to `audit_log` (`output.blocked`, actor `validation_engine`) and names the sector with
its provenance and the superlative list version (`config/superlatives/`: both tiers in one file
under one hash, so the thesis can state which word sat on which tier). **v1 was decided by the
project owner word by word on 2026-10-18, before any evaluation used it: 29 block, 11 flag**, with
"best" excepted before "before". Families ("most X", "highest X") are enumerated, never patterns.
Evidence and safety claims ("clinically proven", "doctor recommended", "100% safe", …) are kept
out on purpose: they belong to the claim gate, and a phrase in two gates would be counted twice.

**Matching contract** (`backend/app/core/text_match.py`, 2026-10-18): whole words, case- and
punctuation-insensitive; each gap between a phrase's words may be a space, a hyphen or dash, or
nothing ("market leading" = "market-leading" = "marketleading"); "#1", "Nr. 1", "No.1" read as
"no 1"; declared exceptions honoured. It applies to every phrase match — superlatives, the
product's restricted claims and registry phrase rules — not to required disclaimers, which use the
verbatim rule.

**The authoring path** (`backend/scripts/apply_sector_constraints.py`, `config/sector_constraints/`):
reviewed YAML files, dry run by default, committed files only (the commit recorded in every audit
row), a named human author, append and retire only — an active rule missing from its file stops the
run — cited rules only, parameterised inserts, every change in `audit_log`.

**Write-back is staged** (`backend/app/core/budgeted_run.py`): steps append memory writes to an
in-process stage; it is committed in the transaction that writes the terminal status, only for a
completed run, and discarded otherwise — so no write reaches the undeletable `memory_items` before
the attempt's primacy is known (`docs/evaluation-plan.md` §2).

**The claim classifier** (Phase 3 chunk C, 2026-10-18; `backend/app/core/claim_classifier.py`,
prompt `claim_extract@v1`): a model extracts every factual statement in the copy as an exact
quote and names the listed claim it rests on, or none. It never labels anything — the claim gate
computes the label from the cited claim's stored type — and every quote is checked against the
copy. The claims a model sees (`truth_context`, also the view Phase 6's copy writer will get) are
active verified and deduced only: **a restricted claim is never shown to a model** (Rules.md T2,
input side). Regulated-sector output is classified on the strong tier (T4); with the strong tier
off, the copy is blocked, not downgraded. Any model failure blocks the copy (`gate_error`).
`validate_output` appends every blocked report to `audit_log`. Proven with a mocked model only:
how well a real model extracts — and in particular whether it cites a verified claim for a
paraphrase of a restricted one — is **not measured** (threat V2).

**What Phase 3 cannot show without Phase 6:** there is no generator yet, so no real output has
passed through the gates. Every output-side criterion rests on hand-written sample copy and
scripted model replies, and stays provisional in `Phases.md` until real generated output does.

---

## 9. Data model

**`docs/erd.md` is canonical** — it records why each column and constraint exists (issues
E1–E13) and the role matrix. This section must match it; change both in the same commit. The DDL
is `supabase/migrations/`, listed with the commit that added each file at the end of this section;
the files are not copied here.

**Tenant consistency.** Every tenant table carries its own `org_id`. A child's `org_id` is forced
to equal its parent's by a composite foreign key `(parent_id, org_id) → parent (id, org_id)`, so a
row can never point across tenants. Composite `on delete set null (col)` requires
**PostgreSQL 15+** (`docs/erd.md`: confirm before the first migration).

**Role-aware RLS.** Every tenant policy checks the row's *own* `org_id` against `org_members`,
keyed on `auth.uid()`, always written `(select auth.uid())` so Postgres evaluates it once per
statement rather than once per row. Read policies use `org_id in (select app.member_org_ids())` —
the orgs where the caller holds any unrevoked role, likewise evaluated once per statement. Write policies that need a specific
role call `app.has_role(org_id, roles)`. Both are stable `security definer` functions. Policies
never walk parent tables; the membership lookup is the one lookup they make. Writes the backend
performs (`llm_calls`, `memory_items` inserts, campaign status and approval, approval decisions,
`audit_log`) use the service role and are constrained by keys, checks and triggers rather than
by RLS.

**No organisation in the JWT (E12).** A user may belong to several organisations — the agency
persona (`PRD.md` §3) and any consultant across client orgs — so the JWT carries no `org_id`
claim and **no Supabase custom access token hook is built**. RLS admits a user to every org they
are a member of; which org a request is *for* is an explicit parameter on the API (`org_id` in
the path or body, checked against the caller's memberships), and every tenant query still filters
on it (`Rules.md` P3). The selected org in the UI is a convenience, not a security boundary.

**Approval (Rules.md T6).** `campaigns.approved_by` must be a member of the *same* organisation
holding the `approver` role — enforced by a foreign key on `(org_id, approved_by, 'approver')` —
and that role must be unrevoked at the time of approval (trigger). An approved campaign must
name its approver.

**Approval decisions (E13).** Every decision the approver makes — approve, revise, reject or
undecided — is a row in `approvals` (`docs/approval-rubric.md` §5): campaign, org, approver,
outcome, failed gate, reason, seconds spent, arm inference and its note, decision time. The
approver is constrained exactly as `campaigns.approved_by` is (role FK + active-approver trigger);
a reason is required on anything but `approve`; direct `update` and `delete` are revoked from
every application role, so a re-score after a rubric amendment is a new row (limit: the table
owner — see the stated limitation under "Audit log" below). `campaigns.approved_by` stays the operational
approval state; `campaigns.quality_scores` holds only the blind raters' scores and never the
approver's decision. Calibration decisions (`docs/approval-rubric.md` §6) are rows here too, made
in a practice organisation where the second scorer holds `approver`, and flagged
`is_calibration` (`kind = 'calibration'`; migration 0032 added the `kind` column: evaluation,
calibration or tuning, `is_calibration` true exactly when the kind is calibration). The tuning
organisation that measures the strong calls a run takes is a practice organisation too, and its
approvals are `kind = 'tuning'`: reported separately and never counted in the >= 8 of 10 calibration
figure. They are never deleted (within the limits stated under "Audit log" below); the evaluation harness excludes them by that flag
(`backend/app/evaluation/approvals.py`), as it excludes seed memory (`Memory.md` §7.1) — never by
the practice org's id, which changes on a reseed. **The practice organisation is a row in
`organisations`, not a second Supabase project**, so it does not use one of the free tier's two
active projects (§11). The practice org is itself marked by a flag,
`organisations.is_practice` (backend-set; owners cannot update it), and a trigger rejects any
approval in a practice org that is not calibration or tuning (and any tuning approval outside one),
so an unmarked practice row cannot exist. The harness additionally excludes practice orgs, so it could not leak even if the trigger
were bypassed.

**Trust-deciding columns — the general rule (adopted 2026-10-17).** *Any column that decides a
trust level or a reported result is derived from the authenticated identity or by the server,
never supplied by the caller.* The API is not the boundary: members reach every table the RLS
policies open to them through Supabase's REST API directly, with whatever column values they
choose, so a check that lives only in our API is decorative. The rule has come up three times,
each time with the same fix:

| Instance | Caller-supplied value that would have decided trust | Derived instead from |
|---|---|---|
| E12 — the organisation in the JWT | an `org_id` claim chose which tenant's rows a user saw | `org_members`, keyed on `auth.uid()` |
| The run's organisation (Phase 1, B2) | a fake run's org taken from the request | the `run.queued` event the API writes after checking membership |
| `product_claims` provenance (0017) | `created_by = 'human'` made a claim eligible to be `verified` | `auth.uid()`, in a trigger: `created_by`, `entered_by`, `created_at`, `retired_by`, `retired_at` are overwritten for the API roles; the backend may not write `'human'` at all |

Applied in the same change to the other places it held: **`runs`** (0016) — an owner or editor may
insert a run, but its status, counts, cost and timestamps are forced to the server's initial
values, so a run cannot arrive already `blocked`, `completed` or costed and be counted in Phase 10;
**`brands.sector`** (0019) — the sector decides which registry rules bind a brand, but only the
brand's owner knows it, so it cannot be derived; the caller supplies it and every set or change is
written to `audit_log` by a security-definer trigger, with the actor read from the JWT.

Instances left open in Phase 3 (scope, `Rules.md` §1.3), and their state:
- ~~`memory_items.revoked_at` is supplied by the revoking user~~ — **closed by 0023 (Phase 4
  chunk A, 2026-10-18)**: a trigger sets `revoked_at = now()` and, for a signed-in user,
  `revoked_by = auth.uid()`; revocation is one-way and recorded once.
- ~~`memory_items.claim_id` is `on delete set null`~~ — **closed by 0023**: the foreign key is now
  `no action`, so a product whose claims back a memory item cannot be deleted.
- `runs.arm` is chosen by whoever inserts the run — open; closed by the experiment-membership
  design (below), which forces it with the other experiment markers (Phase 10).

A new table or column is checked against this rule when it is added: if its value changes what
the system trusts or reports, it is derived, or its setting is audited with a derived actor.

**Experiment membership — designed 2026-10-17, approved, not built (Phase 10).** The evaluation
reads built so far take a list of organisation ids and subtract the `is_practice` / `is_test`
flags, then scan every run in those organisations: a stray manual run, a re-run or a debugging run
inside an evaluation organisation would be counted, and the organisation list is a set of
remembered ids. Membership becomes **opt-in**, so that forgetting a marker excludes data instead of
including it:

| Element | Design |
|---|---|
| `experiments` | One row per experiment: name, the frozen definition (arms, request set and its file hash, prompt versions lock hash, model registry hash, approver, attempt rule as pre-registered in `docs/evaluation-plan.md` §2), created by the harness role. **Immutable once any run references it**: a trigger refuses update and delete of an experiment row while a `runs` row points at it, so its definition cannot change mid-evaluation and runs cannot be silently re-pointed — the append-only reasoning of `approvals`. |
| `runs.experiment_id`, `runs.arm`, `runs.request_ref`, `runs.attempt` | **Set together by the harness's own database role, or not at all** (a CHECK: all four null, or all four non-null). `arm` becomes nullable for this — null means "not an experiment run"; today it is `not null default 'proposed'`, which would label every stray run as Proposed. A run inserted by an API role gets all four forced to null by the 0016 trigger's successor, as status already is: a user can neither enter a run into the experiment nor relabel its arm, which would corrupt the comparison more quietly than an extra run. No API role can update them (no update policy on `runs`, 0005); the harness role cannot change them after insert either (trigger: the four are written once). |
| Uniqueness and the primary attempt | `unique (experiment_id, request_ref, arm, attempt)`; `attempt` starts at 1 and is assigned by the harness in start order. Re-runs are explicit rows, never replacements. `runs.infrastructure_failure` (null, or one of `rate_limited`, `network_error`, `process_crash`, `quota_exhausted`) is set by the harness role from the exception that ended the attempt, never by a person, and written once. The primary result is pre-registered (`docs/evaluation-plan.md` §2, fixed 2026-10-17): the first attempt that terminated without infrastructure failure — a `blocked`, `partial` or poor result is a result. Only the primary attempt may write back to memory. |
| Second defence | A marked run in an `is_test` or `is_practice` organisation is refused (trigger), and every read keeps both exclusion filters. |
| Reads | Every evaluation read (`backend/app/evaluation/`) selects by `experiment_id`, never by an organisation list; the structural test that every `*_SQL` read carries the exclusion filters is extended to require the experiment filter. |

**Audit log.** Append-only **for the application roles only**: `update`, `delete` and `truncate`
are revoked from `anon`, `authenticated` and `service_role`, and a trigger rejects them.

> ### Stated limitation — what "append-only" and "never deleted" mean on managed Supabase
> These protections bind the **application roles** (`anon`, `authenticated`, `service_role`),
> which are all the API and backend use. They do **not** bind the table owner. On Supabase every
> table is owned by `postgres` — the role the dashboard SQL editor uses, and the role migrations
> run as — and `postgres` can `alter table audit_log disable trigger …` and then update or delete
> rows (verified on the project 2026-10-14, in a rolled-back transaction). The trigger stops an
> owner's *accident*, not deliberate tampering. Supabase gives this project no role above
> `postgres`, so **no in-database protection against the owner is possible**: whatever `postgres`
> installs, `postgres` can remove.
>
> State on the project after migration 0011 (checked 2026-10-14, 39 of the 40 checks in
> `backend/tests/db/test_table_posture.py` — the table delete/truncate checks; see "What a posture
> count covers" in §11 — matching):
>
> | Table | Claim | Holds against the application roles | Holds against `postgres` |
> |---|---|---|---|
> | `audit_log` | append-only | Yes (grants revoked; trigger also blocks `truncate`) | No |
> | `approvals` | append-only | Yes: direct `update`/`delete`/`truncate` revoked, and no application role can delete the `runs` or `organisations` rows that would cascade into it (0010) | No |
> | `memory_items` | never hard-deleted (`Memory.md` §6.4) | Yes: no direct delete or truncate (0010), and a brand that has memory items cannot be deleted (0011) | No |
> | `org_members` | roles revoked, never deleted | Yes (0010) | No |
> | `sector_constraints` | never edited in place or deleted | Yes: `update`/`delete` blocked by trigger, `delete`/`truncate` revoked (0011) | No |
> | `llm_calls`, `runs` | raw logs, retained (`Rules.md` A1) | Yes (0010, 0011) | No |
> | `product_claims` | never edited or deleted; retired once, by a signed-in user (added 2026-10-17) | Yes: trigger allows only retirement, `delete` revoked (0017); deleting a product with no runs still cascades | No |
> | `runs.status` | set by the backend only (added 2026-10-17) | Yes: no update policy (0005), user inserts forced to `queued` (0016) | No |
>
> **No application role holds `TRUNCATE` on any table** (0011); `TRUNCATE` ignores row-level
> security, and Supabase's default privileges grant it on every new table, so a new table must
> revoke it. The class is closed by a test, not by vigilance: `test_table_posture.py` states the
> expected effective `delete` and `truncate` of **every** table for `anon`, `authenticated` and
> `service_role`, and fails on any table not listed (merge-blocking, `Rules.md` §6).
>
> **Deliberate consequence of 0011 — accepted 2026-10-14.** `memory_items.brand_id` is now
> `on delete no action`, so **an organisation owner can no longer delete a brand once it has
> memory items**, as they already cannot delete a product once it has runs. This is a deliberate
> trade of convenience for evidence integrity, not an oversight: deleting a brand would otherwise
> hard-delete the memory the evaluation measures. Deleting the whole organisation, by the manual
> `postgres` procedure below, still removes everything.

> **Decisions on hardening (2026-10-14):**
> 1. **Revoking application-role deletes — done, as a correctness fix, not hardening:**
>    migrations 0010 and 0011. The application role deleting rows the design keeps was a violation of the
>    documented design (`Memory.md` §6.4, approvals' append-only property), not a platform limit.
> 2. **Hash chain — approved in principle, deferred, scoped to `approvals` and `audit_log`.** A
>    before-insert trigger stores `sha256(previous hash ‖ row)` (`pgcrypto` `digest()` is
>    available), inserts serialised by an advisory lock; the head hash is anchored outside the
>    database, committed to git with the weekly `pg_dump`. **Built and verified before
>    calibration begins** (`Phases.md` Phase 6 chunk E, with the approval API; moved from Phase 10 on 2026-10-31,
>    because approvals are written in earnest from chunk E). Its value is evidential: `Rules.md` A1 requires
>    every reported number to trace to a raw log, and the chain is how the project shows that
>    approvals and audit events were not edited after the fact. It is **detection, not
>    prevention**, and is claimed as nothing more.
> 3. **Diffing successive weekly dumps — declined** as redundant with the hash chain: the chain
>    detects any altered or deleted row, including rows written between two dumps, which dump
>    diffing cannot see.
> 4. *Not available:* transferring ownership to a role `postgres` cannot use (PostgreSQL requires
>    the current owner to be able to `SET ROLE` to the new owner — denied on the project), and an
>    event trigger blocking DDL (allowed, but owned by `postgres`, which can drop it; it only adds
>    a step).
>
> **Stale comments in migrations.** Migrations 0002 (`sector_constraints rows are retired, never
> deleted`) and 0003 (`Revoked, never deleted`) carry comments written before this block. They
> state a guarantee that does not hold against the table owner, and they **cannot be edited** under
> the `Rules.md` §3.3 trigger. A reader finding them should read this section instead.

**Deleting an organisation — manual procedure.** Since 0010 no application role can delete an
organisation; it is a deliberate operation by `postgres`, the table owner:

1. **Never while its runs, campaigns or approvals are evaluation evidence** (`Rules.md` A1): the
   cascade removes them. Archive first, or do not delete.
2. Take a `pg_dump` of the project and keep it.
3. Append an `audit_log` row recording who is deleting which organisation, and why
   (`actor_type = 'user'`, `action = 'delete_organisation'`).
4. In the SQL editor (or `psql` as `postgres` through the session pooler), in one transaction:
   `delete from organisations where id = '<org id>';` — the foreign keys cascade to its members,
   brands, products, claims, runs, LLM calls, memory, campaigns and approvals. `audit_log` rows are
   kept: they carry no foreign key.
5. Confirm the expected rows are gone, then commit. A DPDP erasure request follows the separate
   procedure in `PRD.md` (pending legal review), not this one.

**Organisation budget and rate limits.** Checked alongside the per-run cap (`PRD.md` §9), never
instead of it:

| Limit | Column | Enforced |
|---|---|---|
| Monthly spend | `organisations.monthly_budget_cap_usd` | Pre-flight, before every LLM call: the estimated cost must fit within **both** the run's remaining budget and the organisation's remaining month-to-date budget (`sum(llm_calls.cost_usd)` for the org in the current UTC calendar month). A breach yields `budget_exhausted`, as for the run cap. **Built 2026-10-17** in the ledger's admission (`app/llm/ledger.py`, §4.4); not enforced before that date. |
| Run starts | `organisations.rate_limit_runs_per_hour` | At `POST /api/v1/runs`, Redis counter per org; over the limit → `429`. |
| API requests | `organisations.rate_limit_requests_per_minute` | At the API gateway, Redis counter per org; over the limit → `429`. |

The column defaults (50.00 USD, 10 runs/hour, 60 requests/minute) are **placeholders, not derived
values**; set them per organisation and report any values used in evaluation.

**Migrations.** The DDL is the migration files themselves; this section does not copy them (keeping
a copy in step needed a syncing script — removed 2026-10-18). Each row gives the file and the commit that added it; "Changed" is set only where a
file was edited after it was added, which `Rules.md` §3.3 allows only before a migration first
reaches the project. A test (`backend/tests/test_schema_doc_sync.py`) fails if a migration file
is missing from this table, listed twice, out of order, or listed but absent.

| Migration | Added | Changed | What it does |
|---|---|---|---|
| `supabase/migrations/0001_extensions.sql` | `cd53e98` | `c67416e` | `vector`, `pg_trgm`, the `app` helper schema |
| `supabase/migrations/0002_sectors_and_registry.sql` | `cd53e98` | | Sectors and the versioned sector-constraint registry (§8.1) |
| `supabase/migrations/0003_tenancy_and_rbac.sql` | `cd53e98` | `c67416e` | Organisations, membership roles, `app.member_org_ids()`, `app.has_role()` |
| `supabase/migrations/0004_product_truth.sql` | `cd53e98` | `c67416e` | Brands, products, the product truth store |
| `supabase/migrations/0005_runs_and_llm_calls.sql` | `cd53e98` | `c67416e` | Runs and the per-call LLM log |
| `supabase/migrations/0006_memory_items.sql` | `cd53e98` | `a5578ce` | Marketing memory, HNSW and GIN indexes (`Memory.md`) |
| `supabase/migrations/0007_campaigns.sql` | `cd53e98` | `c67416e` | Campaigns and the approval constraint (T6) |
| `supabase/migrations/0008_audit_log.sql` | `cd53e98` | | Append-only audit log |
| `supabase/migrations/0009_approvals.sql` | `c67416e` | `7266cec` | Approval decisions (`docs/approval-rubric.md` §5) |
| `supabase/migrations/0010_revoke_app_role_deletes.sql` | `823951e` | | Application roles cannot delete never-deleted rows |
| `supabase/migrations/0011_close_remaining_delete_paths.sql` | `b0d7e37` | | Completes 0010: the remaining delete and truncate paths |
| `supabase/migrations/0012_create_organisation.sql` | `f8cb85f` | | `app.create_organisation`: a signed-in user creates an org and owns it |
| `supabase/migrations/0013_llm_call_waits_and_outcome.sql` | `d8905fb` | | `llm_calls` records rate-limit waits and each call's outcome |
| `supabase/migrations/0014_llm_call_prompt_version.sql` | `454596f` | | `llm_calls` records the prompt template and version |
| `supabase/migrations/0015_runs_status_check.sql` | `9706e48` | | The run statuses, as a CHECK |
| `supabase/migrations/0016_runs_initial_state_from_server.sql` | `9706e48` | | A user-inserted run starts in the server's initial state |
| `supabase/migrations/0017_product_claims_truth.sql` | `9706e48` | | Claim definitions as constraints; provenance derived by the server |
| `supabase/migrations/0018_seed_sectors.sql` | `9706e48` | | The nine sector keys |
| `supabase/migrations/0019_audit_brand_sector.sql` | `9706e48` | | Every brand sector change audited |
| `supabase/migrations/0020_organisations_is_test.sql` | `b694beb` | | Test organisations flagged; evaluation reads exclude them |
| `supabase/migrations/0021_sector_rules_provenance.sql` | `fb5f2cf` | | Rule provenance per sector; the synthetic regulated-sector rules |
| `supabase/migrations/0022_match_memory.sql` | `af4dd3a` | `771eba0` | `app.match_memory`, hybrid retrieval fused by RRF (`Memory.md` §4.2) |
| `supabase/migrations/0023_memory_trust.sql` | `af4dd3a` | | Revocation recorded by the server and one-way; claim-backed memory keeps its claim |
| `supabase/migrations/0024_memory_decay_revocation.sql` | `bd8be17` | | A revocation by decay recorded as the system's act: `revoked_by` null iff a constrained decay record (`Memory.md` §6.4) |
| `supabase/migrations/0025_memory_confidence_required.sql` | `3c3c869` | | `memory_items.confidence` NOT NULL, no default: no item can be exempt from decay (`Memory.md` §6.3) |
| `supabase/migrations/0026_memory_confidence_bounds.sql` | `219d5c7` | | Confidence within [0, 1]; a live item never below the revocation threshold (`Memory.md` §6.3) |
| `supabase/migrations/0027_memory_decay_record_nonnegative.sql` | `219d5c7` | | The decay record pattern drops the negative confidence (`Memory.md` §6.4) |
| `supabase/migrations/0028_source_evidence.sql` | `dc96c3d` | | `sources` and `memory_item_sources`: append-only, backend-written, tenant-scoped evidence; `memory_items.source_score` derived as the maximum of an item's rows (`Memory.md` §3.1). Applied live 2026-10-25 |
| `supabase/migrations/0029_memory_items_revoke_anon_writes.sql` | `e9ca954` | | `anon` loses table-level INSERT and UPDATE on `memory_items` (held since 0006, `source_score` included): the exemption made impossible, not defended in depth. Applied live 2026-10-26 |
| `supabase/migrations/0030_memory_items_revoke_authenticated_insert.sql` | `f2401cb` | | `authenticated` loses table-level INSERT on `memory_items` (held since 0006, `source_score` included; blocked only by the absence of an RLS INSERT policy): same class as 0029. Applied live 2026-10-26 |
| `supabase/migrations/0031_match_memory_source_score.sql` | `91b7cc3` | | `app.match_memory` returns `memory_items.source_score` (0028's derived maximum), so `E` can enter the M-score; dropped and created, since the returned columns change, with the 0022 body and grants otherwise unchanged (`Memory.md` §3.1). Applied live 2026-10-26 |
| `supabase/migrations/0032_approvals_kind.sql` | `1a79431` | | `approvals.kind`: evaluation, calibration or tuning, with `is_calibration` true exactly when the kind is calibration. A practice organisation takes calibration OR tuning approvals (0009 took calibration only) and tuning exists nowhere else, so the tuning organisation that measures the strong calls a run takes cannot land in the >= 8 of 10 calibration record (`docs/approval-rubric.md` §6). Applied live 2026-10-30 14:37 UTC; `migration list` identical through 0032; live posture 120 of 120 |
| `supabase/migrations/0033_run_status_awaiting_approval.sql` | `8fc1d3a` | | `runs_status_check` (0015) replaced to add `awaiting_approval`, the non-delivered status of a run parked at the human-approval interrupt (`budgeted_run.suspend_run`; §4.4). Applied live 2026-10-30 14:39 UTC; `migration list` identical through 0033; live posture 120 of 120 |
| `supabase/migrations/0034_graph_checkpoints.sql` | `8fc1d3a` | | The LangGraph checkpointer's four tables in the private schema `graph_checkpoints`: the library's own DDL (versions 0 to 9, compared with it by a test), RLS on, every API role revoked, so a run's saved state is not reachable through the REST API; the library's run-time `setup()` is never called (`app/orchestrator/checkpoint.py`). Approved by the owner 2026-10-29; applied live 2026-10-30 14:40 UTC; `migration list` identical through 0034; the dry run checked inside its transaction that all four tables have RLS on and no API role holds a grant or schema usage; live posture 120 of 120 |
| `supabase/migrations/0035_call_executions_and_run_gaps.sql` | `7d7dfb5` | | `llm_calls.step`, `revision_round`, `execution_id` (all set or all null) so a step re-run from a checkpoint is told from a revision round and from the gateway's repair call; the attempt is derived (`app/evaluation/llm_attempts.py`), never a counter. `runs.declared_gaps` (jsonb array, written by the backend with the terminal status) so a run that completed with a failed agent is told from a whole one; 0016's insert trigger replaced to force it empty for API roles. Applied live 2026-10-30 14:41 UTC; `migration list` identical through 0035; live posture 129 of 129 |
| `supabase/migrations/0036_run_waits.sql` | `c502648` | | `run_waits`: one row per wait for a person (opened when a run parks, closed when the decision arrives or the run ends), backend-only writes, at most one open per run, members read their organisation's. `end_run` derives `runs.latency_ms` as wall time minus the waits (`app/evaluation/latency.py`). Approved for the apply queue 2026-10-29; applied live 2026-10-30 14:41 UTC; `migration list` identical through 0036; live posture 132 of 132 |
| `supabase/migrations/0037_memory_item_personas.sql` | `18da971` | | `memory_item_personas`: one row per (item, run, persona), the summary A3 proposed, its embedding and the encoder model and version, for the M-score's customer match `C` (taken at retrieval by `app/memory/recall.py`, the maximum over persona pairs of the same encoder). Backend-written with the write-back additions, append-only (update, delete and truncate trapped), tenant-scoped, members read. Dry run recorded in `supabase/dry-runs/`. Applied live 2026-10-30 15:45 UTC; `migration list` identical through 0037; live posture 136 of 136 |
| `supabase/migrations/0038_runs_brief_check.sql` | `94f0c2e` | | `runs.brief_check` (jsonb object or null): the brief check (`app/core/brief_check.py`, threat V11: which property assertions in the brief no listed claim backs, FLAGGED AND RECORDED, never blocked) kept with the run, written by the backend with the terminal status from the run's own state like `declared_gaps` (0035); `app.runs_initial_state()` replaced to force it null for an API role. For an evaluation run it is the request's precomputed record, so the arms of a request carry the same value. Dry run recorded in `supabase/dry-runs/`. Applied live 2026-10-31 04:15 UTC; `migration list` identical through 0038; live posture 136 of 136 |
| `supabase/migrations/0039_brand_domains.sql` | `04ed865` | | `brands.domains` (text[], at most ten bare lowercase hostnames, no `www.`, shape checked): the brand's own sites, so a page can be called first-party (threat V6, `app/core/first_party.py`). Empty means none registered, which the code reads as unknown and never as independent. A trust-deciding column only the owner can know, so the caller supplies it and every set or change is audited (`brand.domains_set`) by a security-definer trigger owned by `app_audit_writer`, exactly as `brands.sector` (0019); the writer's one insert policy now admits those two actions. Dry run recorded in `supabase/dry-runs/`. Applied live 2026-10-31 12:43 UTC; `migration list` identical through 0039; live posture 137 of 137 |
| `supabase/migrations/0040_evidence_independence.sql` | `d60634e` | | Independence kept with a memory item's evidence (threat V6): `memory_item_sources.first_party` (true, false, or NULL for unknown; written with the append-only source row, so never revised) and the derived `memory_items.evidence_first_party_only` (true when it has sources and all are first-party; false when any is not the brand's own; NULL otherwise: unknown is never independent), maintained by an after-insert trigger and guarded like `source_score` (0028). `app.match_memory` returns the flag so a reused item keeps its provenance. Not an M-score input: authority and independence stay separate. `commit_memory` now records evidence sources (2026-10-31); what proposes the facts is not built (V13). Dry run recorded in `supabase/dry-runs/`. Applied live 2026-10-31 13:04 UTC; `migration list` identical through 0040; live posture 139 of 139 |
| `supabase/migrations/0041_one_decision_per_round.sql` | `4798108` | `5fae67b` | `campaigns.revision_round`, one campaign per run (`unique (run_id)`), `approvals.revision_round` and a unique index on (campaign, round) for EVALUATION decisions other than `undecided` (calibration and tuning rows are append-only: two scorers, and a re-score is a new row, rubric section 6): a decision is written once however often it is submitted (Phase 6 chunk E). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0042_hash_chain.sql` | `4798108` | | Hash chain on `approvals` and `audit_log`: `chain_seq`, `prev_hash`, `row_hash` stamped by the security definer trigger `app.chain_stamp` under an advisory lock, and `app.chain_verify(table)` (service role only) recomputing every hash and link. Detection, not prevention; rows before the migration are not chained and are counted (`scripts/chain_head.py` prints the heads to anchor). Moved into chunk E from Phase 10 (owner, 2026-10-31). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0043_campaigns_approvals_revoke_api_writes.sql` | `5fae67b` | | `anon` and `authenticated` lose table-level INSERT and UPDATE on `campaigns` and INSERT on `approvals`, held since 0007 and 0009 and blocked only by row-level security: same class as 0029 and 0030, the exemption made impossible rather than defended in depth (owner, 2026-11-01). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0044_runs_timings.sql` | `4352202` | | `runs.timings` (jsonb object or null), written by the backend with the terminal status from the run's state like `declared_gaps` (0035) and `brief_check` (0038): `search_ms`, `research_other_ms`, `encoder_recall_ms`, `encoder_writeback_ms`, so a run's latency is recorded in parts (model latency and waits are derived from `llm_calls` and `run_waits`) with a signed residual computed by `app/evaluation/latency.py`; `app.runs_initial_state()` replaced to force it null for an API role (owner, 2026-11-01). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0045_llm_calls_orphaned.sql` | `1549772` | | `llm_calls.outcome` gains the terminal state `orphaned`: the recovery sweep moves the `pending` rows a dead worker left to it when a worker starts. SPEND versus WORK (`app/evaluation/llm_attempts.py`): an orphaned call counts toward spend (quota, call caps, cost) and never toward work (the per-campaign figure ARR is computed from), so a crash cannot inflate it (owner, 2026-11-01). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0046_runs_failure.sql` | `6169c7b` | | `runs.failure` (jsonb object or null): why a run ended `failed`, when the backend knows (`kind`, `step`, `step_name`, `after_s`, `infrastructure_failure`, `message`). A job that reaches its own deadline, just inside ARQ's, ends its run `failed` with `kind = job_timeout` instead of leaving it `queued` with no error (stage-2 interim, 2026-11-04); any other unexpected failure records its exception and step. `infrastructure_failure` is one of the four kinds fixed on 2026-10-17 (a job timeout is `process_crash`; no fifth kind). Not `declared_gaps`: that is failed agents and `run_outcomes` counts them. `app.runs_initial_state()` replaced to force it null for an API role (owner, 2026-11-04). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0047_llm_calls_provider_unavailable.sql` | `7e2faad` | | `llm_calls.outcome` gains `provider_unavailable`: a call the provider answered with a 5xx (503 "high demand", 500, 502, 504). The gateway retries it twice on NEW rows after a backoff, and three consecutive such answers in one run abort the run. SPEND versus WORK (`app/evaluation/llm_attempts.py`), as for `orphaned` (0045): a `provider_unavailable` row uses the quota and the run's call cap and is excluded from work, so a retry cannot inflate ARR; outage windows are derived from these rows (`app/evaluation/outages.py`). Backs the fifth infrastructure-failure kind of the attempt-rule amendment of 2026-11-05 (owner). Dry run recorded in `supabase/dry-runs/` |
| `supabase/migrations/0048_runs_record_and_supersession.sql` | `feb4a6e` | | `runs.pages_fetched`, `runs.pages_served` (the LR fetch component), `runs.facts` (jsonb: the research report, the memory read, why each agent ran, the final revision round, the findings) and `runs.supersedes_run_id` (the infrastructure-failed run this one re-ran; unique, same organisation, derived by the backend at insert). Written when a run parks and again when it ends, so none lives only in the LangGraph checkpoint (owner, 2026-11-07; decision-log 2.52). `app.runs_initial_state()` replaced to force all four null for an API role. Dry run recorded in `supabase/dry-runs/`. **Applied live 2026-11-07**; `migration list` identical through 0048; live posture 141 of 141 |
| `supabase/migrations/0049_llm_calls_how_a_call_ended.sql` | `798b8d7` | | `llm_calls` records how each call ended (AMENDMENT 7, owner, 2026-11-29): `finish_reason` (as LiteLLM normalises it; a `length` row is reported as truncated by arm, agent and prompt), `reasoning_tokens` (as the provider reports them) and `error_text` (redacted of API keys and `key=` parameters by the gateway, at most 1000 characters, bounded in the database too), all nullable and not back-filled. `llm_calls.outcome` gains `client_timeout`: the gateway's own HTTP timeout ended the call, never read as `network_error`; it counts toward SPEND and WORK as `error` does. Exercise in `supabase/dry-runs/exercise_0049.py`. **Applied to `brandverse_evaluation` (bv-pgtest) 2026-11-29** (records in `evaluation/generation/migration_0049_20261129/`); not applied to the live project |
| `supabase/migrations/0050_llm_calls_partial.sql` | `1de3804` | | `llm_calls.partial` (jsonb, nullable, not back-filled): what a streamed call CUT OFF by the whole-call deadline, a stream broken mid-answer or the cap had produced (owner, 2026-11-30): chunks, answer and reasoning characters (exact), LiteLLM token estimates per channel, and the last 500 characters of each channel, redacted by the gateway with whitespace kept (`app/llm/streaming.py`). Gemini's reasoning channel carries thought summaries, not the raw reasoning, and the record says so. Bounded in the database: an object, at most 4096 bytes, each tail at most 500 characters. Exercise in `supabase/dry-runs/exercise_0050.py`. **Applied to `brandverse_evaluation` (bv-pgtest) 2026-11-30** (records in `evaluation/generation/migration_0050_20261130/`); not applied to the live project |
A new migration adds its row here in the same commit, by direct edit.

---

## 10. API surface

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/runs` | Start a campaign run → `202` + `run_id` |
| `GET` | `/api/v1/runs/{id}` | Status, current step, budget consumed |
| `GET` | `/api/v1/runs/{id}/stream` | SSE step-by-step progress for the live pipeline UI. Signed-in members of the run's organisation only (`404` otherwise; §11, Authentication) |
| `POST` | `/api/v1/runs/fake` | Phase 1: start a fake 15-step run (no LLM, no pipeline) → `202` + `run_id`; never mounted in production. From Phase 3 it names a `product_id` and may carry a `brief`, and is admitted first (§8.2): refused → `409` with every reason, audit-logged |
| `GET` | `/health`, `/health/ready` | Liveness (no dependencies); readiness (Redis and database, `503` if either fails) |
| `POST` | `/api/v1/runs/{id}/approve` | Record the approver's decision (once per round: approving twice writes one `approvals` row, 0041) and resume the interrupted graph through a worker job whose id is fixed by (run, round) |
| `POST` | `/api/v1/runs/{id}/revise` | Request a regeneration round (bounded by `max_revision_rounds`, 2); needs the `approver` role and a reason; recorded once per round |
| `POST` | `/api/v1/runs/{id}/reject` | Reject the campaign (reason required): the run ends `completed` with a rejected campaign and corrections only |
| `POST` | `/api/v1/runs/{id}/edit-out` | The reviewer removes exact words from the copy and the gates re-run; the approver never rewrites text |
| `GET` | `/api/v1/runs/{id}/campaign` | The copy and its gate findings for the approver. A7's advisory is stored (`validation["advisory"]`) and never returned |
| `GET` | `/api/v1/campaigns/{id}` | Final package with evidence |
| `GET` | `/api/v1/me` | The signed-in caller and their organisations, with roles |
| `POST` | `/api/v1/organisations` | Create an organisation; the caller becomes owner (`app.create_organisation`, 0012) |
| `CRUD` | `/api/v1/brands`, `/products`, `/products/{id}/claims` | Setup. Built in Phase 1: list, create and delete brands and products, each with an explicit `org_id`. Phase 3 (2026-10-17): brands carry a `sector`; claims are listed (`GET`), entered (`POST`) and retired (`POST /products/{id}/claims/{claim_id}/retire`), never edited or deleted (§8.2) |
| `GET` | `/api/v1/sectors` | The registry's sector keys, with `regulated` (Phase 3) |
| `PATCH` | `/api/v1/brands/{id}/sector` | Set or change a brand's sector; every change audited (0019) (Phase 3) |
| `GET` | `/api/v1/memory/search` | Debug and demo view of retrieval with `M` breakdown |
| `POST` | `/api/v1/experiments/run` | Execute an evaluation arm |
| `GET` | `/api/v1/experiments/report` | ARR, SRR, CR, LR |

The SSE stream is what makes the 15-step pipeline visible in the demo. **Build it in Phase 1, not Phase 11** — it is the single highest-value demo asset in the project.

---

## 11. Deployment

| Component | Host | Notes |
|---|---|---|
| Frontend | Vercel (free) | Preview deploy per PR; the public URL serves a seeded, read-only demo path |
| API + worker | **Developer's laptop** | Decided 2026-10-14; see "The laptop is the worker host" below |
| Postgres + pgvector | Supabase | Free tier (limits below) |
| Redis | **Developer's laptop** (Docker, AOF on) | Queue + zero-retention research cache; a hosted free tier cannot carry ARQ polling (below) |
| SearXNG | **Developer's laptop** (Docker) | Self-hosted and free; public instances rate-limit |
| Secrets | Platform env vars; a local `.env` on the laptop, git-ignored | Never in the repo. See `Rules.md`. |

**Zero-rupee constraint (2026-10-14).** Everything runs on a free tier; nothing is paid
(`Rules.md` §4, C0). Every host above is free for its role (checked 2026-10-14).

### Supabase free tier — limits designed within

Checked on supabase.com/pricing and the platform docs, 2026-10-14:

| Limit | Free tier | Effect on this design |
|---|---|---|
| Database size | 500 MB per project | Storage budget below. Supabase's own schemas count against it: measure `pg_database_size(current_database())` on the empty project at creation. |
| Active projects | 2 | One project holds every organisation, evaluation and practice alike: organisations are **rows**, never projects. Tests and CI use a local container, not a project. |
| Inactivity | Paused after 1 week | See `Phases.md` Phase 11 and the risk checkpoints: touch the database at least weekly. |
| Egress | 5 GB / month | Retrieval returns ≤ 12 items per query; the harness reads logs, not embeddings. Well within it. |
| Compute | Shared CPU, 500 MB RAM | One small instance: connect through the Supavisor pooler, keep worker concurrency low, and expect HNSW builds and evaluation batches to be slow, not failing. |
| Backups | Not included | Take our own: `pg_dump` to local disk weekly, and after every evaluation batch (the runs are `Rules.md` A1 raw logs). |

Nothing in `supabase/migrations/` assumes more: the extensions (`vector`, `pg_trgm`) are available
on the free tier, there are no partitions, replicas, cron jobs or background workers in the
database, and the per-row sizes measured on 2026-10-14 put `memory_items` far below 500 MB for
the full evaluation. The large unknowns are outside the current schema: LangGraph checkpoint rows
(Phase 6) and any persisted research-finding embeddings (Phase 5); both must be measured before
the evaluation.

**Operational risk, recorded 4 November 2026: the project must stay live through 25 November.** The free plan pauses an inactive
project, and **two of the owner's organisation's three projects are already paused**, so this is not hypothetical. `brandverse-ai` must
be active for the evaluation runs and the 16 November rating. *Caught at startup, not mid-run:* `scripts/project_state.py` reports
ACTIVE or "NOT ACTIVE (paused or unreachable)" from the project's public key set, and `scripts/live_posture.py` runs it before it
connects (proven offline in `tests/test_project_state.py`; run live 2026-11-04: ACTIVE). It cannot tell a pause from an outage, and
whether its request counts as activity is not established here, so the weekly touch stays a real database session
(`live_posture.py` opens one). Run both before every evaluation session and each weekday until 25 November.

**The weekly touch is NOT automated; the risk is ACCEPTED (owner, 4 November 2026).** *Reason:* a scheduled task on a laptop that sleeps,
runs on battery and gets closed is unreliable, and a touch that silently fails to fire is worse than one known to be manual. The project
is worked on daily until 25 November and `live_posture.py` opens a real database session each time, so a seven-day gap is not a realistic
failure mode before the deadline. *The one case that would change this:* a stretch of days with no session at all (travel, illness, a
broken laptop). *The response then is to run `live_posture.py` once, not to build a scheduler.*

**If it reports NOT ACTIVE: resume the project.** (1) Open the Supabase dashboard, organisation "Datta23-s's Org", project
`brandverse-ai`; if it shows *Paused*, press *Restore project* and wait until it shows healthy (minutes). (2) Re-run
`uv run python scripts/project_state.py`, then `scripts/live_posture.py --url "$DATABASE_URL"`. (3) The restore keeps the URL and keys but
can move Postgres to the latest minor version: if the posture or the migrations tests then differ, that is the version bump (below), not
drift. (4) Free plan allows **2 active projects**: if the dashboard refuses to restore because two are active, pause or delete an
unrelated one first, never this one. (5) A pause during an evaluation run invalidates nothing already in `llm_calls` (rows are
committed), but the run stops; record the stop in the decision log and resume, do not patch around it.

**Restoring a paused project.** Open the project in the Supabase dashboard and press *Restore
project*; it restores in place with the same URL and keys, moved to the latest minor Postgres
version. The one-click restore window is stated as 1 year in the docs text but shown as 90 days in
their screenshot — plan on 90 days. After the window, download the backup from the dashboard and
restore it into a new project (or locally), then update `SUPABASE_URL` and keys everywhere.

### The laptop is the worker host — deployment decision (2026-10-14)

Render's free tier has no background workers (render.com/docs/free, checked 2026-10-14), and
SearXNG is self-hosted on the developer's laptop. These are one decision: **the laptop is the
worker host.** The API, the ARQ worker, Redis and SearXNG run on the laptop (Docker); Supabase and
the Gemini API are reached from it over the internet. **Development and all evaluation runs
execute on the laptop.**

- **Phase 5's design works unchanged.** The worker reaches SearXNG only through its JSON API at
  `SEARXNG_URL` behind the search interface, so the host is configuration (`localhost` here).
- **The laptop must be on** for any live run. When SearXNG is unreachable, research degrades to a
  partial result, never a crash (Phase 5 exit criteria). Search results are cached by normalised
  query (`Rules.md` C7).
- **Redis is local too.** A hosted free Redis cannot carry the queue (below), and a laptop worker
  needs a reachable Redis anyway. Enable AOF persistence so queued jobs survive a laptop restart.
- **The public URL cannot run the live pipeline.** Nothing on a zero-cost cloud host can reach the
  laptop's services without exposing them. The public deployment is the frontend on Vercel with a
  seeded, read-only demo path; the live pipeline is demonstrated from the laptop. See `Phases.md`
  Phase 11 for the amended exit criterion.

**Verified, not assumed (2026-10-14).** On the laptop (Windows 11, 12 CPUs, 8 GB RAM visible to
Docker): Docker Desktop started and `docker info` answered (server 29.7.2). `redis:7.4-alpine`
(Redis 7.4.11) ran with `--appendonly yes`, answered `PING` with `PONG`, and reported
`appendonly yes`. Docker was used; the WSL2 Ubuntu + `redis-server` fallback was not needed. Docker
Desktop must be running whenever the worker runs. **SearXNG in Docker, verified 2026-10-26**
(`docs/searxng.md`): image `searxng/searxng:2026.10.19-81371861f` pinned by digest, host port 8888,
engines brave, duckduckgo, wikipedia. The JSON API works through `SearxngSearch`; the real engine
answers HTTP 200 with no results when its upstream engines are throttled (the provider now refuses
that rather than reporting "no hits"), and about ten searches in a few minutes got this laptop's IP
throttled for over twenty minutes, so the live search budget is an open question, not a given.

### Worker-host memory — measured 2026-10-27

The laptop is the worker host (above): Redis, SearXNG, the Postgres test container, the API, the
worker with its encoder, and later the evaluation runs. On 2026-10-26 it ran short of memory while
the session was idle and Claude Code's memory-pressure reaper stopped an overnight background job
(the rate probe, 9 searches in; `evaluation/search_rate/README.md`). This records what was measured,
what was not, and what follows. Nothing below changes the machine.

**The machine.** Windows 11, 15.69 GB RAM, up since 2026-10-22; commit charge 14.8 of 21.2 GB; page
file 5.5 GB allocated, 1.4 GB peak use. At rest (idle, Docker up, no run): **3.3 to 3.6 GB available**
(21 to 23%), of which about 2.1 GB is standby cache and 1.0 GB free.

**Who holds it, resident, at rest.**

| Holder | GB | Note |
|---|---|---|
| Claude (12 processes) | 2.4 | the harness itself |
| svchost (95 processes) | 1.9 | Windows services |
| Browsers: chrome 1.0, Edge 0.4, Edge WebView 0.95 | 2.4 | closable |
| Docker's WSL2 VM (`vmmemWSL`) | 0.95 | no `.wslconfig`, so it may grow to about 7.6 GB |
| Defender, Docker Desktop, the rest | ~1 | |
| **The three containers** (`docker stats`) | **0.19** | SearXNG 131 MB, Postgres 52 MB, Redis 9 MB |

The containers are not the problem. The kernel pools are 1.3 GB, and of the 14.8 GB committed about
2.2 GB is in neither a process nor a pool.

**What a run in flight adds (measured in clean processes, `-I`, Windows peak counters).**

| Part | Resident | Peak commit |
|---|---|---|
| Encoder `bge-base-en-v1.5` after load | 0.81 GB | 1.50 GB |
| Encoder after embedding 64 documents | 1.03 GB (peak 1.10) | 1.93 GB |
| API imported (`app.api.main`) | 0.07 GB | 0.05 GB |
| Worker imported (`app.workers.main`) | 0.05 GB | 0.04 GB |
| `litellm` imported | 0.19 GB | 0.17 GB |

Loading the encoder took 37 s and 64 documents 23 s on this CPU. **Not measured:** the agent graph
(LangGraph is not installed yet), a run's own working set, and the API and worker under load; the
import figures are floors. Adding the encoder, the API, a worker with LiteLLM (the two separate
measurements summed, about 0.25 GB) and the Docker VM gives **roughly 2.4 to 2.5 GB resident for a
run in flight, against 3.3 to 3.6 GB available**: about 0.8 to 1.1 GB spare, with the browsers and
Claude still open and before the agent graph. That is thin, and it is an estimate.

**What is not known: what spiked.** Windows logged no resource-exhaustion event between 22:40 and
00:30 local on 2026-10-26, the window in which the probe died, so the OS did not itself record the
machine as out of memory; the reaper is Claude Code's, its threshold is not known here, and nothing
measured identifies the process or the moment. No claim is made about the cause. What can be said:
the probe is about 60 MB and the containers 0.19 GB, so neither is plausibly the spike; what else
was running at that moment (the test suites had been run in the preceding hours) is not recorded.

**Consequences, and what is and is not done.**
- **Any long job on this machine can be killed**, by the reaper, sleep, a reboot or Docker. The
  recording is therefore **resumable by requirement**, written into `docs/evaluation-plan.md`
  section 8 ("The recording must be resumable") before the snapshot mode is built.
- Closing the browsers before a long job returns about 2.4 GB, roughly doubling the spare. That is a
  choice for the person at the keyboard, not something a job should do.
- The reaper can be disabled (`CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1`, set when Claude Code
  starts). Not done: it removes a protection, and a real shortage would then be the operating
  system's to resolve, with less warning.
- A future long job should log available memory with each step, so that a kill comes with a
  timeline. The current ramp probe does not (it was started before this was written down).
- A `.wslconfig` memory cap would bound the Docker VM; with the VM at 0.95 GB it would not free
  anything now. Not done.

### Worker-host power — a setting changed 2026-10-27, and why

**What happened.** *The laptop was on battery from 06:16 UTC to 15:28 UTC on 2026-10-27, and that,
not the keep-awake request, explains every suspension that stopped a job that day.* The System log
(Kernel-Power event 105) records it: AC online at 05:33:13 (charge 4%), **unplugged at 06:16:16**
(59%), plugged in again at **15:28:48** (19%). On battery the sleep timer was **180 seconds**. The
log shows seven entries into Modern Standby (S0 low-power idle) between 00:00 and 15:30 UTC, two
on AC and five on battery; the ones that froze work were all on battery: 07:10:00 to 08:29:33 (80 minutes), 08:29:33 to
14:41:12 (about 6 hours), and 14:45:53 (fully suspended 14:51:14) to 15:09:39. Timed jobs stopped
with them: the ramp's last ask was 07:09:20, 40 seconds before the first; the 07:30 stop job's timer
froze and it fired at 08:29:37 on resume; the sustained hold's second search came 28.4 minutes
after the first instead of 10. **Two standby periods on AC did not stop anything**: 05:19:42 to
05:32:07 and 05:40:57 to 06:03:35. The second fell inside the ramp's run, and the ramp's gaps
through it are 300 s to the decimal (240 s at the 4-minute level): on AC the machine stays connected
and background work continues. A 16-second one on battery at 06:55 left no mark either. So "standby"
alone did not stop work; a long standby on battery did.

*The keep-awake request is not to be relied on.* The probes ask Windows not to idle-sleep
(`SetThreadExecutionState`, accepted). The one time it could be tested, the hold's request was
active from 14:49 and the machine was suspended anyway from 14:51 to 15:09. It did not exist for
the earlier suspensions, so this is one observation, and it is enough: it is a hint the operating
system did not honour here, and the plug and the power setting are what keep a job alive.

**What was changed (owner approved, run without elevation).** The active scheme is *Balanced*
(`381b4222-f694-41f0-9685-ff5bb260df2e`). Two sleep timers changed (the second by a follow-up
instruction the same afternoon: "three minutes is short enough that any unplugged moment kills a
job silently"); everything else was left as it was:

| Setting | Before | After |
|---|---|---|
| Sleep after, on AC | 300 s (5 minutes) | **0 (never)** |
| Sleep after, on battery | **180 s (3 minutes)** | **3600 s (60 minutes)** |
| Hibernate after, on AC | 0 (never) | 0 (unchanged; the command was run and succeeded) |
| Hibernate after, on battery | never | never (not changed) |
| Display off after, AC / battery | 300 s / 180 s | not changed |

`powercfg /change` takes **minutes**: the battery command was `standby-timeout-dc 60`, and the query
reads back `0x00000e10` = 3600 s. 60 minutes survives an unplugged moment but not an unattended
night on battery: a job on battery still dies when the charge does, so the plug remains required.

**It persists until changed back.** It is a property of the power scheme, not of any process, and
survives reboots. The AC value matters only while plugged in and the battery value only while not.
To restore both:

```
powercfg /change standby-timeout-ac 5
powercfg /change standby-timeout-dc 3
```

(Minutes: 5 and 3 are the 300 s and 180 s above; the other values were not altered, so there is
nothing else to restore.)
Verify with `powercfg /query SCHEME_CURRENT SUB_SLEEP`. Any long timed job on this machine needs it
plugged in; whether it then still sleeps is a **logged check, not an assumption** (below).

**Checking it works.** After the change, the hold logs every ask and flags any gap over 1.5
intervals as a `late_ask`, and the System log's Modern Standby entries (Kernel-Power events 506 and
507) over the run's span are read at the end. If the machine sleeps again with the machine plugged
in and the AC timer at "never", the setting is not doing what it claims and the overnight recording
design must be rethought before Phase 10, not during it.

**Two harness behaviours observed the same day, so a failure notice is read correctly.**
- *Exit code 127 from a background job is what a force-killed one reports; it does not mean "command
  not found".* Reproduced 2026-10-27 at 15:26 UTC: a background job that ran to completion exited 0,
  and an identical one whose python child was stopped with `Stop-Process -Force` exited **127**. The
  ramp's "failure" at 08:29:38 was the stop job's own kill, one second earlier.
- *A background job does not reliably inherit the working directory.* The first launch of the hold
  (`cd backend && uv run python scripts/...`) ran from the repository root with the base Python and
  failed with exit 2 (script not found); the cause was not established. Long jobs are launched with
  absolute paths (`uv --directory C:/Brandverse/backend run python scripts/...`), which worked.
- Notifications for a job that finished while the machine was suspended arrive only when it wakes
  (here, hours late); the job's output file has the real time.

### A long search job does not share the machine with builds (rule, owner, 2026-10-28)

**The rule.** While a multi-hour search job is running (a rate probe, the recording sessions of Phase 10),
nothing else heavy runs on the worker host: **no test suite, no mypy, no ruff, no build, no encoder or other
model load, and the browsers are closed.** Documentation edits and `git` are fine. A change that needs
checking waits until the job ends or is made while no job is running. The recording sessions are where this
matters most: losing four hours there costs more than it did on 2026-10-28.

**Why.** The reaper has now stopped a long job twice, and both times the machine had been running builds
beside it. On 2026-10-26 the rate probe died near 22:40 local after test suites had been run in the preceding
hours (above). On 2026-10-28 the seven-engine hold was stopped at 08:19 UTC after 45 searches and 91
minutes, with available memory down from about 3 GB to 1.25 GB around 08:05 to 08:10 while a full test
suite, mypy and ruff were being run; the SearXNG container held 280 MB. **The cause is not established**
(Windows logged no exhaustion event in the first case, and the second has no per-process record), so this is
a precaution that costs little, not a finding about what used the memory. It is in addition to, not instead
of, the plug and the power setting below: a job needs AC power and a quiet machine.

### Redis free tier — checked, and why Redis runs locally

Upstash's free plan (upstash.com/pricing/redis, checked 2026-10-14): **250 MB data, 500K commands
per month**, 10 GB bandwidth, 10 MB max request. Against this design:

| Load | Estimate | Against the free plan |
|---|---|---|
| Chunk embeddings for one deep-research run, held with a TTL | about 8 MB (20 queries × 5 pages × 8 chunks × about 10 KB) | Fits 250 MB: TTL keys expire, so only runs inside the TTL window occupy space at once. |
| Chunk-cache commands | about 2 per chunk, about 1,600 per deep-research run | Fits on its own. |
| **ARQ queue polling** | ARQ 0.28's default `poll_delay` is 0.5 s: about 2 commands/s per idle worker, about **172,800/day** | **Breaches the plan: 500K commands would be gone in about 3 days.** |

So a hosted free Redis is not viable for the queue, and Redis runs on the laptop with the worker
(no command or storage cap beyond the laptop's RAM). Chunk embeddings stay in Redis with a TTL and
only findings that reach a campaign are persisted, per `Rules.md` P11 and `Memory.md` §6.2. If the
API is ever hosted separately, the queue must move with it and the polling figure above decides
the Redis plan.

### Supabase project — migrations applied; the `Rules.md` §3.3 trigger has fired

**2026-10-14 14:58:26 UTC: migrations 0001–0009 applied to the Supabase project**, as they stand
at commit `de4799e`, in **one transaction** (committed only after all nine succeeded), as the
`postgres` role through the session pooler. **This is the `Rules.md` §3.3 trigger event: from this
moment every schema change is a new migration — no in-place edits, no exceptions.**

| Item | Value (read 2026-10-14) |
|---|---|
| PostgreSQL | 17.11 (`docs/erd.md` §3 prerequisite: PG 15+ — met) |
| `vector` | 0.8.2, installed in `public` (CI's container has 0.8.7; the HNSW storage figures above were measured on 0.8.7) |
| `pg_trgm` | 1.6, in `public` |
| Database size | 10.8 MB empty (Supabase's own schemas), 11.7 MB after the migrations |
| Result | 13 tables, row-level security on every one, 27 policies, 7 `app.*` functions, 6 triggers |
| Migration history | 0001–0009 were applied with psycopg; the Supabase CLI was adopted the same day, before 0010. `supabase migration repair --status applied 0001 … 0009` recorded them in `supabase_migrations.schema_migrations`, and **0010 was applied with `supabase db push`** (2026-10-14 15:13 UTC). The CLI accepts the `NNNN_name.sql` convention (all ten listed, none skipped). |

**Decision (2026-10-14): `vector` and `pg_trgm` stay in `public`.** `create extension` puts them
in the first existing schema on the search path, which is `public` both on Supabase and in CI.
Supabase's convention is the `extensions` schema, and **its database linter will flag both as
"extension in public"** — an accepted warning, not drift. Reasons:

- **Same resolution in the gate and in production.** Supabase's search path includes
  `extensions`; CI's container does not. Moving the extensions would make every future migration
  and function either schema-qualify vector types and operators (`extensions.vector`,
  `operator(extensions.<=>)`) or behave differently in CI than on the project. Leaving them in
  `public` keeps one resolution everywhere.
- **The linter's risk is already contained.** Its concern is unqualified names resolving to
  objects in a schema the API roles can use. Every `app.*` function pins `search_path = ''`, and
  the API roles already have `USAGE` on `public`.
- **Not lock-in.** `alter extension … set schema extensions` was tested on the project
  (2026-10-14, rolled back) and is allowed; it changes catalog entries only, without rewriting
  tables or indexes, so its cost does not grow with data. Revisit only with a concrete reason,
  as a new migration.

**Known gap — pgvector version (2026-10-14).** The merge-blocking database gate runs pgvector
**0.8.7** (CI's `pgvector/pgvector:pg17` image); the Supabase project runs **0.8.2**. The gate
therefore tests a different vector implementation than production, and the HNSW storage figures
below were measured on 0.8.7. The memory subsystem is the thesis, so this is tracked, not
assumed away: Phase 4 re-verifies HNSW behaviour and storage against the real project once
`memory_items` holds data (`Phases.md` Phase 4). A `pgvector/pgvector:0.8.2-pg17` image exists
(Docker Hub, checked 2026-10-14), so CI can be pinned to production's version; Supabase may move
the project to a newer minor version on a restore (§11, restoring a paused project), so the two
are re-compared after any restore or upgrade.

**Known limitation — tests run as a superuser (recorded 2026-10-18).** CI and the local database
suite apply migrations and run every test as a superuser; on the project, migrations run as
`postgres`, which is not one. Anything a superuser may do that `postgres` may not passes the
merge-blocking gate and fails only on the live push. It has hidden two things so far: revoking
EXECUTE on a function `postgres` no longer owns (0012, below) and attaching an unloaded
extension's setting to a function (0022's first draft, below). The live dry run (below, `Rules.md` §3.3) is the current mitigation, not a fix; a
non-superuser migration role in CI is a Phase 11 concern.

**Platform compared with `backend/tests/db/supabase_platform_stub.sql`** (read-only, 2026-10-14):

| Aspect | Real platform | Stub | Effect on the RLS tests |
|---|---|---|---|
| `auth.uid()`, `auth.jwt()` | Bodies identical (whitespace aside); `stable`, not security definer; owner `supabase_auth_admin` | Same bodies and volatility; owner is the test superuser | None |
| `anon`, `authenticated` | nologin, no BYPASSRLS, INHERIT | nologin, no BYPASSRLS, NOINHERIT | None: neither is a member of any role, so INHERIT has nothing to inherit |
| `service_role` | BYPASSRLS, INHERIT, member of no role | BYPASSRLS, NOINHERIT | None |
| Schema owner / migration role | `postgres`: **not** superuser, BYPASSRLS, can `SET ROLE` to all three API roles | Superuser | None for the policy tests, which switch to the API roles; the migrations needed no superuser right (`vector` and `pg_trgm` are on Supabase's privileged-extension list; `postgres` has REFERENCES on `auth.users`) |
| Default privileges in `public` | Tables `arwdDxtm`, sequences `rwU`, functions `X` to `anon`, `authenticated`, `service_role` | `grant all` on tables, sequences, functions to the same roles | Same effective grants |
| `USAGE` on `public` and `auth` | All three API roles | All three API roles | None |
| `auth.users` | 35 columns | `id` only | Seeding only; no policy reads `auth.users` |
| Login role for the API | `authenticator` (member of the three API roles) | none; tests use `set local role` | None: PostgREST also switches roles with `SET ROLE` |
| Migration role's rights over objects it creates (added 2026-10-17) | `postgres` is not a superuser: once it hands a function to another owner it can no longer revoke that function's grants, and Supabase grants EXECUTE on new functions to the API roles | Superuser: it can revoke anything, from any owner | **Not modelled.** EXECUTE grants on new `app.*` functions can differ between CI and the project — see the lesson below |

Conclusion: in everything the RLS policies depend on — the two auth functions, the API roles'
RLS-relevant attributes and the default grants — the stub matches the platform, so the CI
database suite's policy results transfer. A separate suite against the live project was not built.

**Lesson (2026-10-16, migration 0012): the stub does not model function EXECUTE grants.** The
comparison above (2026-10-14) covered the auth functions, the roles' attributes and the default
grants — not who may EXECUTE a new `app.*` function. A rolled-back dry run of 0012 on the live
project found that **anon and service_role could still execute `app.create_organisation`**: the
migration revoked EXECUTE after handing the function to its new owner, and Supabase's `postgres`,
no longer owner, revoked nothing (silently). CI applies migrations as a superuser, which can
revoke anything, so the merge-blocking suite passed. The migration was corrected before it was
applied. **Rule: every migration that creates or changes an `app.*` function gets a rolled-back
dry run against the live project before it is applied** (below), because the stub cannot catch
this surface.

**Rule (owner, 2026-10-26): the CI backend job is run locally before every push, in full.** From
`backend/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, and
`uv run pytest -q -m "not db"` (the whole suite, not the files touched), plus the db suite when
the change touches `supabase/` or `tests/db/`. The reason is the same as the dry run's: a check
that runs somewhere cheaper first costs a minute, and one that runs only in CI costs a push, a wait
and a round trip. It was missed twice on 0029 (a test line over the limit; a migration absent from
section 9, which `tests/test_schema_doc_sync.py` requires), each caught by CI and each avoidable by
this. A migration is applied live only after CI is green on the HEAD commit that contains both the
migration and its section 9 row. The row must carry the migration's own commit hash
(`tests/test_schema_doc_sync.py`), so the migration-only commit can never pass doc-sync and is never
the commit to wait on: for 0030 that is the row's commit `e6df56b`, not the migration's `f2401cb`.

### Applying migrations — Supabase CLI (adopted 2026-10-14)

Every migration from 0010 on is applied with the Supabase CLI, pinned to **2.120.0** and run
through `npx` (no global install), against the session pooler string:

```
npx supabase@2.120.0 migration list --db-url "$DATABASE_URL"     # repo vs project, before and after
npx supabase@2.120.0 db push --dry-run --db-url "$DATABASE_URL"  # shows exactly what will apply
npx supabase@2.120.0 db push --db-url "$DATABASE_URL"
```

`supabase_migrations.schema_migrations` on the project is the record of what has been applied;
`migration list` must show local and remote identical after every push, and
`uv run python scripts/live_posture.py --url "$DATABASE_URL"` (read-only; below) must report every posture
check matching. **This check is manual on purpose, not by oversight:** running it from CI would put
the live project's credentials in a workflow, which `Rules.md` P16 forbids (no credentials for the
live project in CI, in any workflow, for any purpose): a live key in CI is reachable by every
workflow change and every unattended run on every push, and the live project is the single record
of the schema and, later, the data. Do not add this check to CI, and do not give CI a key to do so.
It is run from the laptop after each live migration and periodically. The full database suite
passes on CI's pgvector image before a push, never after.

**What a posture count covers (corrected 2026-10-25).** Reports above that say "N checks, no
mismatch" (39, 50, 52, 54) counted only two groups of `test_table_posture.py`: each table's
delete/truncate posture for the three API roles (13 tables x 3 = 39) and each `app.*` function's
security-definer flag, owner, `search_path` and EXECUTE grants (15 functions, 54 in all by 0024).
They were not the whole suite, which is 111 checks since 0023 (107 at 0020, 109 at 0021). The other
57 are: every column of `llm_calls` as an API role's INSERT/UPDATE target, 17 columns x 3 roles =
51; the privilege lists of the two minimal roles `app_org_creator` and `app_audit_writer`; the
three checks that every table, `app.*` function and `llm_calls` column has a stated posture; and
that signed-in members can still read their organisation's `llm_calls`. The script that made the
earlier live reads was not kept, so whether those reads also ran any of the 57 is not recorded;
read the earlier figures as the 54 and no more. The first run of all 111 against the live project
was after 0027 (2026-10-25): 111 of 111, with `backend/scripts/live_posture.py` from
2026-10-25 on (read-only, refuses any statement that is not a read). CI runs the whole suite on
every push (111 until 0028), but against a throwaway database built from the migrations, so it
verifies what the migrations produce, not drift on the project (a dashboard change, a platform
change). **Since 0028 the suite is 120 checks:** 15 tables x 3 roles = 45 (two new tables, +6), 18
`app.*` functions (three new, +3), and the same 57 others. Read on the live project after 0028
(2026-10-25, 17:51 UTC): 120 of 120.

**Before pushing a migration that creates or changes an `app.*` function** (the lesson above):
run the migration file against the project inside a transaction that is always rolled back —
since 2026-10-18 with `backend/scripts/live_migration_dry_run.py`, on a fresh backend as the
applying role (`Rules.md` §3.3; the 0022 lesson below) — and inside it read, for every
such function, its owner, `prosecdef`, `proconfig` and
`has_function_privilege(<role>, <function>, 'EXECUTE')` for `anon`, `authenticated` and
`service_role`. They must match what `backend/tests/db/test_table_posture.py` states. Then
confirm nothing persisted (for example, a role the migration creates does not exist after the
rollback). DDL, `CREATE ROLE` included, is transactional, so the dry run leaves no trace. Done for
0012 on 2026-10-16; after the push, the live posture was read again and matched.

0013 (no function, but it changes the grants on the raw log) had the same procedure: a rolled-back
dry run on the live project read every `llm_calls` column's INSERT/UPDATE privilege for the three
API roles (none), the table's SELECT/DELETE/TRUNCATE, both CHECK constraints and the row count
(0); the rollback left the table as it was. Pushed with the CLI 2026-10-17 10:20 UTC; `migration
list` identical; the live posture read after the push matched `test_table_posture.py`.

0014 had the same procedure: the rolled-back dry run showed both columns arriving NOT NULL with
their CHECK constraints, no API role able to write any `llm_calls` column, and 0 rows; the
rollback left the table as it was. Pushed with the CLI 2026-10-17 11:27 UTC; `migration list`
identical; the live posture read after the push matched.

0015–0020 (Phase 3 chunk A; three new `app.*` trigger functions, one new role) had the same
procedure, after CI passed all four jobs on `b694beb` (database suite included). The rolled-back
dry run applied all six files in one transaction and read: the `runs_status_check`; the seven new
`product_claims` CHECKs and four columns; the three triggers; each new function's owner,
`prosecdef`, pinned `search_path` and EXECUTE for the three API roles
(`audit_brand_sector`: security definer, owned by `app_audit_writer`); `app_audit_writer`'s
attributes (no login, no superuser, no BYPASSRLS, no memberships) and privileges (INSERT on
`audit_log`, nothing else); the `audit_writer_insert` and amended `org_creator_insert` policies;
`product_claims` delete/truncate revoked for all three roles; `organisations.is_test` not
updatable by `authenticated`; the nine seeded sectors. All matched `test_table_posture.py`. The
rollback left nothing, the role included. Live rows before the push: 0 runs, 0 claims, 0 sectors,
1 brand. Pushed with the CLI **2026-10-17 14:01 UTC**; `migration list` identical through 0020;
the post-apply read matched the dry run, and a full read of every table's delete/truncate posture
and every `app.*` function (50 of the suite's 107 checks; see "What a posture count covers") against
`test_table_posture.py` found no mismatch.

0021 (rule provenance; two new trigger functions; four synthetic rule rows) had the same
procedure after CI passed on `fb5f2cf`: the rolled-back dry run showed `rules_provenance` arriving
NOT NULL with default `illustrative` on all nine sectors, `source_url` and `created_by` nullable
under the new `sector_constraints_source` CHECK, both trigger functions with pinned `search_path`
as stated, exactly the four synthetic rules (no URL, no author, the fixed source sentence), and no
write grant on `sectors` for `anon` or `authenticated`; the rollback left nothing. Pushed with the
CLI **2026-10-17 16:04 UTC**; `migration list` identical through 0021; the post-apply read matched
and the table and function posture comparison found no mismatch (52 of the suite's 109 checks).

**Lesson (2026-10-18, migration 0022): the dry run passed and the push was refused.** 0022's first
draft set `hnsw.ef_search = 100` on `app.match_memory`. CI passed on `af4dd3a`, the rolled-back dry
run on the live project created the function and called it, and the rollback was clean. The CLI
push then failed at 0022's first statement: `permission denied to set parameter "hnsw.ef_search"
(SQLSTATE 42501)`. Nothing was applied (0023 was never reached; the read-only posture read after
the failure matched the read before). Cause: Postgres lets a non-superuser attach an extension's
setting to a function only once that extension's library is loaded in the backend; before that
the name is an unknown placeholder and the check fails. The session pooler hands a new client a
reused backend: the dry run got one where pgvector was already loaded, the push got a fresh one.
Reproduced on the local container (a non-superuser role, fresh backend: 42501; after loading
pgvector: created). Two changes followed. The setting left the function: it is a search-time
parameter the caller sets per transaction and logs (`Memory.md` §4.3). And the dry run itself was
fixed, not just this migration: `backend/scripts/live_migration_dry_run.py` holds non-fresh
backends open until the pooler gives it a fresh one (started moments ago, pgvector not loaded),
asserts it acts as the URL's own role with no `SET ROLE`, prints every catalog change the files
make inside the rolled-back transaction, and asserts the catalog after the rollback equals the
catalog before (`Rules.md` §3.3). Its first version had the same flaw one level down: its own
catalog snapshot (`pg_get_indexdef` on the HNSW index) loaded pgvector on the apply connection
before the files ran. The snapshot now reads on a separate connection, and freshness is asserted
again immediately before the files. Checked by running the fixed harness on the original 0022
(from `af4dd3a`): refused with the live push's error, where the old harness had passed it. It
supersedes the per-migration scratch scripts used for 0012–0022.

0022 (revised) and 0023 had the same procedure with the fixed harness, after CI passed on
`60bb119`: a fresh backend (five reused ones held first), acting as `postgres` (not a superuser),
still fresh immediately before the files. Inside the rolled-back transaction the only catalog
changes were `app.match_memory` (invoker, `search_path=""` only, EXECUTE for `authenticated` and
`service_role`), `app.memory_items_revocation`, its trigger, and `memory_items_claim_id_org_id_fkey`
re-created without `ON DELETE SET NULL`; the caller's path (`set_config` then the function) worked
as `authenticated` and `service_role` and was refused to `anon`; after the rollback the catalog
equalled the snapshot. Pushed with the CLI **2026-10-18 12:29 UTC**; `migration list` identical
through 0023; the post-apply read matched and the table and function posture comparison found no mismatch (54
of the suite's 111 checks). The two Phase 4 criteria were then checked on the project itself, rolled back
(`Phases.md` Phase 4).

**0024 (decay revocation record).** Dry run 2026-10-20 with `live_migration_dry_run.py` on a fresh
backend as `postgres` (not a superuser): the only catalog changes were
`app.memory_items_revocation`'s body (owner, invoker, `search_path=""` and ACL unchanged) and
`memory_items_check1` replaced by `memory_items_revocation_recorded`. Exercised inside the
rolled-back transaction with E2E Org A: a well-formed decay record accepted with no revoker and
`revoked_at` set by the server; five malformed records refused (no reason, free text, no run,
after ≠ confidence, a decay record with a revoker), a decayed item's confidence change refused, a
signed-in user's decay record refused by the trigger, a person's own revocation still recorded in
their name; the evaluation count excluded E2E Org A (`is_test`). After the rollback the catalog
equalled the snapshot; `memory_items` held 0 rows. Approved by the owner, CI green on `b553c30`,
pushed with the CLI **2026-10-20 10:42 UTC**; `migration list` identical through 0024; the
post-apply read found the new constraint and the function body hash the dry run predicted, and the
table and function posture comparison found no mismatch (54 of the suite's 111 checks).

**Migration 0028 (source evidence; `Memory.md` §3.1) — applied 2026-10-25 17:51 UTC.** Live dry run
as `postgres` (not a superuser) on a fresh backend, pgvector not loaded: the catalog changes were the
two tables, three trigger functions (invoker, `search_path` pinned), five triggers, the constraints
and grants stated in the migration; inside the transaction, scores 0.4, 0.8 and 0.6 gave aggregates
0.4, 0.8, 0.8; a hand-set `source_score`, an update, a delete and a truncate were all refused; after
the rollback the catalog equalled the snapshot. Approved by the owner, CI green on `939903e`, pushed
with the CLI; `migration list` identical through 0028; the live posture read matched, **120 of
120**. Known posture, not widened here (owner, 2026-10-25): `anon` holds table-level INSERT and
UPDATE on `memory_items.source_score`, as on every `memory_items` column since 0006, blocked by
row-level security (no `anon` policy) and the derivation guard trigger but not by a revoke. The
owner wants it revoked, as making the exemption impossible rather than defended in depth: 0029,
with its own dry run.

**Migration 0029 (anon write grants on `memory_items`) — applied 2026-10-26.** Live dry run on a
fresh backend as `postgres` (not a superuser): the only catalog changes were anon's table-level
INSERT and UPDATE and the column grants that follow from them; inside the transaction anon held
neither on `source_score`, `confidence`, `content` or `revoked`, while service_role kept INSERT and
UPDATE and authenticated kept its revocation-column UPDATE; the rollback left the catalog equal to
the snapshot. CI green on `57c5a6a` (two earlier CI failures on this migration were a test line over
the limit and a missing section 9 row, now a rule: the CI job runs locally before every push).
Pushed with the CLI; `migration list` identical through 0029; a direct read of the live grants shows
anon with SELECT, REFERENCES and TRIGGER only; the live posture read matched, **120 of 120** (the
posture suite covers delete and truncate, so its count is unchanged). A first apply attempt was
interrupted before it ran; the list and the grants were read to confirm nothing had applied before
it was run again. `authenticated` still held INSERT (blocked by RLS, not by a revoke): 0030.

**Migration 0030 (authenticated INSERT on `memory_items`) — applied 2026-10-26.** Same class as
0029, with its own dry run on a fresh backend as `postgres`: the only catalog change was
authenticated's table-level INSERT; inside the transaction it held INSERT on none of
`source_score`, `confidence`, `content` or `revoked`, kept UPDATE on exactly the four revocation
columns (none on `source_score`), and service_role kept INSERT and UPDATE. CI green on `e6df56b`, the
HEAD holding both the migration (`f2401cb`) and its section 9 row. Pushed with the CLI; `migration
list` identical through 0030 (no unmatched row); a direct read of the live grants shows `anon` and
`authenticated` each holding SELECT, REFERENCES and TRIGGER only on `memory_items`, and authenticated's
column UPDATE limited to the four revocation columns; the live posture read matched, **120 of 120**.
Since 0030 no API role other than service_role can write a `memory_items` row except that revocation
update, by grant and not only by row-level security and the derivation trigger.

**Migration 0031 (`app.match_memory` returns the source score) — applied 2026-10-26.** A defect
fix, not a feature: 0028 wrote `memory_items.source_score` and the retrieval function did not
return it, so the application's `Candidate.source_score` was `None` whatever the project held and
`E` could never enter the M-score (`Memory.md` §3.1, "the stored source score arrived nowhere").
The returned columns change, which `CREATE OR REPLACE` cannot do, so the function is dropped and
created; the 0022 body is otherwise unchanged and the grants are restored, because `DROP` takes them
with it. Live dry run on a fresh backend as `postgres` (not a superuser): the only catalog change was
the function's body hash — the signature, `SECURITY INVOKER`, the pinned `search_path` and the grant
set were identical before and after, and the rollback left the catalog equal to the snapshot. CI
green on `aa8bf87`, the HEAD holding both the migration and its §9 row. Pushed with the CLI;
`migration list` identical through 0031 with no unmatched row; a direct read of the live project
shows `source_score` returned immediately after `confidence`, `prosecdef` false, `search_path=""`,
and EXECUTE held by `authenticated` and `service_role` but not `anon`; the live posture read matched,
**120 of 120** (the posture suite counts function EXECUTE, which is unchanged). `E` is still absent
from every M-score until something writes a score and the Phase 6 caller reads it: this makes the
stored value reachable. A merge-blocking db test asserts that every `Candidate` field retrieval
supplies is a column the function returns, checked by mutation in both directions, so the two cannot
drift apart again.

### Live project — permanent footprint

What the live Supabase project holds that is not evaluation data, and why. Application roles
cannot delete organisations, memberships, runs, LLM calls, memory, campaigns, approvals or audit
rows (0010, 0011), nor claims (0017), so this list only grows; it is kept complete here so that
what is in the database is written down, not reconstructed. **Read on 2026-10-17 at 15:24 UTC**
(read-only), after 0015–0020 and two live E2E runs.

| Rows | What | Why it is there | Excluded from evaluation by |
|---|---|---|---|
| 2 `auth.users` | `e2e-a@` and `e2e-b@brandverse-e2e.example.com`, confirmed | The fixed E2E users (B2): a new user per run would leave undeletable organisations behind | Their organisations' flag (below) |
| 2 `organisations` + 2 `org_members` | `E2E Org A`, `E2E Org B`, each with its user as owner | One org per E2E user; created through `app.create_organisation` by `scripts/ensure_e2e_users.py` | `is_test = true` (0020), set 2026-10-17 by that script for organisations its own users own; every evaluation read filters it (`backend/tests/db/test_test_organisations.py`) |
| 1 `auth.users`, 1 `organisations`, 1 `org_members` | The project owner's account and organisation `Datta` | Phase 1 exit criterion: the owner's own sign-up, through the real form and confirmation email. Kept as the owner's demo and exploration organisation: anything clicked through there is not evaluation data | `is_test = true`, set 2026-10-17 by `scripts/flag_test_organisation.py --owner-email <owner> --name Datta` — found through its owner **and** its name, exactly one match required, so an evaluation organisation the same person owns can never be flagged by it |
| 1 `brands`, 1 `products` | `Capstone Project` (sector not yet chosen) and `SHampoo`, in `Datta` | The Phase 1 sign-up → brand → product evidence, kept in place (`Phases.md` Phase 1) | `Datta`'s `is_test` flag |
| 9 `sectors` | The sector keys (0018), all `rules_provenance = 'illustrative'` (0021) | Registry keys `brands.sector` references | Reference data, not evaluation data; every report naming a sector prints its provenance |
| 4 `sector_constraints` (0021, 2026-10-17 16:04 UTC) | `health-supplements`: prohibited phrase `miracle cure`; prohibited regex `\bguaranteed\s+results?\b`; required disclaimer on all output "Illustrative disclaimer (synthetic rule): consult a qualified professional before use."; required disclaimer triggered by `protein` "Illustrative disclaimer (synthetic rule): protein content varies by serving size." Each: `source_url` null, `source_note` "Synthetic rule, not derived from any regulation. Illustrative only.", `created_by` null | The illustrative rule set that lets the regulated sector run and exercises both rule kinds (§8.1). Retired, never deleted (0002 trigger) — replacing them with a cited set is a deployment step | Reference data, not evaluation data |
| **Run fixture**, 3 rows, created 2026-10-17 15:16 UTC by the first live E2E run after 0017 | In `E2E Org A`: brand `E2E run fixture` (`4bd4db13-97c6-4296-b923-598316c22cdd`, sector `footwear`); product `E2E fixture shoe` (`c1308e7b-0fcd-4d26-9269-e2a6572dbb52`); verified claim "Upper made of recycled mesh" (`deeb1b96-65b0-4b0f-8e30-4a547f813cd5`), evidence `https://example.com/e2e-fixture-spec`, `created_by = 'human'`, `entered_by` = the E2E A user (derived by the 0017 trigger) | From Phase 3 a run needs a product with an active verified claim, so the run-view and tenancy specs need one. Kept and reused (`frontend/e2e/support.ts`, `ensureRunnableProduct`) rather than re-created per run. The claim cannot be deleted (0017). The brand and product have no runs, so the org owner *could* delete them, cascading the claim; the specs never do. The ids are recorded here as a description of what exists, not as a filter | `E2E Org A`'s `is_test` flag |
| 9 `audit_log` rows, then about 3 per full live E2E run | All in `E2E Org A`. First run (15:16–15:17 UTC): `brand.sector_set` × 2 (the two setup specs' brands), `run.blocked` × 1 (`no_verified_claims`), `brand.sector_set` × 3 for fixture brands. Second run (15:22–15:23 UTC): `brand.sector_set` × 2, `run.blocked` × 1 | Every sector change and every gate block is audited (0019, admission); append-only. **Two of the first run's fixture audits belong to duplicate fixture brands** a race in `ensureRunnableProduct` created (it counted brands before the list had loaded); the two empty duplicates were deleted by the backend role at 15:18 UTC, the helper was fixed to wait for each list, and their audit rows remain — the trail of the mistake, not removed | Not read by the evaluation; rows carry `E2E Org A`'s id |

Every live E2E run also creates and then deletes two brands, two products and one claim (deleting
a product with no runs cascades to its claims); none of these remain. Development and smoke LLM
calls never go to the live project; they are logged to the local throwaway database (§4.4,
tally). Live counts at the read above: `brands` 2, `products` 2, `product_claims` 1 (the
fixture's), `audit_log` 9, `runs`, `llm_calls`, `memory_items`, `campaigns`, `approvals` and
`sector_constraints` all 0; after 0021 (16:04 UTC), `sector_constraints` 4. Every organisation on the project is `is_test = true`; none is an
evaluation organisation yet.

A new kind of lasting row added to the live project is added to this table in the same change.

### Database connections from the laptop — session pooler only

The direct host (`db.<ref>.supabase.co`) is IPv6-only on the free tier, and the laptop has no
routable IPv6 (link-local only; checked 2026-10-14), so it cannot reach it. **The laptop worker,
API and every script connect through the Supavisor session pooler** (IPv4, port 5432, user
`postgres.<ref>`) — `DATABASE_URL` holds that string. Not the transaction pooler (port 6543):
LangGraph's checkpointer and psycopg's prepared statements need session semantics.

**Connection limit.** The instance reports `max_connections = 60` (2026-10-14), shared with
Supabase's own services (Auth, Storage, the dashboard, Realtime), and in session mode each client
connection holds one server connection for its whole life. Keep the laptop's total small and
fixed: one pool per process, sized explicitly — about 5 connections across API, ARQ worker and
LangGraph checkpointer together — never a library default, and never one connection per
concurrent agent (agents share the worker's pool). Raise it only with a measured reason.

### Runtime on the laptop — as built (Phase 1 chunk A, 2026-10-16)

From `backend/`, with Docker Desktop running:

```
docker compose up -d redis              # repo root compose.yaml: redis:7.4-alpine, AOF on, bound to 127.0.0.1
uv run python -m app.api                # FastAPI on 127.0.0.1:8000
uv run python -m app.workers            # ARQ worker
uv run python -m scripts.enqueue_ping   # smoke test: a trivial job enqueues and completes
npm run dev -w frontend                 # from the repo root: Next.js on 127.0.0.1:3000
uv run python -m scripts.ensure_e2e_users   # once: the two fixed E2E users + orgs (B2, below)
npm run test:e2e -w frontend            # Playwright against the live project (E2E_AUTH_MODE=supabase)
```

- **End-to-end tests, two environments, same specs (B2, 2026-10-17).** On the laptop they run
  against the live Supabase project as two fixed, confirmed users (`.env.e2e`, git-ignored;
  created once with the secret key by `scripts/ensure_e2e_users.py`, which also flags their
  organisations `is_test`). Permanent footprint: see "Live project — permanent footprint" above —
  the two users and organisations, the run fixture, and a few audit rows per run; each run deletes
  the other brands and products it creates. In CI, which
  holds no live secrets, `scripts/e2e_fake_auth.py` plays Supabase Auth (ES256 tokens, a JWKS,
  sign-in, sign-up pending confirmation) against a database built from the migrations
  (`scripts/e2e_prepare_db.py`); the API verifies those tokens with the production verifier,
  unchanged. The frontend reads only `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL` and
  `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (`frontend/.env.example`).

- **Frontend (Phase 1 chunk B1, 2026-10-16).** Next.js 15 App Router, run locally against the
  local API (Phase 1 amended: no public URL until Phase 11). The run view (`/runs/{id}`) streams
  with `fetch`, not `EventSource`: it sends `Last-Event-ID` itself when it reconnects, and
  authenticated streaming needs an `Authorization` header, which `EventSource` cannot send. It
  reproduces `EventSource`'s behaviour explicitly — reconnect after the server's `retry:` delay
  (doubling on consecutive failures, capped at 30 s, giving up after 8), resume with
  `Last-Event-ID`, stop quietly on `204`, stop with an error on `404`/`403`. Every event is
  validated against the contract before it reaches the view. The API allows CORS from
  `http://localhost:3000` and `http://127.0.0.1:3000` only (`cors_origins`).
- **Dependencies — how `Rules.md` §1.2 is read (decided 2026-10-16/17).** Packages the documents
  name are the specified stack, not new decisions: fastapi, uvicorn, arq, pydantic-settings, httpx
  and psycopg (`Rules.md` §3.1, this document); Next.js, React, TanStack Query, react-hook-form,
  zod, Tailwind, Vitest and Playwright (`Rules.md` §3.2, §6). **`@supabase/supabase-js` is the
  official client for Supabase Auth, which §2 names, so it falls under the specified stack**
  (confirmed by the project owner 2026-10-17). §1.2's "stop and ask" applies to dependencies the
  documents do not call for; each such approval is recorded in the commit that adds it —
  `cryptography` (ES256 verification), approved 2026-10-16, is the first.
- **Shared contracts.** `backend/scripts/export_contracts.py` writes the run contracts (the 15
  steps and the JSON Schemas of the request, response and events) to
  `frontend/src/contracts/run-contracts.json`. A backend test fails if that file is stale; a
  frontend test fails if the zod schemas disagree with it (fields, required fields, bounds,
  enums). The frontend reads the step list from the file rather than retyping it.

- **Settings** (`app/core/config.py`): pydantic-settings, read once from the environment and the
  repository's `.env`; nothing else reads `os.environ`. `DATABASE_URL` is validated (a
  `postgresql://` URL with a host; the transaction pooler's port 6543 is refused) and never
  echoed in a validation error.
- **Connection budget, enforced at load.** API pool `max 2`, worker pool `max 2`, LangGraph
  checkpointer `1` reserved (Phase 6): 5 in total, and `Settings` refuses any combination over
  `db_connection_budget = 5`. Pools use `min_size = 0` and close connections idle for 120 s, so
  an idle process holds no server connection. Supavisor replaces the client's `application_name`
  with `Supavisor` in `pg_stat_activity`, so per-process attribution is not visible server-side
  (checked 2026-10-16); the budget is enforced by pool sizing, not observed per process.
- **Event loop.** psycopg's async mode refuses Windows' default `ProactorEventLoop`, so the API
  (uvicorn `loop="asyncio:SelectorEventLoop"`) and the worker (`asyncio.run(..., loop_factory=
  SelectorEventLoop)`) both run on a selector loop.
- **`127.0.0.1`, not `localhost`.** On this laptop `localhost` tries `::1` first and takes about
  2 s to fall back (measured 2026-10-16: 2.08 s against 0.02 s), longer than ARQ's 1 s connect
  timeout. Redis defaults to `redis://127.0.0.1:6379/0`.
  Enforced for the database tooling, not only documented: `tests/db/target_guard.py` refuses a DSN whose
  host is `localhost` (about 10 s per connection to the Postgres container, 2026-10-30: a suite of a few hundred
  connections looked hung for fourteen minutes).
- **Jobs are JSON, not pickle.** ARQ's serializer is replaced; every payload is a Pydantic model
  dumped to JSON and validated again by the job.
- **Run progress** is a Redis Stream per run (`run:{id}:events`, TTL 7 days, MAXLEN ~1000). The
  API writes `run.queued` before enqueueing; the worker writes the rest. The SSE endpoint replays
  and then follows the stream: SSE `event` is the event type (`run.queued`, `run.started`,
  `step`, `run.completed`, `run.failed`), `id` is the stream entry ID (`Last-Event-ID` resumes
  after it; reconnecting after the final event gets `204`, which stops `EventSource`), `data` is
  the event as JSON. Step events carry `step` (1–15), `name` and `status`
  (`started`/`completed`/`skipped`/`failed`). Step names come from `app/core/pipeline.py`, which a
  test keeps in line with §5.1; step 6 is `research` (`focused_research`/`deep_research`, skipped
  at D0) and step 7 is `run_agents` (`select_agents` then the fan-out).
- **Logs** are JSON lines on stdout, `run_id` bound per run through a context variable,
  ASCII-escaped (a redirected stdout on Windows is cp1252 and ARQ logs `→`). ARQ's own lines
  carry `run_id` too: the worker's `on_job_start` hook binds it from the job ID
  (`fake-run:{run_id}`) inside the job's task, before ARQ logs the job's start. Lines ARQ logs
  before that hook (job expired, undecodable, max retries exceeded) have no `run_id`.

**Authentication (Phase 1 B2, 2026-10-16/17).** The unauthenticated stream guard of chunk A
(fake runs only, `403` otherwise) was removed in the same change that added authentication and
the organisation check, together with its two tests, as this section required.

- **Every endpoint except `/health` needs a signed-in caller** (`401` with
  `WWW-Authenticate: Bearer` otherwise). The token is a Supabase access token, verified **locally**:
  ES256 only (the algorithm is pinned before any key lookup, so `none` and HS256 are refused),
  against the project's public key set (`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`), with
  `exp`, `iat`, `sub`, `aud = authenticated`, `iss = {SUPABASE_URL}/auth/v1` required and
  `role = authenticated`. The API never calls Supabase Auth per request.
- **Key rotation.** The key set is cached (re-read after `jwks_ttl_s`, 1 hour). A token whose
  `kid` the cache does not know triggers **one** refetch before it is rejected, so a rotation
  does not break every request until a restart. That refetch is rate-limited
  (`jwks_min_refetch_interval_s`, 30 s): a flood of tokens with invented `kid`s costs Supabase at
  most one request per interval. A known `kid` with a bad signature is rejected with no refetch.
  If Supabase is unreachable, the cached keys keep serving.
- **Known limitation — the revocation window is 3,600 seconds.** Local verification cannot see a
  revoked session: after a user signs out (or is removed), their access token stays valid until
  it expires. The project's access-token lifetime, measured 2026-10-17 from real tokens issued to
  the E2E users (`exp − iat` = `expires_in` = 3600 s), is that window. Asking Supabase per request
  would close it at the cost of a round trip per call; the API does not, by decision
  (2026-10-16). An open SSE stream is authorised when it opens and runs to the run's end.
- **The organisation check.** Tenant reads and writes run **as the caller**: in one transaction,
  `role` is set to `authenticated` and `request.jwt.claims` to the verified claims, exactly as
  PostgREST does, so row-level security decides; every query also names its `org_id`
  (`Rules.md` P3). A run's organisation is recorded in its first event (`run.queued.org_id`,
  written by the API; fake runs never touch the `runs` table, whose rows can never be deleted).
  Streaming a run needs membership of that organisation, resolved by migration 0003's
  `app.member_org_ids()` under the caller's identity; starting one needs owner or editor
  (`app.has_role`), as `runs_insert` requires. **A non-member gets the same `404` as for a run
  that does not exist**, before any resume logic, so a run's existence is not disclosed across
  organisations. Tests: `backend/tests/db/test_api.py` (merge-blocking with the database suite).
- **Creating an organisation** goes through `app.create_organisation(name)` (migration 0012): the
  caller becomes its owner; it takes the name only. **Accepted limitation (2026-10-16): nothing
  limits how many organisations one user creates** — a thesis project, not a public service.
- **Secrets.** The browser holds only the publishable key and the user's own access token. The
  secret key is read only by local scripts (`backend/scripts/ensure_e2e_users.py`); a frontend
  test fails if it, or any `sb_secret_` value, appears in the built client bundle (`Rules.md` P2).

### Storage per `memory_items` row

**Measured 2026-10-14** by `backend/scripts/measure_memory_storage.py` in CI's database job: GitHub
Actions run 38578508502 at commit `c00371d`, job 115901867221. Conditions: PostgreSQL 17.11 with
pgvector 0.8.7 (`pgvector/pgvector:pg17`, pinned by digest), the real migrations, 10,000 rows,
400-character content, random 768-dimension embeddings (3,076 bytes each; incompressible, like real
ones), after `vacuum analyze`. Runner: the job was labelled `ubuntu-latest`, which at that date
resolved to ubuntu-24.04 per GitHub's runner-images notice; the exact image version is in the job
log, which needs admin access, and was not read. CI has since been pinned to `ubuntu-24.04`.

| Component | Bytes per row |
|---|---|
| Heap (400-character content) | 683 |
| TOAST (the embedding, stored out of line) | 4,147 |
| HNSW index (`m = 16, ef_construction = 64`) | 4,097 |
| GIN full-text index | 510 |
| B-tree `(org_id, brand_id, kind) where not revoked` | 9 |
| Primary key | 43 |
| **Total (`pg_total_relation_size`)** | **9,495** |

The earlier estimate (HNSW about 4,100 B/row, calculated from pgvector's on-disk layout; total about
9,500) is superseded; the measurement agrees with it. At 9,495 B/row, 500 MB holds roughly
52,000–55,000 rows (depending on whether Supabase's MB is 10⁶ or 2²⁰ bytes). The evaluation's worst
case (140 approved runs × 100 items written + 620 seed and relevance-set items, about 14,600 rows)
is about 139 MB. The larger unknowns are LangGraph checkpoints (Phase 6) and any persisted
research findings (Phase 5); both are measured before the evaluation.

**Environment variables**

```
SUPABASE_URL=                 SUPABASE_PUBLISHABLE_KEY=
SUPABASE_SECRET_KEY=          DATABASE_URL=
GOOGLE_API_KEY=               LITELLM_MASTER_KEY=
REDIS_URL=                    SEARXNG_URL=
LANGGRAPH_STRICT_MSGPACK=true
MAX_COST_PER_RUN_USD=2.50
MAX_LLM_CALLS_PER_RUN=20
# EMBEDDING_MODEL intentionally omitted — model IDs live only in config/models.yaml (Rules.md P5)
```

---

## 12. Observability

Every run emits a structured trace: step name, duration, model, tokens, cost, memory hits, decisions taken and why. Logs are JSON, correlated by `run_id`.

The admin dashboard surfaces: cost per run over time, D0/D1/D2 distribution, memory hit rate, agent failure rate, and cap breaches. **The D0/D1/D2 distribution shifting toward D0 as memory accumulates is the visual proof of the thesis.** Put that chart in the viva deck.
