import json
from pathlib import Path

root = Path("data/extracted")
files = sorted(p for p in root.rglob("*") if p.is_file())
print("Files:", [str(p.relative_to(root)) for p in files])

for p in files:
    if p.suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list) and data:
            print(f"{p.name}: list[{len(data)}] keys={list(data[0].keys())}")
        elif isinstance(data, dict):
            print(f"{p.name}: dict keys={list(data.keys())}")
