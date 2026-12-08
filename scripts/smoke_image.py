"""Verify the MCP entry point using an offline, credential-free container."""

import base64
import hashlib
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from urllib.parse import quote

image = sys.argv[1]
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from scripts.bundle_skill import verify_skill_http_tools

version = (root / "VERSION").read_text().strip()
catalog = json.loads((root / "catalog.json").read_text())
routes = set(catalog["routes"])
if "official_skill" not in catalog["sources"]:
    skill_http = run_path(str(root / "skill_http_catalog.py"))
    routes.update(skill_http["SKILL_ROUTES"], skill_http["SKILL_DATA_ROUTES"])
bundle = json.loads((root / "bundled-skills.json").read_text())
skill_root = "skill://ifind-http-mcp/ifind-data-api/"
skill_uri = skill_root + "SKILL.md"
reference = next(path for path in bundle["files"] if path.startswith("references/") and path.endswith(".md"))
reference_uri = skill_root + quote(reference, safe="/")
metadata = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "smoke", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {}}

requests = [
    {"id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}},
    {"method": "notifications/initialized"},
    {"id": 2, "method": "tools/list"},
    {"id": 3, "method": "server/discover", "params": {"_meta": metadata}},
    {"id": 4, "method": "skills/list", "params": {"_meta": metadata}},
    {"id": 5, "method": "skills/get", "params": {"uri": skill_uri, "_meta": metadata}},
    {"id": 6, "method": "resources/read", "params": {"uri": skill_uri, "_meta": metadata}},
    {"id": 7, "method": "resources/read", "params": {"uri": reference_uri, "_meta": metadata}},
    {"id": 8, "method": "tools/call", "params": {
        "name": "ifind_get_skill_guide", "arguments": {"skill": "ifind-data-api", "file": reference}}},
]
run = subprocess.run(
    ["docker", "run", "--rm", "--network", "none", "-i", image],
    input="".join(json.dumps({"jsonrpc": "2.0", **item}) + "\n" for item in requests),
    text=True, stdout=subprocess.PIPE, check=True, timeout=60,
)
replies = {reply["id"]: reply["result"] for reply in map(json.loads, run.stdout.splitlines())}

assert replies[1]["serverInfo"] == {"name": "ifind-http-mcp", "version": version}
assert replies[1]["protocolVersion"] == "2025-06-18"
assert "2026-07-28" in replies[3]["supportedVersions"]
for reply in (replies[1], replies[3]):
    assert "io.modelcontextprotocol/skills" in reply["capabilities"]["extensions"]
    assert "resources" in reply["capabilities"]

skill = replies[5]["skill"]
assert replies[4]["skills"] == [skill]
assert skill["uri"] == skill_uri and skill["frontmatter"] == bundle["frontmatter"]
manifest = {}
for name, data in bundle["files"].items():
    data = base64.b64decode(data, validate=True)
    uri = skill_root + quote(name, safe="/")
    manifest[uri] = {"uri": uri, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}
assert {item["uri"]: item for item in skill["resources"]} == manifest

assert replies[6]["contents"][0]["text"].encode() == base64.b64decode(bundle["files"]["SKILL.md"])
reference_text = replies[7]["contents"][0]["text"]
assert reference_text.encode() == base64.b64decode(bundle["files"][reference])
assert not replies[8]["isError"]
assert replies[8]["content"][0]["text"] == reference_text

tools = {tool["name"]: tool for tool in replies[2]["tools"]}
helpers = verify_skill_http_tools(bundle, tools)
print(f"Verified {len(helpers)} official Skill auxiliary endpoints: {', '.join(helpers)}")
for tool in tools.values():
    assert tool["inputSchema"]["type"] == "object"
    assert tool["outputSchema"]["type"] == "object"
for name in routes:
    assert "ifind_get_skill_guide" in tools["ifind_" + name]["description"]
assert set(tools) == {"ifind_" + route for route in routes} | {"ifind_read_result_page", "ifind_get_skill_guide"}
print(f"MCP {version}: {len(tools)} tools and {len(manifest)} verified skill files")
