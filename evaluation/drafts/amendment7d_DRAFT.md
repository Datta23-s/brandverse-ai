# DRAFT: Amendment 7d (PRD step 9's strategy fields), for the owner's decision

**Status: REGISTERED 9 December 2026 as drafted (decision-log 2.82; docs/evaluation-plan.md). The registered text there binds; this file is the record of the draft.** The code
exists behind a switch (`Settings.amendment_7d`, default off) so it can be tested first; round 1
and its remaining regenerations run with the switch off. Counts come from the evaluation database
(read-only) and the 7c captures, not from memory.

---

#### Amendment 7d (proposed): the strategy stores channels and messaging pillars; persona channels are required

*Pre-registration amendment, proposed [date of ruling], by the project owner, during round 1's
approvals and before round 2. **It is made after round 1's outcomes were seen**, and says so. It
changes what the strategy step produces, identically in every arm that has one.*

**The evidence.** The approver rubric's C3.1 asks the strategy for a positioning, at least one
channel and at least one messaging pillar. PRD step 9 ("Campaign Strategy") lists the same three
outputs. Round 1 (24 current strategies, counts only): positioning 16, channels 0, messaging
pillars 0. Of the owner's 36 non-approvals, 30 cited C3.1. The strategy node
(`backend/app/orchestrator/nodes.py`) stored positioning, claims, persona ids, market, gaps,
injection and necessity: step 9's channels and pillars were never implemented. The review packet
showed everything that existed (decision-log 2.81: a generation gap, not an instrument defect).

**Persona channels (item b), the exact place they were lost.** `backend/app/agents/personas.py`,
`_RawPersona.channels: list[str] = Field(default_factory=list, max_length=3)`. A field with a default
is not in Pydantic's JSON-schema `required`, so the provider schema (`app/llm/schema.py`) asks only
for `summary`. The model writes summary, jobs and objections and stops before the last optional
field: 17 of the 20 raw A3 answers captured for 7c have no `"channels"` key, and the 3 that have
one are empty or broken. The default fills `[]` and the reply validates. Round 1: 23 of 23
personas have empty `channels`, although `a3_personas@v1` asks for up to three, and 23 of 23
summaries do name where the persona discovers products.

**The amendment.**

1. **(a) The strategy step stores channels (at least 1) and messaging pillars (at least 1) as
   structured, schema-checked fields.** A1's one call returns them with the positioning, under
   `a1_positioning@v3` (v2's rules word for word, plus two: a channel is a place and says nothing
   about the product; a pillar rests on the listed claims or the differentiators and adds no product
   fact). Both are required lists of 1 to 3 with no default, so a reply without them fails
   validation and is repaired once (`structured_repair@v2`), like any invalid reply. **No call is
   added to any arm.** The strategy stores `channels` and `messaging_pillars`.
2. **(b) Persona `channels` is required with at least one item** (`_RawPersona7d`). The prompt is
   unchanged (`a3_personas@v1` already asks for them).
3. **(c) The review packet shows the new fields in their own section**, "4. Channels and messaging
   pillars" (layout v2, 11 sections). A queue uses one layout for every packet: round 1's remaining
   10 keep layout v1, as the other 28 saw it; round 2's queue is built with `--layout v2`.
4. **(d) Scope.** Every arm with a strategy step (Proposed and Baseline B), from round 2's first
   call. Baseline A stays a single call by design and shows "Not produced" in the new section, as it
   does for positioning. Round 1 is not re-run. The switch is set in the evaluation worker's
   environment from round 2 only.

**What it does not do.** It does not touch round 1's records or decisions (2.81: they stand). It
does not change A2, A6, A7 or the gates. The rubric is unchanged: C3.1 is judged as written.

**Risks, stated.** A required field can be answered with filler; the approver judges the content.
Two required lists make A1's and A3's answers slightly longer (A3's cap is 4096, A1's 1024; A1's
answer adds at most 6 short strings). Repairs may rise; each is a logged call within the run cap.

---

#### Test before registration (owner, 2.81 item 4)

5 dev runs on tuning brands, outside the evaluation database and budget, Standard tier only, switch
on. **Pass:** 5 of 5 strategies with at least 1 channel and at least 1 pillar, AND every persona in
those runs with non-empty channels (the owner's "23 of 23 style" check). **If it fails: report,
change nothing.** Result: see the section below, filled in when the test has run.

**Result (5 December, `scripts/amendment7d_dev_test.py`; record
`evaluation/drafts/7d_test/result_20261205T043543Z.json`): PASS.** 5 of 5 strategies with at least 1
channel and 1 messaging pillar (each had 2 and 2); 7 of 7 personas with non-empty channels (3
each). Every answer valid on the first try (no repair); 11 Standard calls (10 answered, 1 provider
503 retried), no strong call, throwaway database `brandverse_7d_test`, development budget.

*How the test was run, stated:* the two agents 7d changes (A1, A3) called exactly as the pipeline
calls them, on 5 SYNTHETIC products (pseudonymous, one per tuning-brand sector: T01, T03, T05, T07
regulated, T09), because the tuning brands have no researched products and a full run needs live
research; A3 was shown no evidence titles. The strategy node's storing of the fields is proven
offline (`tests/test_amendment7d.py`). An earlier attempt the same morning made no call: the new
database was not yet listed in `config/dev_budget.yaml` and every call was refused at admission
(record `result_20261205T043455Z.json`).

*Seen in the answers, for the owner (not part of the pass rule):* channels and pillars are concrete
("transit ads on buses", "Monsoon protection for daily commutes"). Two pillars stretch the claims
the way positionings already did in round 1: "Great chocolate taste" (the claim is only "available
in chocolate flavour") and "better sleep" (no efficacy claim). A6 is NOT shown channels or pillars
under 7d as drafted (`copywriter.py` reads only `strategy.positioning`), so they cannot leak into
the copy; it also means the copy is not built on them. **Open point for the owner:** whether A6
should be shown the pillars is outside the four items ruled, and is not in this draft.
