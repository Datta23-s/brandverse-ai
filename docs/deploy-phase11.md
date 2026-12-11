# Phase 11 — Production deployment runbook (scaffolding)

Status: **scaffolding only**. The build config (`frontend/vercel.json`) and this runbook are the
engineering parts of Phase 11 that need no secrets and no live services. **Everything that creates
an account, holds a secret, or publishes is OWNER-GATED** (`Rules.md` P1/P2, C0) and is listed under
"Owner-gated steps" below — Claude does not perform any of them, and the seeded demo *data* cannot
be created until a real campaign has been approved (that is the dissertation data; `Phases.md`
Phase 11, decision-log 2.81/2.82).

Free tiers only (`Rules.md` C0). Nothing is paid.

## What the public deployment is, and what it is NOT

On a zero-cost stack the worker, Redis and SearXNG run on the developer's laptop; no free cloud host
can reach them without exposing them (`Phases.md` Phase 11, "Limitation, stated plainly"). Therefore:

- The public URL (Vercel) serves the **frontend** with a **seeded, read-only demo path**: one real
  campaign produced earlier, with its evidence, approval and cost logs. A clean device can walk it
  with **no laptop service running**.
- The **live pipeline** (generate a new campaign) is demonstrated from the laptop only, and that run
  is the one in the recorded fallback video.

## Build config (committed, no secrets)

- `frontend/vercel.json` — framework `nextjs`, `npm ci` / `npm run build`, and baseline security
  response headers (nosniff, DENY framing, HSTS, referrer policy). No env values, no secrets.
- Vercel dashboard settings the owner sets (not committable):
  - **Root Directory:** `frontend` (this is an npm workspace; `package.json` → `workspaces:
    ["frontend"]`). Vercel installs the workspace from the repo root.
  - **Plan:** Hobby (free).
  - **Node:** 22 (`package.json` → `engines.node >= 22`, `.nvmrc`).

## Environment variables (templates already committed; fill at deploy time)

Values are set in the platform's env-var store and a git-ignored local `.env`, never in git
(`Rules.md` P1). The templates list every variable:

- Frontend (Vercel project env), `frontend/.env.example`: `NEXT_PUBLIC_API_URL`,
  `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. **Publishable key only** — the
  app refuses to start with a secret key and the bundle scan (`test:bundle`) fails the build if one
  leaks (`Rules.md` P2).
- Backend/laptop stack, root `.env.example`: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`,
  `SUPABASE_SECRET_KEY` (backend only), `DATABASE_URL`, `GOOGLE_API_KEY`, `LITELLM_MASTER_KEY`,
  `REDIS_URL`, `SEARXNG_URL`. Model IDs live only in `config/models.yaml` (`Rules.md` P5).

## The seeded read-only demo path (contract)

The demo path shows a completed campaign **read-only** — no generation, no approval controls, no
write. It is served from a seeded demo organisation holding one already-approved campaign and its
evidence, approval and cost logs. **The demo campaign is NOT fabricated here:** it is an export of a
real round-1 campaign the owner has approved, seeded into the demo org after approval. Until an
approval exists, there is nothing to seed, so this step waits on the owner's approvals
(decision-log 2.81/2.82).

What the read-only path must guarantee when it is wired (owner/ follow-up work):
- No mutating control is reachable (generate, approve, revise, edit) — read-only by construction,
  not by hiding buttons.
- The demo org's rows are flagged so they can never enter an evaluation read (the same flag
  discipline as `organisations.is_practice` / `is_test`; `app/evaluation/approvals.py`).
- Cost logs are shown with the standing label: list-price-equivalent USD, **no money was paid**
  (`Rules.md` C0).

## Owner-gated steps (Claude does NOT do these)

1. Create/own the Vercel project and the Supabase production project; set all env vars in the
   platform stores.
2. Approve the round-1 campaign(s) that become the demo data (dissertation data — never fabricated).
3. Seed the read-only demo org from an approved campaign's export.
4. Wire the frontend/backend read-only demo route.
5. Record the 8-minute demo script and the fallback video of a live laptop run.
6. Confirm no secret exists anywhere in git history before the repo is made public.

## Keeping Supabase alive (free tier)

The free project pauses after 7 days of inactivity. Touch the database at least weekly (a real query
or API call) for the whole deployment window. If it pauses, restore from the dashboard (*Restore
project*; same URL and keys) within the restore window, else restore the downloaded backup into a
new project and update the URL and keys (`Architecture.md` §11). The free tier has no backups:
`pg_dump` weekly and after every evaluation batch.

## Exit criteria (from `Phases.md` Phase 11) — all owner-gated

- [ ] A clean device opens the public URL and walks the seeded demo path end to end, no laptop
      service running.
- [ ] The live pipeline runs end to end from the laptop; that run is the one in the fallback video.
- [ ] No secret exists in git history.
- [ ] A rehearsed 8-minute demo script exists with a recorded fallback video.
