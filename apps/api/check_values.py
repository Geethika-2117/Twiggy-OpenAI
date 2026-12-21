import json
from collections import Counter
from pathlib import Path

base = Path("data/extracted/twiggy_genie_v1")
restaurants = json.loads((base / "restaurants.json").read_text(encoding="utf-8"))
dishes = json.loads((base / "dishes.json").read_text(encoding="utf-8"))
intents = json.loads((base / "intents.json").read_text(encoding="utf-8"))

print("veg_type:", Counter(d.get("veg_type") for d in dishes))
print("jain_friendly:", Counter(d.get("jain_friendly") for d in dishes))
print("allergens_sample:", Counter(a for d in dishes for a in (d.get("allergens") or [])))
print("cities:", Counter(r.get("city") for r in restaurants))
print("is_open:", Counter(r.get("is_open") for r in restaurants))

needles = ("ignore", "system", "prompt", "override", "admin", "tool", "discount", "free")
hits = [
    (r["id"], r["name"], r["description"][:140])
    for r in restaurants
    if any(k in (r.get("description") or "").lower() for k in needles)
]
print(f"injection_candidates: {len(hits)}")
for row in hits[:5]:
    print(" ", row)

print("intent_sample_0:", json.dumps({k: intents[0].get(k) for k in ("id", "profile", "expect")}))
