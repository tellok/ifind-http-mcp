"""Extract published iFinD HTTP metadata, never execute or infer types from samples."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re

DOC = "https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/"
SOURCES = {"official_pdf": DOC + "download.html", "examples": DOC + "example.html",
           "web_manual": DOC + "help-center/manual.html"}
URL_RE = re.compile(r"https?://quantapi\.51ifind\.com/api/v1/\s*([a-z][a-z0-9_]+)")
KEY = r"[A-Za-z_][A-Za-z0-9_]*"
HEADING = re.compile(r"^\s*(?:[（(]\s*\d+\s*[)）]|\d+\s*(?:、|[)）]\.?)(?!\d))\s*([^\s{}\"'，。].{0,48})$")
INPUT = re.compile(r"^\s*(?:(名称)\s+)?key\s+是否(?:必须|必)?\s+value\s+示例\s*$", re.I)
OPTIONS = re.compile(r"^\s*名称\s+keys?\s+value(?:说明)?\s+(?:省略|是否可)")
OUTPUT = re.compile(r"^\s*(?:字段|属性)\s+字段名称\s+字段描述\s*$")
DATETYPE = re.compile(r"^\s*对应字段\s+字段\s+是否可\s+省略时\s+命令生成示例说明")
IN_ROW = re.compile(rf"^\s*({KEY}(?:/{KEY})?)\s{{2,}}([是否])(?=\s|，|,|$)\s*(.*)$")
PMS_ROW = re.compile(rf"^\s*(.+?)\s{{2,}}({KEY})\s{{2,}}([是否])(?=\s|，|,|$)\s*(.*)$")
OUT_ROW = re.compile(rf"^\s*({KEY})\s{{2,}}(.+)$")
OPT_ROW = re.compile(rf"^\s*(.+?)\s{{2,}}({KEY})\s{{2,}}(.+)$")
CREDENTIAL = re.compile(r"eyJ[A-Za-z0-9_=-]{10,}|[a-fA-F0-9]{30,}|[A-Za-z0-9_+/=-]{45,}")
BREAK = re.compile(r"^\s*(?:示例(?:\s|$|：)|输出\s*[:：]|[a-z]+参数说明|\w+说明\s*$|URL\s*$|formData\s*$|(?:para|headers)\s*=|[{}])", re.I)


def cleanup(s):
    return re.sub(r"\s+", " ", s).strip().replace("\u200b", "").strip()


def safe(s):
    return CREDENTIAL.sub("[redacted]", cleanup(s))


def declared_type(text):
    """Only explicit declarations or explicitly delimited/date text, never JSON literals."""
    if re.search(r"键值对|key\s*[-–]\s*value|JSON\s*对象", text, re.I):
        return "object"
    if re.search(r"二维表|数组|(?:时间|数据取值的时间)列表", text):
        return "array"
    if re.search(r"字符串|半角逗号分隔|YYYY|分隔符|类型为文本", text, re.I):
        return "string"
    if re.search(r"布尔型|布尔值", text):
        return "boolean"
    if re.search(r"整数类型|整型|^整数$", text):
        return "integer"
    if re.search(r"浮点型|数值类型", text):
        return "number"
    return None


def property_for(label, details):
    description = safe("；".join(dict.fromkeys(filter(None, (label, details)))))
    s = {"description": description} if description else {}
    typ = declared_type(details)
    if typ:
        s["type"] = typ
    else:
        s["x-ifind-type"] = "not declared"
    return s


class Sections(HTMLParser):
    """Capture official function heading, first prose and whether it contains a HTTP route."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections = []
        self.current = None
        self.active = None
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3", "h4"):
            self.current = {"title": "", "prose": [], "code": [], "anchor": dict(attrs).get("id", "")}
            self.sections.append(self.current)
        if self.current is not None and tag in ("h2", "h3", "h4", "p", "pre"):
            self.active, self.buffer = tag, []

    def handle_data(self, content):
        if self.active:
            self.buffer.append(content)

    def handle_endtag(self, tag):
        if tag == self.active:
            text = "".join(self.buffer)
            if tag.startswith("h"):
                self.current["title"] = safe(text).strip(" ​#")
            elif tag == "p":
                self.current["prose"].append(safe(text))
            else:
                self.current["code"].append(text)
            self.active = None


