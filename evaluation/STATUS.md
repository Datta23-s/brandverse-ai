# Evaluation status

Newest first. One short note per step, written as the work runs under the owner's standing
authority of 2026-11-30 (pre-made rulings 1-6; STOP conditions unchanged). Figures come from the
ledger or the committed records, not from memory.

**Strong-tier envelope:** 14 of 54 spent (`scripts/evaluation_generate.py --envelope-status`).

## 2026-12-09

- **Amendment 7d registered as drafted** (owner's ruling, decision-log 2.82; `docs/evaluation-plan.md`),
  docs-only commit before any 7d code. Applies from round 2's first call, to Proposed and Baseline B;
  round 1 not re-run. The code stays behind `Settings.amendment_7d` (off) and is not yet committed in
  this docs commit. Owner's next step: present the remaining 10 round 1 campaigns (7 awaiting, 3 re-runs).

## 2026-12-05

- **Both sittings worked (4 Dec, 18:26-19:07 UTC); audit logs committed.** 38 decisions recorded,
  every one `recorded: true`; the evaluation DB holds 38 approvals (agree). Per blind label only
  (no arm figures until all 24 are final, 2.77):
  - **14 final** (approve or reject): C01-01, 03, 04, 05, 06, 07, 08, 09, 12; C02-01, 04, 06, 08, 09.
  - **7 awaiting the owner's final decision** on their round-2 draft (no rounds left: approve or
    reject only): C01-02, C01-10, C01-13, C02-02, C02-03, C02-05, C02-07.
  - **3 runs FAILED during the revise regeneration**: C01-11, C01-14, C01-15. All three:
    `circuit_breaker`, infrastructure kind `provider_unavailable` (3 consecutive Gemini 503s,
    18:55-18:58 UTC). **No registered rule covers an infrastructure failure inside a revision
    round** (the attempt and re-run rules are written for generation). STOPPED for an owner
    ruling; nothing retried, no evaluation data changed.
- **Pages opened more than once** (ruling B): C01-04 12 times (includes the 409 and the 2 Dec
  outage); C01-02 4; C01-11 3; opened twice: C01-01, 03, 05, 07, 08, 09, 10, 13; C02-01, 02, 03,
  05, 07, 08, 09 (a revised draft is a fresh open).
- **Round 2 is blocked** until all 24 are final (T6 needs every position-1 Proposed decided, and
  the 3 failed runs must be ruled first).
- **Re-runs done (ruling 2.80):** C01-11, C01-14, C01-15 continued from their checkpoints and
  parked `awaiting_approval` (new drafts; 2, 1 and 3 model calls). Two queueings before that made
  no call (JSON serializer; a stale in-memory breaker), recorded in `revision_reruns.jsonl`.
  Also: local CI's `uv sync --locked` had removed the `embeddings` group, so the worker could not
  start; restored with `uv sync --locked --group embeddings`.
