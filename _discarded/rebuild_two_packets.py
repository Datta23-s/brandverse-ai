"""Rebuild review packets for C01-14 and C01-15 only."""

import json
import psycopg
import sys
sys.path.insert(0, r"C:\Brandverse\backend")

from app.evaluation.review_packet import build_packet
from app.evaluation.test_set import request_inputs, request_index

URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"

def main():
    # Read current review.json
    with open(r"C:/Brandverse/evaluation/rating/approval_20261202.review.json", "r", encoding="utf-8") as f:
        review = json.load(f)

    print("Total packets in review: " + str(len(review)))
    for p in review:
        if p["label"] in ("C01-14", "C01-15"):
            print("Found in review: " + p["label"])

    # Get claim data from test set
    inputs, index = request_inputs(), request_index()
    by_brief = {i.brief: rid for rid, i in inputs.items()}

    # Known campaign IDs for C01-14 and C01-15
    target_campaign_ids = {
        "C01-14": "c1ed8eb2-c07c-409c-a953-42af3f5e1ab3",
        "C01-15": "4c29ca0b-59b7-494a-8dea-a4ba71eb0db6",
    }

    # Query for the two campaigns
    URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
    with psycopg.connect(URL, autocommit=True) as c:
        rows = c.execute(
            """
            SELECT r.id as run_id, r.arm, r.status, r.request, r.declared_gaps, r.request->>'brief' as brief,
                   c.id as campaign_id, c.creative, c.strategy, c.validation, c.revision_round,
                   r.request->>'audience' as audience
            FROM campaigns c
            JOIN runs r ON r.id = c.run_id AND r.org_id = c.org_id
            WHERE c.id IN ('c1ed8eb2-c07c-409c-a953-42af3f5e1ab3', '4c29ca0b-59b7-494a-8dea-a4ba71eb0db6')
            """
        ).fetchall()

    print("DB rows found: " + str(len(rows)))
    for row in rows:
        run_id, arm, status, request, gaps, brief, campaign_id, creative, strategy, validation, rev_round, audience = row
        print("  Campaign ID: " + str(campaign_id) + ", Arm: " + arm)

    # Build claims mapping (claim_type, claim_text)
    inputs, index = request_inputs(), request_index()
    by_brief = {i.brief: rid for rid, i in inputs.items()}

    claims_map = {}
    campaign_data = {}
    for row in rows:
        run_id, arm, status, request, gaps, brief, campaign_id, creative, strategy, validation, rev_round, audience = row
        request_id = by_brief.get(brief)
        if request_id:
            meta, inp = index[request_id], inputs[request_id]
            claims_map[campaign_id] = [("verified", t) for t in inp.claims]
            campaign_data[campaign_id] = row

    print("Claims map keys: " + str(list(claims_map.keys())))
    print("Campaign data keys: " + str(list(campaign_data.keys())))

    # Known campaign IDs for C01-14 and C01-15 (convert to UUID for comparison)
    from uuid import UUID
    target_campaign_ids = {
        "C01-14": UUID("c1ed8eb2-c07c-409c-a953-42af3f5e1ab3"),
        "C01-15": UUID("4c29ca0b-59b7-494a-8dea-a4ba71eb0db6"),
    }

    # Rebuild packets for the two campaigns
    updated = 0
    for i, p in enumerate(review):
        print("Checking packet: " + p["label"])
        if p["label"] in ("C01-14", "C01-15"):
            print("  Matched label: " + p["label"])
            campaign_id = target_campaign_ids[p["label"]]
            print("  Target campaign ID: " + str(campaign_id))
            if campaign_id in campaign_data:
                print("  Found in campaign_data")
                row = campaign_data[campaign_id]
                run_id, arm, status, request, gaps, brief, campaign_id, creative, strategy, validation, rev_round, audience = row
                request_id = by_brief.get(brief)
                if request_id:
                    meta, inp = index[request_id], inputs[request_id]
                    product = inp.product
                    obj = inp.brief.split(". Audience:")[0]

                    # Personas from strategy (checkpoint fallback)
                    stored_personas = strategy.get("personas") or []
                    personas = [p for p in stored_personas if isinstance(p, dict)]

                    claims_list = claims_map.get(campaign_id, [])
                    
                    packet = build_packet(
                        p["label"],
                        product=product,
                        audience=audience,
                        objective=obj,
                        creative=creative,
                        strategy=strategy,
                        validation=validation,
                        personas=personas,
                        claims=claims_list,
                        gaps=gaps,
                        layout="v1",
                    )
                    review[i] = {"sitting": p["sitting"], "label": p["label"], "sections": packet.sections}
                    updated += 1
                    print("Rebuilt " + p["label"])

    print("Updated " + str(updated) + " packets")

    # Write back
    with open(r"C:/Brandverse/evaluation/rating/approval_20261202.review.json", "w", encoding="utf-8") as f:
        json.dump(review, f, indent=1)
        f.write("\n")

    print("Done")

if __name__ == "__main__":
    main()
