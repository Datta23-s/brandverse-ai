import json

with open(r"C:/Brandverse/evaluation/rating/approval_20261202.review.json", "r", encoding="utf-8") as f:
    review = json.load(f)

for p in review:
    if p["label"] in ("C01-14", "C01-15"):
        print("Found: " + p["label"])
