"""Fetch and package the public iFinD API Skill for this build."""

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

import yaml

from generate_catalog import URL_RE as DATA_URL
from skill_http_catalog import SKILL_API_BASE, SKILL_DATA_ROUTES, SKILL_ROUTES, SKILL_SOURCE
from skill_resources import BUNDLE_PATH, SKILL_NAME, SkillBundle, valid_path

SOURCE = SKILL_SOURCE
SKILL_URL = re.compile(re.escape(SKILL_API_BASE) + r"([a-z][a-z0-9_]+)")
MAIN_CATALOG = Path(__file__).resolve().parents[1] / "catalog.json"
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


def verify_http_coverage(files, main_routes):
    """Audit both official HTTP namespaces without importing vendor scripts."""
    discovered = {"request_skill_api": set(), "data_api_url": set()}
    for name, data in files.items():
        if not name.endswith((".py", ".md")):
            continue
        source = data.decode("utf-8-sig")
        discovered["request_skill_api"].update(SKILL_URL.findall(source))
        discovered["data_api_url"].update(DATA_URL.findall(source))
        if not name.endswith(".py"):
            continue
        for call in ast.walk(ast.parse(source, filename=name)):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                continue
            if call.func.id not in discovered:
                continue
            if not call.args or not isinstance(call.args[0], ast.Constant) or not isinstance(call.args[0].value, str):
                raise ValueError(f"Cannot audit a dynamic iFinD endpoint in {name}")
            discovered[call.func.id].add(call.args[0].value)

    helper_paths = {route["endpoint"] for route in SKILL_ROUTES.values()}
    data_paths = set(main_routes) | set(SKILL_DATA_ROUTES)
    missing_helpers = discovered["request_skill_api"] - helper_paths
    stale_helpers = helper_paths - discovered["request_skill_api"]
    missing_data = discovered["data_api_url"] - data_paths
    stale_data = set(SKILL_DATA_ROUTES) - discovered["data_api_url"]
    if missing_helpers or stale_helpers or missing_data or stale_data:
        raise ValueError(
            "Official iFinD Skill HTTP inventory changed "
            f"(unmapped helpers: {sorted(missing_helpers)}, obsolete helpers: {sorted(stale_helpers)}, "
            f"unmapped data endpoints: {sorted(missing_data)}, obsolete data endpoints: {sorted(stale_data)})"
        )
    for route in (*SKILL_ROUTES.values(), *SKILL_DATA_ROUTES.values()):
        for source in route["provenance"]:
            for key in ("file", "script"):
                if key in source and source[key] not in files:
                    raise ValueError(f"Official iFinD Skill reference missing: {source[key]}")


def package(archive):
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
    verify_http_coverage(paths, json.loads(MAIN_CATALOG.read_text())["routes"])
    return bundle


if __name__ == "__main__":
    bundle = package(download())
    BUNDLE_PATH.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(f"Built {SKILL_NAME} {bundle['frontmatter']['metadata']['version']} "
          f"with {len(bundle['files'])} files and ZIP SHA-256 {bundle['sha256']}")
