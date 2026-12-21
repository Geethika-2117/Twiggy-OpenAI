# Twiggy MCP & Genie

## Status (Day 1)
- [x] Monorepo & secret hygiene
- [x] Dataset inspection script
- [x] Postgres schema
- [ ] Commerce API + `/api/eval/token`
- [ ] Remote MCP server (`/mcp`)
- [ ] Genie web app
- [ ] Evals & deployment

## Local Setup
1. Copy `.env.example` to `.env` and set secrets.
2. Extract `1797832421911-twiggy_genie_v1.zip` into `data/extracted/`.
3. Run `python apps/api/inspect_dataset.py`.
