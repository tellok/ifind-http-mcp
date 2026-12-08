"""Fetch and package the public iFinD API Skill for this build."""

import argparse
import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import stat
from urllib import request
from zipfile import ZipFile

from generate_catalog import URL_RE as DATA_URL
from skill_http_catalog import SKILL_API_BASE, SKILL_DATA_ROUTES, SKILL_ROUTES, SKILL_SOURCE
from skill_resources import BUNDLE_PATH, SKILL_NAME, SkillBundle, valid_path

SOURCE = SKILL_SOURCE
DATA_API_BASE = "https://quantapi.51ifind.com/api/v1/"
SKILL_URL = re.compile(re.escape(SKILL_API_BASE) + r"([a-z][a-z0-9_]+)")
MAX_ARCHIVE_SIZE = 2 * 1024 * 1024
MAX_EXPANDED_SIZE = 8 * 1024 * 1024
MAX_FILES = 512

# Publish the vendor's empty credential template only.
TOKEN_TEMPLATE = "config/token_config.json"
TOKEN_KEYS = {"refresh_token", "access_token"}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download():
    with request.build_opener(NoRedirect()).open(SOURCE, timeout=45) as response:
        data = response.read(MAX_ARCHIVE_SIZE + 1)
    if not data or len(data) > MAX_ARCHIVE_SIZE:
        raise ValueError("Invalid official iFinD skill ZIP size")
    return data


# Established behavior stays separate from descriptions downloaded during the build.
KNOWN_DATA_ROUTES = {
    "basic_data_service", "cmd_history_quotation", "data_pool", "date_sequence", "edb_service",
    "final_fund_valuation", "fund_valuation", "get_access_token", "get_data_volume",
    "get_error_message", "get_thscode", "get_trade_dates", "high_frequency", "portfolio_manage",
    "real_time_quotation", "report_query", "smart_stock_picking", "snap_shot", "update_access_token",
}
LOCAL_TOOL_NAMES = {"read_result_page", "get_skill_guide"}
ENDPOINT = re.compile(r"[a-z][a-z0-9_]+")


def discover_skill_routes(files):
    """Read published HTTP URLs and literal SDK calls without executing vendor code."""
    groups = {"request_skill_api": {}, "data_api_url": {}}
    for name, data in files.items():
        if not name.endswith((".py", ".md")):
            continue
        source = data.decode("utf-8-sig")
        for group, pattern in (("request_skill_api", SKILL_URL), ("data_api_url", DATA_URL)):
            for endpoint in pattern.findall(source):
                groups[group].setdefault(endpoint, set()).add(name)
        if not name.endswith(".py"):
            continue
        for call in ast.walk(ast.parse(source, filename=name)):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                continue
            if call.func.id not in groups:
                continue
            if not call.args or not isinstance(call.args[0], ast.Constant) or not isinstance(call.args[0].value, str):
                raise ValueError(f"Cannot audit a dynamic iFinD endpoint in {name}")
            endpoint = call.args[0].value
            if not ENDPOINT.fullmatch(endpoint):
                raise ValueError(f"Invalid iFinD endpoint in {name}")
            groups[call.func.id].setdefault(endpoint, set()).add(name)
    return groups["data_api_url"], groups["request_skill_api"]


def skill_route(endpoint, method, examples, files, details=None):
    """Use a published overlay where possible, otherwise keep the provider body open."""
    provenance = [{"source": "official_skill", "file": name} for name in sorted(examples)]
    if details is None:
        body = {"type": "object", "properties": {}, "additionalProperties": True}
        return {
            "description": f"调用同花顺官方 API Skill 中的 {endpoint} 接口。",
            "endpoint": endpoint, "method": method, "body": body,
            "response": {"type": "object", "additionalProperties": True},
            "sources": ["official_skill"], "provenance": provenance,
            "coverage": {"description": False, "request_fields": 0, "response_fields": 0},
            "mutates": True,
            **({"allow_text": True} if method == "GET" else {}),
        }
    listed = [ref for ref in details["provenance"]
              if all(ref.get(field, "") in files for field in ("file", "script") if field in ref)]
    represented = {value for ref in listed for field, value in ref.items() if field in ("file", "script")}
    listed.extend(ref for ref in provenance if ref["file"] not in represented)
    return {**details, "provenance": listed}


def build_catalog(main, bundle):
    files = {name: base64.b64decode(data, validate=True) for name, data in bundle["files"].items()}
    skill_data, helpers = discover_skill_routes(files)
    curated_helpers = {e["endpoint"]: (n, e) for n, e in SKILL_ROUTES.items()}
    routes = {}
    # Reserved public names are not reassigned if an unrelated upstream path collides.
    unavailable = set(SKILL_ROUTES) | LOCAL_TOOL_NAMES
    for endpoint in sorted(main["routes"].keys() | skill_data.keys()):
        if endpoint in main["routes"]:
            entry = main["routes"][endpoint].copy()
            if endpoint not in KNOWN_DATA_ROUTES and endpoint not in SKILL_DATA_ROUTES:
                entry["mutates"] = True
            if endpoint in skill_data:
                entry["sources"] = [*entry["sources"], "official_skill"]
                entry["provenance"] = [*entry["provenance"], *(
                    {"source": "official_skill", "file": name} for name in sorted(skill_data[endpoint])
                )]
        else:
            entry = skill_route(endpoint, "POST", skill_data[endpoint], files, SKILL_DATA_ROUTES.get(endpoint))
        key = endpoint
        while key in routes or key in unavailable:
            key = "data_" + key
        if key != endpoint:
            entry["endpoint"] = endpoint
        routes[key] = entry
    for endpoint, evidence in sorted(helpers.items()):
        name, details = curated_helpers.get(endpoint, (None, None))
        if name is None:
            name = "skill_" + endpoint
            while name in routes or name in unavailable:
                name = "skill_" + name
        routes[name] = skill_route(endpoint, "GET", evidence, files, details)
    return {
        "sources": {**main["sources"], "official_skill": SOURCE},
        "sha256": {**main["sha256"], "official_skill": bundle["sha256"]},
        "routes": routes,
    }