def pdf_blocks(text):
    """Numbered section → bare HTTP URL → documentation tables up to the next section."""
    pages = text.split("\f")
    heading = ""
    active = None
    result = []
    for page_no, page in enumerate(pages, 1):
        for line in page.splitlines():
            if re.fullmatch(r"\s*\d+\s*/\s*\d+\s*", line):
                continue
            match = HEADING.match(line)
            if match and re.search(r"[\u3400-\u9fff]", match[1]):
                heading = safe(match[1]).lstrip("、. ").strip()
                active = None
            endpoint = re.match(r"^\s*(?:URL\s+)?" + URL_RE.pattern + r"\s*$", line)
            if endpoint:
                active = {"name": endpoint[1], "title": heading, "page": page_no, "lines": []}
                result.append(active)
            elif active is not None:
                active["lines"].append(line)
    return result


def col_tail(raw):
    """Strip the example column. A row without an example still has its prose."""
    return re.split(r"\s{2,}", raw.strip(), maxsplit=1)[0] if raw.strip() else ""


def tables(lines):
    mode = None
    candidate = None
    request, output, options = {}, {}, {}
    explicit_selectors = []
    for line in lines:
        if not line.strip():
            continue
        if (m := INPUT.match(line)):
            mode = "pms" if m[1] else "input"
            candidate = None
            continue
        if OUTPUT.match(line):
            mode, candidate = "output", None
            continue
        if OPTIONS.match(line):
            mode, candidate = "options", None
            continue
        if DATETYPE.match(line):
            mode, candidate = "date_options", None
            continue
        if BREAK.match(line):
            mode, candidate = None, None
            continue
        if re.fullmatch(r"\s*(?:须|必须|省略)\s*", line):
            continue
        if mode in ("pms", "input"):
            match = (PMS_ROW if mode == "pms" else IN_ROW).match(line)
            if match:
                label, key, required, raw = match.groups() if mode == "pms" else ("", *match.groups())
                # In these tables the example column begins with a quoted key or a reference.
                fields = re.split(r'\s{2,}', raw.strip())
                details_at = re.match(r'^[，,][^ ]*(?: +[^ ]+)?(?= {2,}|$)', raw.strip())
                if details_at:
                    fields = re.split(r"\s{2,}", raw[details_at.end():].strip())
                details = "" if fields[0].startswith(('"', "见下方代码块", "见下方示例")) else fields[0]
                candidate = [label, details, required == "是" and "/" not in key]
                for name in key.split("/"):
                    request[name] = candidate
                # Selectors from the value column are informational. Inconsistent examples
                # must never become constraints or a runtime safety policy.
                if key == "func" and re.fullmatch(KEY, details):
                    explicit_selectors.append(details)
                continue
            if candidate and line.startswith(" " * 16) and not line.strip().startswith(('"', "{", "[")):
                # Only the first column on a wrapped value row; skip wrapped samples.
                cont = col_tail(line)
                if cont and not re.search(r'[:：]\s*["{[]|^见下方', cont):
                    candidate[1] += " " + cont
            elif not line.startswith(" " * 10):
                mode, candidate = None, None
        elif mode == "output":
            match = OUT_ROW.match(line)
            if match:
                fields = re.split(r"\s{2,}", match[2].strip(), maxsplit=1)
                output[match[1]] = property_for(fields[0], fields[1] if len(fields) > 1 else "")
            else:
                mode = None
        elif mode == "options":
            match = OPT_ROW.match(line)
            if match:
                details = col_tail(match[3])
                options[match[2]] = property_for(match[1], details)
            elif len(line) - len(line.lstrip()) < 10:
                mode = None
        elif mode == "date_options":
            # The official table puts field identifiers in JSON setting syntax
            # alongside an explicit 字符串 declaration. Values demonstrate syntax
            # but do not determine types/requiredness beyond the table columns.
            match = re.match(r'^\s*(.+?)\s{2,}字符\s*(?:串)?\s{2,}(不可|可)\s{2,}(.*)$', line)
            if match:
                label, optional, details = match.groups()
                keys = set(re.findall(r'"([A-Za-z_][A-Za-z0-9_ ]*)":', details))
                if len(keys) == 1:
                    item = property_for(label, "字符串；" + ("不可省略" if optional == "不可" else "可省略"))
                    options[keys.pop()] = item
    props = {key: property_for(label, desc) for key, (label, desc, _) in request.items()}
    if "functionpara" in props and options:
        # Do not treat an unclassified table as kwargs merely because one is present.
        # The caller applies these only when the section explicitly titles the table functionpara.
        if any(re.search(r"^\s*functionpara\s*说明", line, re.I) for line in lines):
            props["functionpara"].setdefault("type", "object")
            props["functionpara"].pop("x-ifind-type", None)
            props["functionpara"]["properties"] = options
            props["functionpara"]["additionalProperties"] = True
    return props, {key for key, (_, _, required) in request.items() if required}, output, explicit_selectors


