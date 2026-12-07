"""Fetch and package the public iFinD API Skill for this build."""

import base64
import hashlib
import io
import json
import stat
from urllib import request
from zipfile import ZipFile

import yaml

from skill_resources import BUNDLE_PATH, SKILL_NAME, SkillBundle, valid_path

SOURCE = "https://quantapi.51ifind.com/ds_service_basic/skills/download/ifind-supercommand/ifind-data-api"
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
    return bundle


if __name__ == "__main__":
    bundle = package(download())
    BUNDLE_PATH.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(f"Built {SKILL_NAME} {bundle['frontmatter']['metadata']['version']} "
          f"with {len(bundle['files'])} files and ZIP SHA-256 {bundle['sha256']}")