- **HOLD (owner, 5 Dec): no final decisions; C3.1 diagnosed first.** Review page stopped.
  Read-only, counts only across the 24 current strategies: positioning 16; channels 0 (no
  strategy field exists; 2 text matches were "display" as in screen); messaging pillars 0 (no
  field exists; 2 matches were a shoe part, "Hyper Pillars"). 23 personas in 16 campaigns: jobs and
  objections 23/23, the `channels` list 0/23, but every summary names where they discover (23/23).
  Classification: **generation gap** (PRD step 9 "Campaign Strategy: positioning, channels,
  messaging pillars" is not implemented; the strategy node stores positioning + market only).
  Waiting for the owner's ruling.
- **Owner ruled (2.81):** round 1 stands; C3.1 gap recorded (does not distinguish arms on Gate 3;
  T1.1 rejections valid); the remaining 10 are presented once a fix plan is registered.
  **Amendment 7d DRAFTED, not registered** (`evaluation/drafts/amendment7d_DRAFT.md`), built
  behind `Settings.amendment_7d` (off). Persona channels were lost at `_RawPersona.channels`'
  `default_factory` (optional in the provider schema). **Dev test: PASS** (5/5 strategies with
  channel + pillar; 7/7 personas with channels; 11 Standard calls in `brandverse_7d_test`, dev
  budget).
- **Memory test, arm-free:** 14 of 24 final (2 approved, 12 rejected), 10 open. A rejected campaign
  writes no memory (0 of 12), so a position-1 Proposed campaign that ends rejected BLOCKS its
  brand's round 2 under the sequence-integrity rule (2.53). The Proposed count is computed sealed
  and reported after the 24th decision.

## 2026-12-01

- **Queue REDRAWN (2.77):** seed 20261201 superseded before any decision (the owner was told a
  label-parity pattern); approvals confirmed 0. **Seed 20261202, attempt 1: identifier scan PASS,
  label-to-arm check PASS.** Only verdicts are reported until all 24 decisions are in; full
  reports sealed outside the repository. Live page: `serve --seed 20261202 --worker`.

- **Real approval queue built** (2.76): seed 20261201, 24 campaigns in 2 sittings (15 + 9), no
  identifier in any packet; label-to-arm check PASS (aggregates only) with one disclosed weak cue
  (odd/even split by chance). Dry-run fixes in (arm required with "I could not tell", gate required
  for revise/reject); audit trail `approval_20261201.opens.jsonl` / `.decisions.jsonl`, committed
  after each sitting. Approver: Datta Sable, through the harness's stand-in approver ids. 0
  approvals in the evaluation DB so far. **Next: the owner's sittings** (review page with worker).

- **AMENDMENT 7c REGISTERED: `f7b4b58`** (docs/evaluation-plan.md; decision-log 2.75); **implemented:
  `434c44a`** (structured_repair@v2 names the broken limit and is logged on every repair row; the
  repair re-sends the first 4,000 chars; maxItems never sent; no cutting after the reply). The
  repetition guard is DROPPED (three tests: underpowered, unmeetable, valid answers flagged); loops
  still run to the 4,096 cap in round 2. Applies from round 2's first call, all arms; round 1 stands
  under 7/7a/7b; A3 reported per round, never pooled. #19: no fix (blind human review is the check).

- **Owner ruled on 7c: conditionally approved, not registered** (decision-log 2.71). Order:
  offline guard test (6 loops + complete A3 answers; pass = all 6 caught, no normal answer
  flagged; report before changing any threshold) → register with the results → build (guard,
  repair prompt v2, repair cut at the guard's cut-off or 4,000 chars) → CI → commit hash here,
  all before round 2's first call. Round 2 also needs a human decision on each of the 8
  position-1 Proposed campaigns (T6).
- **Guard test 1** (rules `9c6058b` fixed first; 20 Standard captures, dev scope): 6 of 6 round-1
  loops caught; 2 "stop" captures flagged, both loops (owner: correct catches; "normal" = genuine,
  2.72). **Test 2 prepared, NOT run** (a609afb): under the genuine rule fixed before capturing,
  set 1 has 9 genuine answers of 356-648 chars, **none long** (#19 leaked reasoning into its
  objections). 10 long genuine answers in 30 calls looks unreachable; reported before spending
  the calls. Owner: test 2 not run; new pass rule (2.73).
- **Guard test 3: FAIL, stopped, nothing tuned** (2.73). Longest valid A3 answer: 3,908 chars with
  observed item lengths (326 JSON + 720 summaries + 2,862 items); the validator allows more (it
  does not bound item length). 13 synthetic valid answers (2,426-3,249 chars): 6 flagged, all by
  the REPEATS rule (the 3 legal-repetition cases and 3 plain long ones). 7c NOT registered.
  #19 logged as a separate A3 failure (reasoning leaked; validator rejected it only for 5
  objections). **Waiting for the owner.** Blind review tool: next, on the owner's word.
- **Blind review tool built and dry-run** (2.74; 6bfe8f4, c79d7af): fixed 10-section packets,
  identifiers stripped, seed 20261201, key never read, confirm step, real API as approver, arm
  inferred recorded (API extended, tested). Dry run on throwaway `brandverse_review_dry` with 2
  dummies: no identifier in either packet, **0 approvals written**; both rendered packets sent to
  the owner. **Nothing written to the evaluation DB.** Next, on the owner's OK: `build` on the
  evaluation DB (24 campaigns, 2 sittings), then the owner's sittings. **Approvals:** owner chose the blind queue (rubric §2); the
  sheet and a decision tool are to be built next.

- New session. Yesterday's last retry of R22 Baseline A ended with the session before its worker
  started (empty log; checkpoint ends with R22 Proposed parked; no attempt begun). Docker and
  bv-pgtest restarted (start only); DB consistent: 38 runs, 241 calls, 11 strong, none queued. On
  mains power. Driver started for R22 Baseline A, the last item of round 1, with nothing else
  running (the two start-up stalls of 30 Nov came while other work loaded the machine).
- **ROUND 1 COMPLETE: 24 of 24.** Worker ready at once; R22 Baseline A `787ab11f`
  `awaiting_approval` (4 calls, all ok; no A3). No item missing (R04 Baseline A settled on its
  allowed extra attempt). Calls 245 non-refused in the evaluation DB, 11 strong; envelope 14 of
  54. **Next (owner):** the Amendment 7c draft with the evidence counts
  (`evaluation/drafts/amendment7c_DRAFT.md`), sent before anything in round 2.

## 2026-11-30

### A3 first tries, per input (owner, 2026-11-30; `scripts/a3_first_try_report.py`)

**Stop rule (replaced 30 Nov, decision-log 2.69):** stop and report only if (a) an item ends
**missing** (every allowed attempt invalidated), or (b) A3 invalidations appear on **2+ new inputs
after R07**. (The earlier rule, "an item uses its last allowed re-run because of A3
schema_exhausted", stopped round 1 once, on R07 Baseline B, and is retired.) No A3 amendment in
round 1 (2.68). **When round 1 ends, before round 2:** draft, not register, Amendment 7c for A3
and send it with the evidence counts.
R13 Proposed (11 Nov) and R10 Baseline B (today) had used their last re-run before the rule was
set and are counted as already reported.

**RUNAWAY LOOPS, SHOWN (the streamed tails):** two A3 first tries degenerated into repetition until
the 4096 cap, each answered correctly by its repair:
* R19 Proposed `58b30500`: 4079 tokens, 31,961 chars (about 8 chars/token), tail *"…perhaps maybe
  potentially conceivably feasibly plausibly practicably usefully practically…"*;
* R10 Proposed att 1: 4079 tokens, 27,630 chars, tail *"…shoes limits footwear limits traffic
  limits daily"*.

| Input | A3 first tries | Failed at first | Reasons | A3 invalidations |
|---|---|---|---|---|
| R13 | 5 | 3 | Proposed att 1, 2: not in kept logs (11 Nov, old cap); B-B att 1: provider_unavailable | Proposed att 1, 2 (known) |
| R19 | 5 | 3 | B-B att 3: not in kept logs (11 Nov); B-B att 4: objections 4 > 3; Proposed: runaway at cap | none |
| R10 | 4 | 3 | B-B att 1, 2: objections 7 > 3 (call and repair); Proposed: runaway at cap | B-B att 1, 2 (known) |
| R07 | 5 | 4 | Proposed: 503 after a garbage loop (*"…dfqsdfqs…"*, 5,350 chars); B-B att 1: client_timeout during an adverb runaway (1,364 chars in 150 s); B-B att 2, 3: objections 7 > 3 | **B-B att 2 (new)** |

**STOPPED 30 Nov, 12:58 UTC, on the owner's stop rule:** R07 Baseline B used its **last allowed
re-run** (attempt 3, `43c21570`) because attempt 2 (`144b8c75`) was A3 `schema_exhausted`
(attempt 1 `5b814438`: A3 `client_timeout`). Attempt 3 settled as a result (`awaiting_approval`;
its A3 first try broke the objections limit again, the repair fixed it). It was not killed
mid-run (a killed attempt is `interrupted` and uncounted); the driver's own halt stopped the batch
when the item settled. **11 of 24 items done** (checkpoint); next would be R07 Baseline A, then
R01. New inputs with A3 invalidations: 1 (R07), threshold 2. Calls: 149 non-refused in the
evaluation DB, 11 strong (envelope 14 of 54). **Owner ruled (2.69): continue round 1.**

**Per item since the restart (newest last):**
- R07 Baseline A `a34819a9`: `awaiting_approval` (Baseline A runs no A3). R07 complete, 12 of 24.
  Stop signals: none (new inputs with A3 invalidations after R07: none).
- R01 Proposed `668846a4`: `awaiting_approval`; A3 first try ok (R01: 1 first try, 0 invalid).
- R01 Baseline A `79328c21`: `awaiting_approval` (no A3). 14 of 24. Stop signals: none.
- R01 Baseline B `72ab78a8`: `awaiting_approval`; A3 first try invalid, *objections 9 > 3*,
  fixed by the repair. R01 complete: 2 A3 first tries, 1 invalid, 0 invalidations. 15 of 24.
  Stop signals: none.
- R04 Proposed `9c700617`: `awaiting_approval`; A3 first try invalid, *objections 4 > 3*, fixed by
  the repair. 16 of 24. Stop signals: none.
- R04 Baseline B `1f7661b3`: `awaiting_approval`; A3 first try ok. 17 of 24. Stop signals: none.
- R04 Baseline A attempt 1 `05784e8a`: invalidated `provider_unavailable` (3 consecutive 503s on
  A7's Standard extraction, breaker opened; Amendment 2); re-run `afdba260` started. Not A3.
- **STOPPED 30 Nov 13:02 UTC on stop rule (a): R04 Baseline A ENDS MISSING.** All three allowed
  attempts invalidated on infrastructure, all inside one provider outage, about 2 minutes apart:
  att 1 `05784e8a` (13:00:27) `provider_unavailable`, 3 consecutive 503s on A7's Standard
  extraction, breaker; att 2 `afdba260` (13:00:43) `client_timeout`, A7's Standard extraction
  (60 s, not streamed) after a 503 on the copy call; att 3 `518c6c2a` (13:01:50)
  `provider_unavailable`, 3 consecutive 503s at step 10, breaker. The driver escalated it and
  re-ran nothing. **Not A3.** 17 of 24 settled, R04 Baseline A missing; not started: R16 ×3,
  R22 ×3. Calls: 190 non-refused in the evaluation DB, 11 strong (envelope 14 of 54).
- **Owner ruled (decision-log 2.70):** R04 Baseline A gets ONE extra attempt, not before 13:32:32
  UTC (last 503 + 30 min); if it fails on infrastructure the item is missing. Allowance written to
  the checkpoint 13:13 UTC (corrections seq 10, 11). **New operational rule:** a re-run waits 15
  minutes after an infrastructure invalidation (driver 35cbbba, tested). Round 1 resumes: R04
  Baseline A's extra attempt (after its wait), then R16 and R22.
- R04 Baseline A extra attempt `31cd4b31`: started **13:32:32 UTC exactly** (the allowance's
  not_before), `awaiting_approval`, supersedes `518c6c2a`. **R04 complete: a result, not missing.**
- R16 Proposed `fbd4caf0`: `awaiting_approval`; A3 first try ran into a loop (*`,"channels0"`
  repeated*, 7,233 chars kept) and was cut by a 503; the retry answered. 19 of 24. Stop signals:
  none (new inputs with A3 invalidations after R07: none).
- R16 Baseline B `82de100d`: `awaiting_approval`; A3 first try ran away to the cap (23,576 chars,
  *"…taking it easy taking a breather taking a break pausing stopping"*), the repair answered.
- R16 Baseline A `ebb7c841`: `awaiting_approval` (no A3). **R16 complete:** 3 A3 first tries,
  2 failed at first, 0 invalidations. 21 of 24. Stop signals: none.
- R22 Baseline B attempt 1 `ca713c8c`: invalidated `schema_exhausted` (A3, *objections 8 > 3*,
  call and repair; Amendment 4). **R22 is the first new input after R07 with an A3 invalidation:
  1 of the 2 that stop rule (b) needs.** The re-run waits 15 minutes (rule 2.70).
- R22 Baseline B attempt 2 `c886be1a`: started 13:56:22 (after the 15-minute wait),
  `awaiting_approval`; A3 first try *objections 7 > 3*, fixed by the repair. 22 of 24. Stop
  signals: none (new inputs after R07: R22 only). Left: R22 Proposed, R22 Baseline A.
- **HELD 14:10 UTC: the laptop is on battery (45%, discharging).** The restart's worker stalled
  after "database reachable" and never became ready (driver gave up after 210 s; no attempt begun,
  checkpoint and DB unchanged). Its orphaned process was stopped. Same rule as this morning: no
  model call on battery. **Plug the laptop in**, then the next step is exactly:
  `cd backend && uv run python -u -m scripts.evaluation_generate --wave round:1` (runs R22
  Proposed and R22 Baseline A), then fill the 7c draft's counts and send it.
- Plugged in; worker ready at once (14:12). R22 Proposed att 1 `51b7841a`: `schema_exhausted`
  (A3, *objections 7 > 3*, call and repair); att 2 `b38bb797` started 14:31:10 (after the
  15-minute wait), `awaiting_approval`; its A3 first try had **319 objections** (a loop inside a
  JSON list), fixed by the repair. R22 still the only new input after R07 with A3 invalidations.
  23 of 24. Left: R22 Baseline A.

- **Round 1 resumed: 9 of 24 settled, then the driver's halt rule stopped it** (a new
  invalidation is read before the rest). R19 under Amendment 7b: Baseline A re-run `4323a43f`
  (supersedes `10659afa`), Baseline B extra attempt `1e054775`, Proposed `58b30500`: all
  `awaiting_approval`, A7 extraction on the Standard tier `ok`, **0 strong calls**. R10 Baseline B:
  attempts 1 and 2 `schema_exhausted` (A3: *"personas.0.objections: at most 3 items, not 7"*,
  call and repair alike, complete JSON, finish `stop`, about 110 tokens: a content violation, not
  truncation and not the stream), attempt 3 `5a7264eb` `awaiting_approval`. Classified under
  Amendment 4 (A3 repair-exhausted invalidates); within the re-run cap. **Observation, not a
  ruling:** since thinking level "low", 5 of 9 A3 calls were invalid at first (4 on the R10
  input). Worker log kept in `C:/BrandverseData/logs/`. **Next:** restart the driver for the rest
  of round 1.

- **Amendment 7b registered and built; 0050 on the evaluation DB.** 7b registered f91c509 (before
  code; "owner delegated this decision on 2026-11-30"), implemented 683cb13: the evaluation worker
  sets `CLAIM_EXTRACTION_TIER=standard` and closes the strong tier; the setting is refused outside
  an evaluation worker. The provider-unavailable streaming gap is fixed (dc70980). 0050 applied to
  `brandverse_evaluation` (67183e6; dry run clean, 0 of 62 rows touched). **Next:** remote CI on
  683cb13, then resume round 1: 21 of 24 items remain (R19 ×3, then R10, R07, R01, R04, R16, R22).
  R20/R21 are positions 2 and 3 of B07: rounds 2 and 3, which need the human decisions on every
  position-1 Proposed campaign first (Rules.md T6).

- **Retest 2 (streamed) FAILED → Amendment 7b** (pre-made ruling 4). Laptop back on mains. A 503
  "high demand" arrived mid-stream after 143.1 s (`provider_unavailable`); envelope 14 of 54
  (corrections seq 8). Defect found: the stream's partial capture was not recorded on the
  provider-unavailable path; fixing it. **Next:** register Amendment 7b (claim extraction on the
  Standard tier for every arm), implement, CI, push; apply 0050 to `brandverse_evaluation`; resume
  round 1.
- **Corrections seq 4 applied** (642a0c7, seq 7): `10659afa` invalidated as `instrument_defect`
  in the checkpoint and its `runs` row (previous status kept); R19 Baseline B has its one extra
  attempt. Checkpoint copied to `backups/` first.

- **Rulings 1-3 done.** 69a18b4 pushed. Zero-call diagnosis: the 29 Nov smoke call ended
  `length` at 4082 output tokens (3929 reasoning, 153 answer): truncated, not passed. No raw output
  text survives anywhere (decision-log 2.66); checkpoints show the strong extraction of `08503417`
  broke at JSON column 224 and A3 of `7d2bf797` at column 6214 (suggestive of a runaway, not
  shown). Streaming with cut-off capture built (1de3804, migration 0050), pushed d380dac; remote CI
  green on all four jobs.
- **Next:** one retest of the strong claim extraction (14 of 54), then PASS → resume round 1, or
  FAIL/loop → Amendment 7b (claim extraction on the Standard tier for every arm).
- **HELD: the laptop is on battery at 10%.** No model call is made on battery: a machine that
  dies mid-call spends the call without writing its record, and the throwaway database that held
  the row is recreated by the next smoke run. Zero-call preparation continues meanwhile. **Plug
  the laptop in** and the retest runs next.
- **Zero-call preparation found two things round 1 needs before it can resume** (whatever the
  retest shows):
  1. Migration **0050** applied to `brandverse_evaluation` (rolled-back dry run, then apply, as for
     0049). Without it every ledger write fails: the `partial` column does not exist there.
  2. **Corrections seq 4 applied** (it is still marked `applied_to_checkpoint: false`):
     `10659afa` is recorded `parked` in the driver's checkpoint and `awaiting_approval` in `runs`,
     so the driver treats it as done and would not re-run it; R19 Baseline B has 3 invalidated
     attempts and no allowance event, so the driver would escalate it again. Needed: an
     owner-ruling-only `reclassify` checkpoint event (instrument_defect), the `runs` row marked
     failed with the ruling and its previous status kept, and an `allowance` event (1) for
     R19 Baseline B. No approval exists on `10659afa`'s campaign; the rating sheet selects by run
     status, so the update removes it from rating, as the ruling intends.
