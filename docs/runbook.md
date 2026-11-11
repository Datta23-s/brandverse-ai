# Runbook

Operational steps. A step here is a convenience; where a mistake would cost an evaluation run, the
CONTROL is a refusal in code, and the step says so.

## Starting the evaluation worker

```
EVALUATION_RUN=true
PIPELINE_AGENTS=real
RESEARCH_SNAPSHOT_DIR=C:\BrandverseData\evaluation-snapshot   # REQUIRED: the recorded snapshot
RESEARCH_STEP_TIMEOUT_S=900        # REQUIRED, 60 to 1140 s
WORKER_JOB_TIMEOUT_S=1800
MAX_LLM_CALLS_PER_RUN=20           # registered; not below 19 in production (start-up check)
```

- **The worker also refuses to start** without `RESEARCH_SNAPSHOT_DIR` naming a directory that holds
  `committed.jsonl` (`Settings`, decision-log 2.52). Without a snapshot the pipeline installs a
  research function that refuses live search, and every D1 and D2 run (Baseline B and the Proposed
  arm) fails; this used to be a line in this list and is now a refusal.
- **The worker refuses to start** unless `RESEARCH_STEP_TIMEOUT_S` is set inside the range
  (`Settings.research_timeout_range_s`: 60 s up to the job timeout minus the sequential model calls
  that follow research, 1800 - 11 x 60 = 1140 s). The refusal is the control; this list is not
  (decision-log 2.39, owner 6 November 2026).
- The same refusal applies to `ENVIRONMENT=production` with real agents.
- Evaluation calls count against `config/evaluation_budget.yaml` (960 = 660 + 300, report at 800)
  for the databases listed there, never against the development ceiling.
- On AC power only for any timed job (a sleeping laptop failed the runs of 5 November).
- The strong tier is 20 requests a day: the regulated runs that need 18 to 24 are scheduled over
  two days by hand.

## Generating the evaluation campaigns (`app/evaluation/generation.py`)

- **Generation is in three ROUNDS, one per campaign position, each with all three arms of every
  request adjacent in the registered order** (owner, 7 November 2026): `round:1`, `round:2`,
  `round:3`. This keeps the interleaving ruling: a provider outage lands across arms, never inside
  one. **In plain words: generation of round 2 cannot begin until every round 1 Proposed campaign
  has been approved or rejected by a human, and round 3 likewise.** Memory is written on approval
  (Rules.md T6), campaign N+1 reads it, and the approver is a person. The driver REFUSES the whole
  of `round:2` and `round:3` (Baselines included, because splitting a round would lose the
  adjacency) until `Runner.decided("proposed", N-1)` is true; the refusal is the control, this
  paragraph is not. **The approval sittings are the serialising step of the entire evaluation**:
  plan the days around them, not around compute. The slower schedule is accepted.
- **A run that does not settle stops the batch.** If a run is still not at an outcome after the
  Runner's wait, the attempt is recorded as `interrupted` and the batch STOPS for the owner; nothing
  is started beside it (a second run would double every count). Resuming checks that run first.
- **A re-run links to the run it replaced** (`runs.supersedes_run_id`, set by the backend at
  insert), and a run's pages fetched, facts and decision inputs are written when it parks, not
  only when it ends (migration 0048). Nothing the analysis needs lives only in the checkpoint.
- **The re-run cap (2) counts provider outages only.** A harness that is killed (power, a crash, a
  closed terminal) is recorded `interrupted`, listed in the report, its calls stay in the ledger,
  and it does NOT use the cap up: our own infrastructure dying is not a property of an arm. A third
  infrastructure failure of one campaign stops the batch and comes to the owner.
- Resume after any kill is the same command; the checkpoint file is the record. Never delete it.
- **PLANNING THE WEEK: B07 ALONE MAKES TWO ROUNDS ON ONE DAY IMPOSSIBLE.** B07 (the regulated
  brand) has one request per round, so **3 regulated runs per round** (one per arm), and each uses
  the strong tier for its claim extraction, whose quota is **20 requests a day** (reset 00:00
  Pacific) against a **worst case of 6 calls per run** (3 drafts, each a call and its repair). One
  round is therefore up to 18 strong calls, which is most of a day; **two rounds in one day need up
  to 36 and cannot happen.** The driver enforces this: it refuses to start a regulated run unless
  the day's quota has room for that run's 6, and stops the batch with the reset time
  (`app/evaluation/strong_tier.py`). **If the schedule slips, catching up by doubling rounds in a
  day is NOT available.** Plan B07's three rounds on separate days, at least 3 days in the worst
  case for its 9 runs, and put them first in the week's plan, not last. Up to 54 strong calls are
  approved for the whole of B07 (decision-log 2.63).

## The scope: 8 brands x 3 campaigns (settled 9 November 2026)

R26 to R30 were never recorded and the deadline passed: **B09 and B10 are EXCLUDED** and the run
order is re-registered as **24 requests, 72 runs** (`evaluation/run_order.yaml` Registration 2;
`schedule.EXCLUDED_BRANDS`; decision-log 2.56). Generation runs that order and nothing else.

- **Do not run a request of B09 or B10.** Replay is keyed by query, a miss raises `SnapshotMiss`,
  and that is not an infrastructure kind, so such a run would end as the arm's own failure and be
  counted as a result.
- Reversing it (if the search engines ever recover and R26 to R30 are captured) is the same
  procedure in the other direction: a new dated registration, never an edit, and only before the
  first evaluation call.
- **If recording ever resumes, fix the backup first:** the session of 7 November ended with
  `UnsuitableBackupDestination: cannot tell which physical disks the store and the destination are
  on`, so a session that committed data would not have been backed up (decision-log 2.56).

## The 16 November rating sitting (rubric amendment A2, section 2; non-negotiable)

1. **Joint calibration first (about fifteen minutes).** Both raters score **three campaigns
   together**, discuss where they differ, then score the **45 independently, in silence**. The three
   calibration campaigns are **excluded from the kappa**; the kappa is computed on the 45.
2. **Own hand.** Each rater writes their own scores on their own paper sheet, in their own hand.
3. **Photographed.** Every sheet is photographed before anyone leaves the room.
4. **Literal transcription.** The analysis is transcribed from the photographs exactly as written.
5. **No AI tool touches rater output at any stage, for any purpose, including tidying, reading
   handwriting or checking arithmetic.** The 6 November round was verbal and processed by an AI tool,
   so it has no primary record; this sitting is the kappa of record and has to withstand a reader
   asking where the numbers came from.
6. If originality floors across all three arms, report it as a finding about the system's output,
   not as a rating result (A2, section 4).
