# Connecting MCP Clients to Twiggy

Endpoint: `http://localhost:8001/mcp` (or your deployed `/mcp` URL)

1. Obtain a test token:
   ```bash
   curl -s -X POST http://localhost:8000/api/eval/token \
     -H "Content-Type: application/json" \
     -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":300}'
