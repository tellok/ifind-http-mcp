#!/usr/bin/env bash
set -euo pipefail
if [[ "$#" -gt 1 || ( "$#" -eq 1 && "$1" != "--write" ) ]]; then
  echo "usage: $0 [--write]" >&2
  exit 2
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python="${IFIND_BUILD_PYTHON:-python3}"
base=https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web
get() { curl -fsS --proto '=https' --retry 3 --max-time 60 "$@"; }
get https://quantapi.51ifind.com/index.php/Quantapi/index/ajaxGetDownLoad > "$tmp/download.json"
url=$("$python" -c 'import json,sys,urllib.parse; u=json.load(open(sys.argv[1]))["data"]["httpFile"]; p=urllib.parse.urlsplit(u); assert (p.scheme,p.netloc,p.path) == ("https","ftwc.51ifind.com","/thsft/iFindService/DataInterfaceWeb/Index/get-File"); print(u)' "$tmp/download.json")
get "$url" > "$tmp/manual.pdf"
get "$base/example.html" > "$tmp/examples.html"
get "$base/help-center/manual.html" > "$tmp/manual.html"
pdftotext -layout "$tmp/manual.pdf" "$tmp/manual.txt"
"$python" generate_catalog.py --manual-text "$tmp/manual.txt" --manual-pdf "$tmp/manual.pdf" \
  --examples-html "$tmp/examples.html" --web-manual-html "$tmp/manual.html" "$tmp/main.json"
"$python" -m scripts.bundle_skill --main-catalog "$tmp/main.json" \
  --catalog-out "$tmp/catalog.json" --bundle-out "$tmp/bundled-skills.json"
"$python" - "$tmp/catalog.json" <<'PY'
import json
from pathlib import Path
import sys

from skill_http_catalog import SKILL_DATA_ROUTES, SKILL_ROUTES

old = json.loads(Path("catalog.json").read_text())
baseline = old["routes"]
if "official_skill" not in old["sources"]:
    baseline = {**baseline, **SKILL_DATA_ROUTES, **SKILL_ROUTES}
current = json.loads(Path(sys.argv[1]).read_text())["routes"]
print(f"Prepared {len(current)} HTTP routes.")
print("Added versus the local catalog:", ", ".join(sorted(current.keys() - baseline.keys())) or "none")
print("Removed versus the local catalog:", ", ".join(sorted(baseline.keys() - current.keys())) or "none")
PY
if [[ "${1:-}" == "--write" ]]; then
  cp "$tmp/catalog.json" catalog.json
  cp "$tmp/bundled-skills.json" bundled-skills.json
fi