def verify_skill_http_tools(bundle, tools):
    """Check the served method/URL pairs against the vendor bundle, before promotion."""
    files = {name: base64.b64decode(data, validate=True) for name, data in bundle["files"].items()}
    skill_data, helpers = discover_skill_routes(files)
    reported = {}
    for name, tool in tools.items():
        metadata = tool.get("_meta", {}).get("ifind-http-mcp/documentation")
        if metadata:
            reported[name] = metadata["method"], metadata["url"]

    expected = {("POST", DATA_API_BASE + endpoint) for endpoint in skill_data}
    expected_helpers = {("GET", SKILL_API_BASE + endpoint) for endpoint in helpers}
    observed = set(reported.values())
    missing = (expected | expected_helpers) - observed
    stale = {pair for pair in observed if pair[1].startswith(SKILL_API_BASE)} - expected_helpers
    missing_names = [
        "ifind_" + name for name, route in SKILL_ROUTES.items()
        if route["endpoint"] in helpers
        and reported.get("ifind_" + name) != ("GET", SKILL_API_BASE + route["endpoint"])
    ]
    if missing or stale or missing_names:
        raise ValueError(
            "Official iFinD Skill HTTP coverage mismatch "
            f"(missing endpoints: {sorted(missing)}, stale helpers: {sorted(stale)}, "
            f"missing tool names: {sorted(missing_names)})"
        )

    if "feedback_submit" in helpers:
        feedback = tools["ifind_feedback_submit"]
        schema = feedback["inputSchema"]
        if ("confirm" not in schema.get("required", ())
                or schema["properties"].get("confirm", {}).get("const") is not True
                or feedback.get("annotations", {}).get("readOnlyHint") is not False):
            raise ValueError("ifind_feedback_submit must require explicit confirmation")
    return sorted(helpers)


def package(archive):
    import yaml

    paths = {}
    total = 0
    with ZipFile(io.BytesIO(archive)) as z:
        for member in z.infolist():
            prefix, sep, relative = member.filename.rstrip("/").partition("/")
            if prefix != SKILL_NAME or (relative and not valid_path(relative)):
                raise ValueError("Unexpected path in official iFinD skill ZIP")
            if member.is_dir():
                continue
            kind = stat.S_IFMT(member.external_attr >> 16)
            if not sep or not relative or relative in paths or kind not in (0, stat.S_IFREG):
                raise ValueError("Duplicate or nonregular file in official iFinD skill ZIP")
            total += member.file_size
            if total > MAX_EXPANDED_SIZE or len(paths) >= MAX_FILES:
                raise ValueError("Official iFinD skill bundle exceeds build limits")
            paths[relative] = z.read(member)

    lines = paths["SKILL.md"].decode("utf-8").splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("Official iFinD SKILL.md has no YAML frontmatter")
    frontmatter = yaml.safe_load("\n".join(lines[1:lines.index("---", 1)]))
    version = frontmatter.get("metadata", {}).get("version") if isinstance(frontmatter, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ValueError("Official iFinD skill version missing")

    if TOKEN_TEMPLATE in paths:
        template = json.loads(paths[TOKEN_TEMPLATE])
        if (not isinstance(template, dict) or template.keys() != TOKEN_KEYS or
                any(value not in ("", f"your {key}", f"your_{key}") for key, value in template.items())):
            raise ValueError("Official iFinD credential template must contain placeholders only")

    bundle = {
        "source": SOURCE,
        "sha256": hashlib.sha256(archive).hexdigest(),
        "frontmatter": frontmatter,
        "files": {name: base64.b64encode(data).decode("ascii") for name, data in paths.items()},
    }
    SkillBundle(bundle)
    return bundle


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n",
                    encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--main-catalog", type=Path)
    parser.add_argument("--catalog-out", type=Path)
    parser.add_argument("--bundle-out", type=Path, default=BUNDLE_PATH)
    args = parser.parse_args()
    if bool(args.main_catalog) != bool(args.catalog_out):
        parser.error("--main-catalog and --catalog-out must be used together")
    bundle = package(download())
    if args.main_catalog:
        write_json(args.catalog_out, build_catalog(json.loads(args.main_catalog.read_text()), bundle))
    write_json(args.bundle_out, bundle)
    print(f"Built {SKILL_NAME} {bundle['frontmatter']['metadata']['version']} "
          f"with {len(bundle['files'])} files and ZIP SHA-256 {bundle['sha256']}")
