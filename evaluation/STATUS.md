# Evaluation status

Newest first. One short note per step, written as the work runs under the owner's standing
authority of 2026-11-30 (pre-made rulings 1-6; STOP conditions unchanged). Figures come from the
ledger or the committed records, not from memory.

**Strong-tier envelope:** 13 of 54 spent (`scripts/evaluation_generate.py --envelope-status`).

## 2026-11-30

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
