"""Resume C01-14 and C01-15 from their round-1 revise to generate round-2 final drafts."""

import asyncio
import os
import subprocess
import sys
import tempfile
sys.path.insert(0, r"C:\Brandverse\backend")

from tests.auth_keys import TestIssuer
from app.api.main import create_app
from app.core.config import get_settings
from pydantic import SecretStr
from uuid import UUID

# Campaigns to resume
CAMPAIGNS = [
    {
        "run_id": "79328c21-ef9b-424e-b7ff-314d631d174d",
        "approver_id": "20a1dbb8-8915-4dca-bbc3-c9776dde4f12",
        "label": "C01-14",
    },
    {
        "run_id": "c886be1a-f4c1-4999-9439-5e87743f4565",
        "approver_id": "184c2056-35ce-4a6f-98f0-f1e397779357",
        "label": "C01-15",
    },
]

# Worker env (same as round 1)
URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
REDIS_URL = "redis://127.0.0.1:6379/12"
SNAPSHOT = "C:/BrandverseData/evaluation-snapshot"

def launch_worker(incarnation: int) -> tuple[subprocess.Popen, str]:
    suffix = "" if incarnation == 0 else f".{incarnation}"
    log_path = os.path.join(tempfile.gettempdir(), f"eval_worker_rev2_{suffix}.log")
    env = {
        **os.environ,
        "DATABASE_URL": URL,
        "REDIS_URL": REDIS_URL,
        "ENVIRONMENT": "development",
        "EVALUATION_RUN": "true",
        "PIPELINE_AGENTS": "real",
        "RESEARCH_SNAPSHOT_DIR": SNAPSHOT,
        "RESEARCH_STEP_TIMEOUT_S": "900",
        "WORKER_JOB_TIMEOUT_S": "1920",
        "MAX_LLM_CALLS_PER_RUN": "20",
        "CLAIM_EXTRACTION_TIER": "standard",
        "LLM_ALLOW_STRONG_TIER": "false",
        "LLM_STRONG_TIER_ORG_ID": "",
        "PYTHONUNBUFFERED": "1",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.workers"],
        env=env,
        stdout=open(log_path, "w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
    )
    return proc, log_path

async def wait_for_park(url: str, run_id: str, label: str, timeout_s: float = 600) -> bool:
    """Wait for the run to park at awaiting_approval with revision_round=2."""
    from tests.auth_keys import TestIssuer
    from app.api.main import create_app
    from app.core.config import get_settings
    from pydantic import SecretStr
    from uuid import UUID
    import httpx
    
    issuer = TestIssuer()
    settings = get_settings().model_copy(
        update={
            "database_url": SecretStr("postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"),
            "redis_url": "redis://127.0.0.1:6379/12",
            "environment": "development",
            "pipeline_agents": "real",
            "research_snapshot_dir": "C:/BrandverseData/evaluation-snapshot",
            "max_llm_calls_per_run": "20",
            "llm_allow_strong_tier": False,
            "llm_strong_tier_org_id": None,
        }
    )
    app = create_app(settings, verifier=issuer.verifier())
    
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as client:
            approver_token = issuer.token(UUID("20a1dbb8-8915-4dca-bbc3-c9776dde4f12"))  # dummy for read
            headers = {"Authorization": f"Bearer {approver_token}"}
            
            import time
            start = time.monotonic()
            while time.monotonic() - start < timeout_s:
                import psycopg
                with psycopg.connect("postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation", autocommit=True) as c:
                    row = c.execute(
                        "select r.status, c.revision_round from runs r join campaigns c on c.run_id = r.id where r.id = %s",
                        (run_id,),
                    ).fetchone()
                if row:
                    status, rev = row
                    print(f"  {label}: status={status}, revision_round={rev}")
                    if status == "awaiting_approval" and rev == 2:
                        return True
                    if status in ("completed", "rejected", "approved", "failed", "blocked"):
                        print(f"  {label}: reached terminal status {status}")
                        return False
                await asyncio.sleep(5)
    return False

async def main():
    print("Starting evaluation worker...")
    proc, log_path = launch_worker(0)
    
    # Wait for worker to be ready
    await asyncio.sleep(10)
    print("Worker started, log:", log_path)
    
    # Wait for both campaigns to reach revision_round=2 and park
    tasks = []
    for c in CAMPAIGNS:
        run_id = c["run_id"]
        # The run is already at awaiting_approval with revise decision at round 1
        # The worker should pick it up and generate round 2
        print(f"Waiting for {c['label']} (run {c['run_id']}) to reach revision_round=2...")
    
    # Simple polling approach
    for c in CAMPAIGNS:
        print(f"Monitoring {c['label']}...")
    
    # Wait and poll
    for _ in range(60):  # 5 minutes max
        await asyncio.sleep(5)
        import psycopg
        with psycopg.connect("postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation", autocommit=True) as c:
            for cam in CAMPAIGNS:
                row = c.execute(
                    "select r.status, c.revision_round from runs r join campaigns c on c.run_id = r.id where r.id = %s",
                    (cam["run_id"],),
                ).fetchone()
                if row:
                    status, rev = row
                    print(f"  {cam['label']}: status={status}, revision_round={rev}")
                    if status == "awaiting_approval" and rev == 2:
                        print(f"  {cam['label']}: REACHED revision_round=2!")
    
    # Check final state
    import psycopg
    with psycopg.connect("postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation", autocommit=True) as c:
        for cam in CAMPAIGNS:
            row = c.execute(
                "select r.status, c.revision_round, r.llm_call_count from runs r join campaigns c on c.run_id = r.id where r.id = %s",
                (cam["run_id"],),
            ).fetchone()
            print(f"Final {cam['label']}: status={row[0]}, rev={row[1]}, calls={row[2]}")

    # Stop worker
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