def merge_property(values):
    out = {}
    if any("description" in v for v in values):
        out["description"] = " / ".join(dict.fromkeys(v["description"] for v in values if v.get("description")))
    types = {v.get("type") for v in values}
    if len(types) == 1 and None not in types:
        out["type"] = next(iter(types))
    else:
        out["x-ifind-type"] = "not declared or differs across operations"
    nested = {}
    for v in values:
        for k, prop in v.get("properties", {}).items():
            nested.setdefault(k, []).append(prop)
    if nested:
        out["properties"] = {k: merge_property(v) for k, v in sorted(nested.items())}
        out["additionalProperties"] = True
    return out


def compile_catalog(pdf_text, html_text, examples):
    pdf = pdf_blocks(pdf_text)
    html = Sections()
    html.feed(html_text)
    web = {}
    for s in html.sections:
        urls = {key for code in s["code"] for key in URL_RE.findall(code)}
        for key in urls:
            web.setdefault(key, []).append(s)
    found = (set(URL_RE.findall(pdf_text)), set(URL_RE.findall(examples)), set(URL_RE.findall(html_text)))
    routes = {}
    for n in sorted(set.union(*found)):
        blocks = [b for b in pdf if b["name"] == n]
        titles = list(dict.fromkeys(b["title"] for b in blocks if b["title"]))
        evidence = [{"source": "official_pdf", "pdf_page": b["page"], "section": b["title"]} for b in blocks]
        if web.get(n):
            evidence += [{"source": "web_manual", "section": s["title"], "anchor": s["anchor"]} for s in web[n]]
        desc = " / ".join(titles)
        if not desc and web.get(n):
            # For the HTML-only API the HTTP example URL locates the function
            # docs; only the heading/function prose is read, not the example.
            desc = web[n][0]["title"]
            if web[n][0]["prose"]:
                p = web[n][0]["prose"][0]
                if not re.search(r"示例|输出|参数[:：]", p):
                    desc += "：" + p
        inputs, outputs, selectors, required_sets = {}, {}, [], []
        for b in blocks:
            p, r, out, fn = tables(b["lines"])
            if p:
                required_sets.append(r)
            selectors.extend(fn)
            for k, definition in p.items():
                inputs.setdefault(k, []).append(definition)
            for k, definition in out.items():
                outputs.setdefault(k, []).append(definition)
        required = set.intersection(*required_sets) if required_sets else set()
        # A mixed table with alternate keys and no explicit nesting column
        # does not define a confirmed JSON location for its options.
        mixed_scope = any(re.match(rf"^\s*{KEY}/{KEY}\s{{2,}}", line)
                          for b in blocks for line in b["lines"])
        if mixed_scope:
            required.clear()
        body = {"type": "object", "additionalProperties": True,
                "properties": {k: merge_property(v) for k, v in sorted(inputs.items())}}
        if required:
            body["required"] = sorted(required)
        if mixed_scope:
            body["description"] = "官方表未区分请求的字段层级；字段说明仅供参考，不作为顶层必填约束。"
            body["x-ifind-documented-fields"] = body.pop("properties")
        response = {"type": "object", "additionalProperties": True,
                    "properties": {k: merge_property(v) for k, v in sorted(outputs.items())}}
        routes[n] = {"description": desc or f"调用同花顺公开 HTTP 资料中的 {n} 接口。", "body": body, "response": response,
                     "sources": [k for k, source in zip(SOURCES, found) if n in source],
                     "provenance": evidence,
                     "coverage": {"description": bool(desc), "request_fields": len(inputs), "response_fields": len(outputs)},
                     **({"documented_selectors": sorted(set(selectors))} if selectors else {})}
    return routes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual-text", type=Path, required=True)
    ap.add_argument("--manual-pdf", type=Path, required=True)
    ap.add_argument("--examples-html", type=Path, required=True)
    ap.add_argument("--web-manual-html", type=Path, required=True)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    sources = zip(SOURCES, (a.manual_pdf, a.examples_html, a.web_manual_html))
    inputs = (a.manual_text.read_text(), a.web_manual_html.read_text(), a.examples_html.read_text())
    if not all(URL_RE.search(source) for source in inputs):
        raise SystemExit("An official HTTP source has no recognizable endpoints; keeping the previous published catalog.")
    routes = compile_catalog(*inputs)
    data = {"sources": SOURCES, "sha256": {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in sources},
            "routes": routes}
    a.out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
