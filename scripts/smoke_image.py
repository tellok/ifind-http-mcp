"""Machine-check the MCP entry point using an offline, credential-free container."""
import json
from pathlib import Path
import subprocess
import sys

image = sys.argv[1]
root = Path(__file__).resolve().parents[1]
version = (root / "VERSION").read_text().strip()
routes = json.loads((root / "catalog.json").read_text())["routes"]
requests = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "smoke", "version": "1"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
]
run = subprocess.run(
    ["docker", "run", "--rm", "--network", "none", "-i", image],
    input="".join(json.dumps(item) + "\n" for item in requests),
    text=True, stdout=subprocess.PIPE, check=True, timeout=60,
)
replies = {reply["id"]: reply["result"] for reply in map(json.loads, run.stdout.splitlines())}
assert replies[1]["serverInfo"] == {"name": "ifind-http-mcp", "version": version}
tools = replies[2]["tools"]
for tool in tools:
    assert tool["description"]
    assert tool["inputSchema"]["type"] == "object"
    assert tool["outputSchema"]["type"] == "object"
actual = {tool["name"] for tool in tools}
expected = {"ifind_" + route for route in routes}
assert actual >= expected and len(actual - expected) == 1, (actual - expected, expected - actual)
print(f"MCP {version}: {len(actual)} tools")
