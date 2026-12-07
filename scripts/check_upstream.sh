#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
base=https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web
get() { curl -fsS --proto '=https' --retry 3 --max-time 60 "$@"; }
get https://quantapi.51ifind.com/index.php/Quantapi/index/ajaxGetDownLoad > "$tmp/download.json"
url=$(python3 -c 'import json,sys,urllib.parse; u=json.load(open(sys.argv[1]))["data"]["httpFile"]; p=urllib.parse.urlsplit(u); assert (p.scheme,p.netloc,p.path) == ("https","ftwc.51ifind.com","/thsft/iFindService/DataInterfaceWeb/Index/get-File"); print(u)' "$tmp/download.json")
get "$url" > "$tmp/manual.pdf"
get "$base/example.html" > "$tmp/examples.html"
get "$base/help-center/manual.html" > "$tmp/manual.html"
pdftotext -layout "$tmp/manual.pdf" "$tmp/manual.txt"
python3 generate_catalog.py --manual-text "$tmp/manual.txt" --manual-pdf "$tmp/manual.pdf" \
  --examples-html "$tmp/examples.html" --web-manual-html "$tmp/manual.html" "$tmp/catalog.json"
diff -u <(jq -S '{sources,routes}' catalog.json) <(jq -S '{sources,routes}' "$tmp/catalog.json")
if [[ "${1:-}" == "--write" ]]; then
  cp "$tmp/catalog.json" catalog.json
fi
