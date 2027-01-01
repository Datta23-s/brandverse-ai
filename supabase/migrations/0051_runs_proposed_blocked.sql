-- Amendment 7e: proposed_blocked flag for blocked brands (rule 2.53)
-- When true and arm='proposed', the run runs with empty Proposed-arm memory
-- (no injection, no write-back from previous round), flagged in analysis.

alter table public.runs
    add column proposed_blocked boolean not null default false;

comment on column public.runs.proposed_blocked is
    'Amendment 7e: when true and arm = ''proposed'', this run runs with empty Proposed-arm memory '
    '(no injection, no write-back from previous round). Set for rule 2.53: position-1 Proposed '
    'rejected blocks brand''s Proposed arm in later rounds. Flagged in analysis as proposed_blocked = true.';
