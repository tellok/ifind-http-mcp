"""Serve the build-time iFinD skill bundle as MCP resources."""

import base64
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote

EXTENSION = "io.modelcontextprotocol/skills"
SKILL_NAME = "ifind-data-api"
SKILL_URI_PREFIX = f"skill://ifind-http-mcp/{SKILL_NAME}/"
SKILL_URI = SKILL_URI_PREFIX + "SKILL.md"
GUIDE_TOOL = "ifind_get_skill_guide"
BUNDLE_PATH = Path(__file__).with_name("bundled-skills.json")
MAX_GUIDE_BYTES = 256 * 1024

SKILL_METHODS = frozenset({
    "skills/list", "skills/get", "resources/list", "resources/read", "resources/templates/list",
})

GUIDANCE = (
    f"Before the first iFinD data call for a task, load the official {SKILL_NAME} skill "
    f"at {SKILL_URI} through MCP Skills if supported. Otherwise use {GUIDE_TOOL}. "
    "Read the relevant bundled references and use this server's iFinD tools for data access."
)

GUIDE_INPUT = {
    "type": "object",
    "properties": {
        "skill": {"type": "string", "enum": [SKILL_NAME], "default": SKILL_NAME},
        "file": {"type": "string", "maxLength": 512,
                 "description": "Exact relative file in the skill manifest. Defaults to SKILL.md."},
    },
    "additionalProperties": False,
}


def valid_path(name):
    return len(name) <= 512 and re.fullmatch(r"[\w-][\w.-]*(/[\w-][\w.-]*)*", name) is not None


def file_uri(filename):
    return SKILL_URI_PREFIX + quote(filename, safe="/")


def cacheable(**result):
    return {"resultType": "complete", "ttlMs": 300_000, "cacheScope": "public", **result}


class SkillBundle:
    def __init__(self, bundle):
        frontmatter = bundle["frontmatter"]
        if (frontmatter["name"] != SKILL_NAME
                or not isinstance(frontmatter["description"], str)
                or not frontmatter["description"].strip()):
            raise ValueError("Invalid official iFinD skill frontmatter")
        self.files = {}
        self.resources = {}
        manifest = []
        for filename, encoded in sorted(bundle["files"].items()):
            if not valid_path(filename):
                raise ValueError("Invalid bundled skill file path")
            data = base64.b64decode(encoded, validate=True)
            try:
                content = {"text": data.decode("utf-8")}
            except UnicodeDecodeError:
                content = {"blob": encoded}

            uri = file_uri(filename)
            name = filename.rsplit("/", 1)[-1]
            mime = ("text/markdown" if filename.endswith(".md") else
                    "application/json" if filename.endswith(".json") else "text/plain")
            if "blob" in content:
                mime = "application/octet-stream"

            resource = {"uri": uri, "name": name, "mimeType": mime}
            if filename == "SKILL.md":
                resource.update(name=SKILL_NAME, description=frontmatter["description"])
            self.resources[uri] = resource
            self.files[uri] = {"uri": uri, "mimeType": mime, **content}
            manifest.append({
                "uri": uri, "digest": "sha256:" + hashlib.sha256(data).hexdigest(), "size": len(data),
            })

        if not self.files.get(SKILL_URI, {}).get("text"):
            raise ValueError("Missing bundled SKILL.md")
        self.entry = {"uri": SKILL_URI, "frontmatter": frontmatter, "resources": manifest}

    @classmethod
    def load(cls, path=BUNDLE_PATH):
        try:
            return cls(json.loads(path.read_bytes()))
        except FileNotFoundError:
            return None

    def guide(self, filename):
        if not valid_path(filename):
            raise ValueError("Use an exact relative file from the bundled skill manifest.")
        item = self.files.get(file_uri(filename))
        text = item.get("text") if item else None
        if text is None or len(text.encode("utf-8")) > MAX_GUIDE_BYTES:
            raise ValueError("Unknown, large, or binary skill file. Use MCP resources/read for those files.")
        return {"skill": SKILL_NAME, "file": filename, "uri": item["uri"], "text": text}

    def dispatch(self, method, params):
        if params.get("cursor", "") != "":
            raise ValueError("Invalid skill or resource cursor")
        uri = params.get("uri")
        if method == "skills/list":
            return cacheable(skills=[self.entry])
        if method == "skills/get" and uri == SKILL_URI:
            return cacheable(skill=self.entry)
        if method == "resources/list":
            return cacheable(resources=list(self.resources.values()))
        if method == "resources/templates/list":
            return cacheable(resourceTemplates=[])
        if method == "resources/read" and isinstance(uri, str) and uri in self.files:
            return cacheable(contents=[self.files[uri]])
        raise ValueError("Unknown skill or resource URI")
