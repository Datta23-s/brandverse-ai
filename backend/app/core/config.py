"""Application settings, loaded once from the environment and the repository's `.env`.

Rules.md §3.1: pydantic-settings, loaded once; no `os.environ` reads anywhere else. Every other
module receives a `Settings` instance (or calls `get_settings()`), never the environment.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, HttpUrl, RedisDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.call_budget import (
    LONG_CALL_TIMEOUT_S,
    logical_calls,
    sequential_timeout_s,
    worst_case_calls,
)

# backend/app/core/config.py -> repository root, where `.env` lives (Architecture.md §11).
REPO_ROOT = Path(__file__).resolve().parents[3]

# Supavisor's transaction pooler. Architecture.md §11: session pooler only — the LangGraph
# checkpointer and psycopg's prepared statements need session semantics.
TRANSACTION_POOLER_PORT = 6543


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        # `.env.example` ships `REDIS_URL=` etc.; an empty value means "use the default".
        env_ignore_empty=True,
        # `.env` also holds keys for later phases; they are not ours yet.
        extra="ignore",
        frozen=True,
        # A validation error must never echo DATABASE_URL: it carries the database password.
        hide_input_in_errors=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # API process (runs on the laptop: Architecture.md §11, worker-host decision).
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # Redis: local Docker, AOF on (compose.yaml).
    # 127.0.0.1, not localhost: on Windows localhost tries ::1 first and takes ~2 s to fall back
    # (measured 2026-10-16), longer than ARQ's 1 s connect timeout. Redis is bound to IPv4 only.
    redis_url: RedisDsn = RedisDsn("redis://127.0.0.1:6379/0")
    # Per process. Each live SSE subscriber holds one connection for its blocking read.
    redis_max_connections: int = Field(default=32, ge=4)

    # Postgres through the Supavisor session pooler. Optional so that tests and CI, which have
    # no Supabase, can run; readiness reports it as not configured.
    database_url: SecretStr | None = None

    # Connection budget (Architecture.md §11): about 5 server connections in total across the
    # API, the ARQ worker and the LangGraph checkpointer, sized explicitly, never a library
    # default. The checkpointer arrives in Phase 6; its share is reserved now so that adding it
    # cannot silently exceed the budget.
    db_connection_budget: int = Field(default=5, ge=1)
    db_pool_api_max_size: int = Field(default=2, ge=1)
    db_pool_worker_max_size: int = Field(default=2, ge=1)
    db_pool_checkpointer_reserved: int = Field(default=1, ge=0)
    # Seconds a caller waits for a pooled connection before failing.
    db_pool_timeout_s: float = Field(default=10.0, gt=0)

    # ARQ worker. Concurrency kept low: one small shared Supabase instance (Architecture.md §11).
    worker_max_jobs: int = Field(default=2, ge=1)
    # The port the single worker holds as its lease (app/workers/lease.py).
    worker_lease_port: int = Field(default=47631, ge=1024, le=65535)
    # ARQ kills a job at this limit; the job fails its own run just inside it (workers/jobs.py).
    # 1800 s (owner, 2026-11-04): research was measured at 205 to 359 s, so the old 600 s gave under
    # a 2x margin and contention consumed it (the stage-2 probe); 1800 s is about 5x the worst seen.
    # 1920 s (AMENDMENT 7, owner, 2026-11-29): the least the research-step validator accepts with a
    # 900 s research step once the long call sites run at 150 s: 900 + 4 x 150 + 7 x 60 = 1920.
    worker_job_timeout_s: int = Field(default=1920, ge=1)
    # Diagnostic (off by default): fail the research step with its name if it takes longer than
    # this. It fires only while the event loop is running. (There is deliberately NO repeating
    # stack-dump setting: `faulthandler.dump_traceback_later` reads other threads' frames without
    # the GIL and crashed this project's own processes five times on 2026-11-04; decision-log 2.25.)
    research_step_timeout_s: float | None = Field(default=None, gt=0)
    # EVALUATION_RUN=true marks a worker that makes evaluation runs. Like production, it REFUSES TO
    # START without a research-step timeout inside the range below (owner, 2026-11-06): a runbook
    # step is a thing forgotten at 2 am; a refusal is not.
    evaluation_run: bool = False
    # AMENDMENT 7b (2026-11-30; the owner delegated this decision): the evaluation's step-11 claim
    # extraction runs on the Standard tier for every arm. "by_rule" is Rules.md T4 (the product's
    # rule: regulated output on the strong tier); "standard" is refused unless EVALUATION_RUN is
    # set, so the departure can never reach a production worker.
    claim_extraction_tier: Literal["by_rule", "standard"] = "by_rule"
    # Cap torch's intra-op threads in the worker, set BEFORE the encoder loads (hypothesis, stage-2
    # interim 2026-11-04: torch threads multiplying against the extraction pool starve the loop).
    # None: torch's default (all cores). Environment OMP_NUM_THREADS / MKL_NUM_THREADS are set by
    # whoever starts the worker; they must exist before torch is imported.
    worker_torch_threads: int | None = Field(default=None, ge=1)

    # Run-progress event streams in Redis.
    run_events_ttl_s: int = Field(default=7 * 24 * 3600, ge=60)
    run_events_maxlen: int = Field(default=1000, ge=100)
    # Longest a blocking stream read waits before re-checking the run (milliseconds).
    run_events_block_ms: int = Field(default=5000, ge=100, le=60_000)

    # The fake 15-step run (Phases.md Phase 1). Never mounted in production.
    fake_runs_enabled: bool = True

    # Who answers inside a real run. "real": the model-backed agents (needs GOOGLE_API_KEY).
    # "mock": the deterministic stand-ins (app/agents/mock.py), no model call and no network, for
    # the end-to-end tests and the demo. Refused in production, like the fake run.
    pipeline_agents: Literal["real", "mock"] = "real"
    # Regeneration rounds an approver may ask for after the first draft (Phases.md chunk B).
    max_revision_rounds: int = Field(default=2, ge=0, le=5)
    # Where a REAL run's research step reads from. Set: the evaluation snapshot, REPLAYED (zero
    # live searches or fetches, so it cannot touch the recording; owner, 2026-11-01). Unset: a real
    # run at D1 or D2 refuses to search, because live research waits for the recording to finish.
    research_snapshot_dir: Path | None = None

    # Supabase Auth. Access tokens are ES256 JWTs verified locally against the project's JWKS
    # (Architecture.md §11, "Authentication"); the API never asks Supabase per request.
    supabase_url: HttpUrl | None = None
    jwt_audience: str = "authenticated"
    # Re-read the key set at least this often, to pick up a rotation proactively.
    jwks_ttl_s: int = Field(default=3600, ge=60)
    # An unknown `kid` triggers one refetch, at most this often (a flood of bad tokens must not
    # hammer Supabase).
    jwks_min_refetch_interval_s: float = Field(default=30.0, ge=1.0)
    # Clock skew tolerated on exp/iat.
    jwt_leeway_s: int = Field(default=30, ge=0, le=300)
    # Safe in a browser (RLS applies); scripts use it to sign in like the frontend does.
    supabase_publishable_key: str | None = None
    # Backend-only, bypasses RLS: used by local scripts (e2e test users), never by a request
    # path and never in frontend code (Rules.md P2).
    supabase_secret_key: SecretStr | None = None

    # ── LLM calls (Phase 2) ──────────────────────────────────────────────────────────────────
    # The model registry: the only place a model ID appears (Rules.md P5).
    models_config_path: Path = REPO_ROOT / "config" / "models.yaml"
    # Versioned prompt templates and their lock (app/llm/prompts.py).
    prompts_dir: Path = REPO_ROOT / "config" / "prompts"
    google_api_key: SecretStr | None = None
    # The evaluation's own call budget (config/evaluation_budget.yaml, decision-log 2.36). Settable
    # ONLY so the dry run can register its throwaway database through a temporary file and leave
    # the real one untouched (decision-log 2.50).
    evaluation_budget_path: Path = REPO_ROOT / "config" / "evaluation_budget.yaml"
    # Per-run hard caps (Rules.md C3), enforced from llm_calls before every call.
    max_llm_calls_per_run: int = Field(default=20, ge=1)
    max_cost_per_run_usd: float = Field(default=2.50, gt=0)
    llm_call_timeout_s: float = Field(default=60.0, gt=0)
    # Rate-limit waits (Rules.md C10) are capped: no wait loop runs unbounded against a model.
    llm_max_rate_limit_waits: int = Field(default=3, ge=0, le=10)
    llm_max_rate_limit_wait_s: float = Field(default=90.0, gt=0, le=600)
    # Provider-unavailable answers (any 5xx; owner ruling 2026-11-05): at most 2 retries per call,
    # exponential backoff from this base (2 s, then 4 s), each retry its own llm_calls row (spend,
    # never work); N consecutive such answers in one run abort it as an infrastructure failure.
    llm_unavailable_retries: int = Field(default=2, ge=0, le=5)
    llm_unavailable_backoff_s: float = Field(default=2.0, ge=0, le=60)
    llm_circuit_breaker_streak: int = Field(default=3, ge=1, le=20)
    # The second bound, which a success does NOT reset (owner, 2026-11-05): this many
    # provider-unavailable responses in one run abort it whatever the streak is. The streak bounds a
    # dead provider; only the total bounds a FLAKY one, and an intermittent provider is what made
    # the 5 November attempts cost 5, 9, 10 and 14 calls instead of the 5 expected.
    llm_unavailable_total_cap: int = Field(default=6, ge=1, le=100)
    # A 'pending' llm_calls row older than this is an abandoned reservation (its process died
    # between admission and finish) and stops counting toward caps and quotas. It must exceed the
    # longest a live call can stay pending — (waits + 1) x timeout + total wait = 330 s at the
    # defaults — or an in-flight call would be miscounted as abandoned; checked below.
    llm_pending_expiry_s: int = Field(default=900, ge=60)
    # AMENDMENT 7d (DRAFT, owner 2026-12-05; decision-log 2.81): PRD step 9's strategy fields.
    # Set, A1 also returns channels and messaging pillars (each 1-3, schema-required; prompt
    # a1_positioning@v3), the strategy stores them, and A3's persona `channels` is required with at
    # least one item. Off by default: round 1 (and its remaining regenerations) runs without it;
    # the evaluation turns it on from round 2's first call only once 7d is registered.
    amendment_7d: bool = False
    # The strong tier (20 requests/day, shared with the evaluation) is REFUSED unless this is set.
    # Development, tests and smoke calls never reach it; set it only for evaluation runs.
    llm_allow_strong_tier: bool = False
    # Narrows the line above (owner, 2026-10-28): when set, the strong tier is allowed for THIS
    # organisation only, and only while the organisation is flagged `is_practice`, so a tuning
    # organisation can measure the strong calls a run takes without any other organisation, or any
    # evaluation read, being able to spend or see them. Set, it overrides `llm_allow_strong_tier`.
    llm_strong_tier_org_id: UUID | None = None
    # A hard cap on the strong calls that organisation may ever make (owner, 2026-11-01): the 21st
    # call of the 20-a-day tier is not the only limit; this one is the measurement's own. Counted
    # from `llm_calls` (never a counter, Rules.md A1): every strong call that was not refused,
    # by any run of the organisation. Required whenever `llm_strong_tier_org_id` is set.
    llm_strong_tier_max_calls: int | None = Field(default=None, ge=1)

    # WHICH organisation is the tuning organisation, apart from whether the strong tier is live
    # (owner, 2026-11-01). Its approvals are `kind = 'tuning'` (migration 0032); every other
    # practice organisation's are `calibration`. Setting it enables NOTHING: it is identity, not
    # permission, so the real calibration record is written at `calibration` with no strong spend.
    tuning_org_id: UUID | None = None

    # ── Research (Phase 5) ───────────────────────────────────────────────────────────────────
    # The self-hosted SearXNG JSON API on the laptop (Architecture.md §11). Unset means search is
    # unavailable and research degrades to a partial result.
    searxng_url: HttpUrl | None = None
    search_timeout_s: float = Field(default=10.0, gt=0)

    # Browser origins allowed to call the API: the local Next.js app (Phases.md Phase 1, amended).
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    @field_validator("database_url")
    @classmethod
    def _session_pooler_only(cls, v: SecretStr | None) -> SecretStr | None:
        if v is None:
            return None
        url = v.get_secret_value().strip()
        parts = urlsplit(url)
        if parts.scheme not in {"postgresql", "postgres"} or not parts.hostname:
            # Never echo the value: it carries the database password.
            raise ValueError("DATABASE_URL must be a postgresql:// URL with a host")
        if parts.port == TRANSACTION_POOLER_PORT:
            raise ValueError(
                "DATABASE_URL points at the transaction pooler (port 6543); use the session "
                "pooler on port 5432 (Architecture.md §11)"
            )
        return SecretStr(url)

    def research_timeout_range_s(self) -> tuple[float, float]:
        """The research-step timeout a production or evaluation worker must set: at least 60 s, and
        at most what is left of the job timeout after the sequential model calls that follow it
        (call_budget.sequential_timeout_s: each at its own timeout, the long call sites of
        Amendment 7 at LONG_CALL_TIMEOUT_S)."""
        after = sequential_timeout_s(self.max_revision_rounds, self.llm_call_timeout_s)
        return 60.0, float(self.worker_job_timeout_s) - after

    @model_validator(mode="after")
    def _within_connection_budget(self) -> "Settings":
        total = (
            self.db_pool_api_max_size
            + self.db_pool_worker_max_size
            + self.db_pool_checkpointer_reserved
        )
        if total > self.db_connection_budget:
            raise ValueError(
                f"database pools total {total} connections (api {self.db_pool_api_max_size}"
                f" + worker {self.db_pool_worker_max_size}"
                f" + checkpointer {self.db_pool_checkpointer_reserved}), over the budget of"
                f" {self.db_connection_budget} (Architecture.md §11)"
            )
        if self.environment == "production" and self.fake_runs_enabled:
            raise ValueError("fake_runs_enabled must be false in production")
        if self.llm_strong_tier_org_id is not None and self.llm_strong_tier_max_calls is None:
            raise ValueError(
                "llm_strong_tier_org_id needs llm_strong_tier_max_calls: a strong-tier scope "
                "with no cap is refused"
            )
        if self.environment == "production" and self.pipeline_agents == "mock":
            raise ValueError("pipeline_agents must be 'real' in production")
        if self.environment == "production":
            # The per-run call cap must cover the registered worst case of one run (the cap audit,
            # decision-log 2.36): a cap below it turns a run that is working into a refused one.
            worst = worst_case_calls(self.max_revision_rounds, self.llm_unavailable_total_cap)
            if self.max_llm_calls_per_run < worst:
                raise ValueError(
                    f"max_llm_calls_per_run ({self.max_llm_calls_per_run}) is below the worst "
                    f"case of one run ({worst}: {logical_calls(self.max_revision_rounds)} calls "
                    f"with {self.max_revision_rounds} revision rounds plus "
                    f"{self.llm_unavailable_total_cap} provider-unavailable retries)"
                )
        if (
            self.environment == "production" or self.evaluation_run
        ) and self.pipeline_agents == "real":
            low, high = self.research_timeout_range_s()
            t = self.research_step_timeout_s
            if t is None or not low <= t <= high:
                raise ValueError(
                    f"RESEARCH_STEP_TIMEOUT_S must be set to between {low:.0f} and {high:.0f} "
                    f"seconds for a production or evaluation worker (it is {t}): with none, a "
                    "stuck research step is bounded only by the whole-job timeout, and above "
                    f"{high:.0f} s the research step plus the model calls after it can no longer "
                    f"fit inside WORKER_JOB_TIMEOUT_S ({self.worker_job_timeout_s} s)"
                )
        if self.claim_extraction_tier != "by_rule" and not self.evaluation_run:
            raise ValueError(
                f"CLAIM_EXTRACTION_TIER={self.claim_extraction_tier} departs from Rules.md T4 and "
                "is allowed only for an evaluation worker (EVALUATION_RUN=true; Amendment 7b)"
            )
        if self.evaluation_run and self.pipeline_agents == "real":
            # Without a snapshot the pipeline installs a research function that REFUSES live
            # search, so every D1 and D2 run (Baseline B and the Proposed arm) would fail. A
            # runbook line is a thing forgotten at 2 am; a refusal is not (owner, 2026-11-07).
            snap = self.research_snapshot_dir
            if snap is None or not (snap / "committed.jsonl").is_file():
                raise ValueError(
                    "RESEARCH_SNAPSHOT_DIR must name the recorded evaluation snapshot (a directory "
                    f"holding committed.jsonl) for an evaluation worker (it is {snap}): without "
                    "it every D1 and D2 run fails, because live research is held"
                )
        longest_pending_s = (self.llm_max_rate_limit_waits + 1) * max(
            self.llm_call_timeout_s, LONG_CALL_TIMEOUT_S
        ) + self.llm_max_rate_limit_wait_s
        if self.llm_pending_expiry_s <= longest_pending_s:
            raise ValueError(
                f"llm_pending_expiry_s ({self.llm_pending_expiry_s}) must exceed the longest a "
                f"call can stay pending ({longest_pending_s:.0f} s), or live calls would be "
                "counted as abandoned"
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """The process-wide settings, read from the environment and `.env` exactly once."""
    return Settings()
