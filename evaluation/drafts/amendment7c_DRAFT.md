# DRAFT: Amendment 7c (A3), for the owner's decision

**Status: DRAFT. NOT REGISTERED.** Written at the owner's request (decision-log 2.69) when round 1
ended, before anything in round 2. Nothing in it applies until the owner rules and it is copied,
as ruled, into `docs/evaluation-plan.md`. The counts below come from
`scripts/a3_first_try_report.py` and the evaluation ledger, not from memory.

---

#### Amendment 7c (proposed): A3's degenerate first tries are cut off and repaired, not timed out

*Pre-registration amendment, proposed [date of ruling], by the project owner, after round 1 and
before round 2. **It is made after round 1's outcomes were seen**, and says so. It changes how A3
is called, identically in every arm; it rests only on properties of the instrument.*

**The evidence (round 1, A3 only; full counts below).** Of 30 A3 first tries, 21 failed at first;
under the current settings 17 of 22 (77 %). 7 A3 `schema_exhausted` invalidations and 1 A3
`client_timeout` invalidation; none left an item missing. Two failure shapes, both on the first try:

* **Repetition loops.** The answer degenerates into a repeating list until the 4096 cap, a 503, or
  the 150 s client timeout. The streamed tails show it: *"…perhaps maybe potentially conceivably
  feasibly…"*, *"…shoes limits footwear limits traffic limits…"*, *"…dfqsdfqsdfqs…"*,
  *`,"channels0"` repeated*, *"…taking it easy taking a breather taking a break…"*. A loop that ends
  at the cap is repaired today; one that ends in a **client timeout** is not, and **invalidates the
  run** (R07 Baseline B attempt 1) though nothing about the infrastructure failed.
* **Objections over the limit.** Valid JSON with 4 to 9 objections where the schema allows 3. The
  repair already quotes the validator's message (`structured_repair@v1`: "The validator reported:
  …"), and in the failing cases the repair repeated the same breach (R10 Baseline B ×2, R07
  Baseline B, R22 Baseline B attempt 1). Context, not part of the amendment: the schema sent to the
  provider drops `maxItems` (`app/llm/schema.py`; sending it returned `400 INVALID_ARGUMENT`), so
  the limit reaches the model only as prose in the prompt ("up to three").

**The amendment (the owner's four points).**

1. **A streaming repetition guard.** On A3's streamed call, the gateway watches the answer as it
   arrives and, when it detects a repetition loop, **aborts the call and treats it as an invalid
   answer**, so the **normal repair path** runs (one repair, Amendment 4 unchanged). It is never
   recorded as `client_timeout`. The row records the cut: outcome `invalid_output`, finish reason
   `repetition_abort`, and the partial capture as for any cut-off (0050).
   *To fix before registration (owner):* the detector and its threshold. A proposal: abort when, in
   the last 2,000 characters of the answer, the most frequent token n-gram (n = 3) covers more than
   60 % of the text, checked every 500 characters, and never before 1,000 characters. **Not yet
   tested:** before registration it must be run offline against every stored A3 tail (it should
   fire on each loop above) and against completed A3 answers (it must fire on none). Completed
   answers are not stored in full today, so that second check needs a sample captured first.
2. **The repair quotes the exact validator error.** The repair prompt carries the validator's
   message verbatim and in full (today the gateway cuts the joined message at 2,000 characters), and
   names the constraint broken (for example *"personas[0].objections has 7 items; the limit is 3"*),
   as a new prompt version `structured_repair@v2` (a released prompt is never edited).
3. **No code-side truncation of content.** The model's content is never cut by code: not the answer
   passed to validation, not the invalid reply carried into the repair turn. The validator message
   (point 2) is not cut either. *Interaction to note (owner):* the repair turn re-sends the invalid
   reply in full; for a loop that ran to the cap that is up to about 32,000 characters of loop. With
   point 1 the guard bounds it, since a loop is cut where it is detected, not at the cap.
4. **Scope.** All arms, from round 2. **Round 1 is unchanged**: every round-1 classification stands,
   including R07 Baseline B attempt 1 (`client_timeout`) and every Amendment 4 invalidation.

**Not changed.** Amendments 2, 4, 6, 7, 7a and 7b; decision-log 2.68 (a first-try failure the
repair fixes is a normal result) and 2.70 (re-run wait). A3's cap 4096, thinking level `low`, 150 s
and streaming stay as they are.

---

## Evidence counts (round 1)

From `scripts/a3_first_try_report.py` (output kept in `C:/BrandverseData/logs/a3_report_final_round1.txt`)
and the evaluation ledger, at the end of round 1. A3 runs in Baseline B and Proposed only.

**A3 first tries: 30, of which 21 failed at first (70 %).**

| Period and settings | Baseline B | Proposed | Total |
|---|---|---|---|
| 9-11 Nov (cap 2048, default thinking, not streamed) | 2 of 5 | 2 of 3 | 4 of 8 |
| 30 Nov (cap 4096, thinking level `low`, streamed) | 10 of 12 | 7 of 10 | **17 of 22 (77 %)** |

**By kind (the 21):**

| Kind | Count |
|---|---|
| Objections over 3, valid JSON (4, 7, 7, 7, 7, 8, 9, 4, 7, 7, 319) | 11 |
| Repetition loop to the 4096 cap | 3 |
| Repetition loop cut by a 503 | 2 |
| Repetition loop cut by the 150 s client timeout | 1 |
| 503 with nothing kept | 1 |
| Reason not kept (11 Nov, before the logs were kept) | 3 |

Every loop seen in text (6) came after thinking level `low`; the earlier period kept no text.

**By input (first tries / failed at first / A3 invalidations):** R13 5/3/2; R19 5/3/0; R10 4/3/2;
R07 5/4/1; R01 2/1/0; R04 2/1/0; R16 3/2/0; R22 4/4/2.

**Repairs:** 10 succeeded, 7 failed. **A3 invalidations (`schema_exhausted`, Amendment 4): 7** on
four inputs (R13 Proposed ×2 on 11 Nov; R10 Baseline B ×2; R07 Baseline B ×1; R22 Baseline B ×1,
R22 Proposed ×1). **Plus one A3 `client_timeout` invalidation** (R07 Baseline B attempt 1), the
case point 1 would turn into a repair. No item ended missing because of A3; every A3-affected item
settled as a result within its allowed attempts.
