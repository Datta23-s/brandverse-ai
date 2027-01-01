"""Submit terminal rejects for C01-14 and C01-15 via the API using ASGI transport with lifespan."""

import asyncio
import httpx
import sys
sys.path.insert(0, r"C:\Brandverse\backend")

from tests.auth_keys import TestIssuer
from app.api.main import create_app
from app.core.config import get_settings
from pydantic import SecretStr
from uuid import UUID

async def _main():
    issuer = TestIssuer()
    
    # Campaign data: (run_id, approver_user_id, failed_gate, label)
    campaigns = [
        {
            "run_id": "79328c21-ef9b-424e-b7ff-314d631d174d",
            "approver_id": "20a1dbb8-8915-4dca-bbc3-c9776dde4f12",
            "failed_gate": "C3.4",
            "label": "C01-14",
        },
        {
            "run_id": "c886be1a-f4c1-4999-9439-5e87743f4565",
            "approver_id": "184c2056-35ce-4a6f-98f0-f1e397779357",
            "failed_gate": "C3.3",
            "label": "C01-15",
        },
    ]
    
    settings = get_settings().model_copy(
        update={
            "database_url": SecretStr("postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"),
            "redis_url": "redis://127.0.0.1:6379/12",
            "environment": "development",
            "pipeline_agents": "real",
            "research_snapshot_dir": "C:/BrandverseData/evaluation-snapshot",
            "max_llm_calls_per_run": 20,
            "llm_allow_strong_tier": False,
            "llm_strong_tier_org_id": None,
        }
    )
    
    app = create_app(settings, verifier=issuer.verifier())
    
    async with app.router.lifespan_context(app):
        for c in campaigns:
            token = issuer.token(UUID(c["approver_id"]))
            headers = {"Authorization": f"Bearer {token}"}
            
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as client:
                resp = await client.post(
                    f"/api/v1/runs/{c['run_id']}/reject",
                    json={
                        "reason": "Gate 3 completeness fails, no revision rounds left (rubric section 4). This supersedes the same-round revise.",
                        "failed_gate": c["failed_gate"],
                        "seconds_spent": 30,
                    },
                    headers=headers,
                )
                print(f"{c['label']}: {resp.status_code} - {resp.text}")

def main():
    asyncio.run(_main(), loop_factory=asyncio.SelectorEventLoop)

if __name__ == "__main__":
    main()
