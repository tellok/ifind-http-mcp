#!/usr/bin/env python3
"""iFinD HTTP to local MCP stdio. No credential material in MCP responses."""
import base64, binascii, json, os, re, secrets, sys, time
from collections import OrderedDict
from pathlib import Path
from urllib import request, error
from urllib.parse import urlencode

from skill_http_catalog import SKILL_API_BASE, SKILL_DATA_ROUTES, SKILL_ROUTES, SKILL_SOURCE
from skill_resources import (
    EXTENSION, GUIDE_INPUT, GUIDE_TOOL, GUIDANCE, SKILL_METHODS, SKILL_NAME, SkillBundle, cacheable,
)
CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text())
SOURCES = CATALOG["sources"]
ROUTES = CATALOG["routes"]
# Allow source-tree runs with the checked-in catalog fixture.
if "official_skill" not in SOURCES:
    SOURCES = {**SOURCES, "official_skill": SKILL_SOURCE}
    ROUTES = {**ROUTES, **SKILL_DATA_ROUTES, **SKILL_ROUTES}
VERSION = Path(__file__).with_name("VERSION").read_text().strip()
BASE = "https://quantapi.51ifind.com/api/v1/"
REFRESH_TOKEN_ENV = "ifind_api_refresh_token"
SEP = "ifind_"
SKILLS = SkillBundle.load()
LATEST_PROTO = "2026-07-28"
SERVER_INSTRUCTIONS = (
    GUIDANCE + " Use the provider's field names in body. "
    "PMS writes, provider feedback and forced token rotation require explicit user confirmation."
)
MAX_BODY = 32 * 1024 * 1024
MAX_CHUNK = 48_000
# Runtime policy is independent of scraped docs and is never metadata.
WRITES = {"newportf", "importf", "fileimport", "cashacs", "deal"}
PMS_READS = {"query_commit", "query_exchange_records", "query_overview",
             "query_positions", "query_perform", "query_risk_profits"}

def obj(props, required=(), description=None):
    schema = {"type": "object", "properties": props, "required": list(required), "additionalProperties": True}
    if description:
        schema["description"] = description
    return schema

PAGE_PROPS = {
    "result_id": {"type": "string", "description": "本次 MCP 会话的分页缓存 ID。"},
    "pages": {"type": "integer", "minimum": 1, "description": "缓存结果的总页数。"},
    "page": {"type": "integer", "minimum": 1, "description": "从 1 开始的当前页码。"},
    "json_fragment": {"type": "string", "description": "拼接全部页后可解析的 JSON 片段。"},
    "notice": {"type": "string", "description": "分页缓存提示。"},
}
PAGE_SCHEMA = obj(PAGE_PROPS, ("result_id", "pages", "page", "json_fragment"))
AUTH_SCHEMA = obj({
    "authenticated": {"type": "boolean", "description": "鉴权成功状态。"},
    "rotation": {"type": "boolean", "description": "本次是否强制换发。"},
}, ("authenticated", "rotation"), "MCP 不向调用者返回任何登录凭证。")
ERROR_SCHEMA = obj({"error": {"type": "string", "description": "MCP 错误说明。"}}, ("error",))

GUIDE_OUTPUT = obj({
    "skill": {"type": "string", "enum": [SKILL_NAME]},
    "file": {"type": "string"},
    "uri": {"type": "string", "format": "uri"},
    "text": {"type": "string"},
}, ("skill", "file", "uri", "text"))


def result_schema(success, paginate):
    variants = [success, ERROR_SCHEMA]
    if paginate:
        variants.append(PAGE_SCHEMA)
    return {"type": "object", "anyOf": variants}
PROTO = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
REDACT = {"token","refreshtoken","accesstoken","authorization","apikey","password","cookie","secret"}
class Fail(Exception): pass
class HTTPFail(Fail):
    def __init__(self, status): self.status=status; super().__init__(f"iFinD HTTP {status}")
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *unused, **kw): return None
def enc(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(",",":"))
def upstream_url(name, route):
    if route.get("method") == "GET":
        return SKILL_API_BASE + route["endpoint"]
    return BASE + route.get("endpoint", name)


def make_tools():
    result=[{
        "name": GUIDE_TOOL,
        "description": "Read the bundled official iFinD API Skill when native MCP Skills are unavailable. "
                       "Defaults to the ifind-data-api SKILL.md. Use file for a relevant reference. "
                       "This read-only tool requires no iFinD credentials.",
        "inputSchema": GUIDE_INPUT, "outputSchema": result_schema(GUIDE_OUTPUT, False),
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    }]
    for n,e in ROUTES.items():
        p = {}
        required = []
        auth = n in ("get_access_token", "update_access_token")
        auxiliary = e.get("method") == "GET"
        if auxiliary:
            if e["body"]["properties"] or e["body"].get("additionalProperties"):
                p["query"] = e["body"]
            if e["body"].get("required"):
                required.append("query")
        elif not auth:
            p["body"] = dict(e["body"])
            if "description" not in p["body"]:
                p["body"]["description"] = ("iFinD HTTP 文档中可提取的请求字段。" if e["coverage"]["request_fields"]
                                             else "官方资料未声明可机器验证的请求字段；不把示例当契约。")
            p["language"] = {"type":"string","enum":["cn","en"],"description":"iFinD ifindlang 请求头；默认 cn。"}
            if n != "get_data_volume":
                required.append("body")
        if n == "update_access_token" or e.get("mutates"):
            required.append("confirm")
        if n in ("update_access_token", "portfolio_manage") or e.get("mutates"):
            p["confirm"] = {"type":"boolean","const":True,
                            "description":"仅在用户明确确认相关操作后传 true。"}
        if n=="portfolio_manage":
            body_props = dict(p["body"].get("properties", {}))
            file_info = body_props.pop("file", {})
            p["body"]["properties"] = body_props
            p["file"]={"type":"object","description":file_info.get("description", "")+"。仅 fileimport；文件名和 Base64 内容，不读取本地路径。","properties":{"filename":{"type":"string"},"content_base64":{"type":"string"}},"required":["filename","content_base64"],"additionalProperties":False}
        mutates = n in ("update_access_token", "portfolio_manage") or e.get("mutates", False)
        response = dict(e["response"])
        if auxiliary:
            response["description"] = "官方 Skill 辅助接口的响应，直接返回的列表或文本放在 data 字段中。"
        else:
            response["description"] = ("iFinD HTTP 文档中的已声明响应字段；允许额外字段。"
                                       if e["coverage"]["response_fields"]
                                       else "官方资料未声明可机器验证的响应字段。")
        # A table can list names/comments without defining nullability,
        # optionality or nested wire structure. Do not invent them.
        description = e["description"] + "\n\n" + GUIDANCE
        if auth:
            description += "。仅返回鉴权状态，不返回任何凭证。"
        result.append({"name":SEP+n,"description":description,
            "outputSchema":result_schema(AUTH_SCHEMA if auth else response, not auth),
            "_meta":{"ifind-http-mcp/documentation":{
                "method":e.get("method","POST"),"url":upstream_url(n,e),
                "sources":{k:SOURCES[k] for k in e["sources"]},
                "provenance":e["provenance"],"coverage":e["coverage"]}},
            "inputSchema":{"type":"object","properties":p,"required":required,"additionalProperties":False},
            "annotations":{"readOnlyHint":not mutates,
                           "destructiveHint":n in ("update_access_token","portfolio_manage"),
                           "openWorldHint":True}})
    result.append({"name":SEP+"read_result_page","description":"读取本次 MCP 进程缓存的大结果，返回指定页的原始 JSON 片段。","inputSchema":{"type":"object","properties":{"result_id":{"type":"string","description":"初次分页响应给出的缓存 ID。"},"page":{"type":"integer","minimum":1,"description":"要读取的页码，从 1 开始。"}},"required":["result_id","page"],"additionalProperties":False},"outputSchema":result_schema(PAGE_SCHEMA,False),"annotations":{"readOnlyHint":True,"openWorldHint":False}})
    return result
TOOLS=make_tools()
INDEX={t["name"]:t for t in TOOLS}
def check(obj,schema,label="arguments"):
    typ=schema.get("type")
    tests={"object":lambda:isinstance(obj,dict),"string":lambda:isinstance(obj,str),"array":lambda:isinstance(obj,list),"boolean":lambda:type(obj)is bool,"integer":lambda:type(obj)is int,"number":lambda:type(obj) in (int,float)}
    if typ and not tests[typ]():raise Fail(f"{label} 必须是 {typ}")
    if "const" in schema and obj is not schema["const"]:raise Fail(f"{label} 需要用户显式确认")
    if "enum" in schema and obj not in schema["enum"]:raise Fail(f"{label} 值不在官方支持范围")
    if type(obj)is int and "minimum" in schema and obj<schema["minimum"]:raise Fail(f"{label} 数值过小")
    if isinstance(obj,dict) and (typ=="object" or "properties" in schema):
        props=schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in obj:raise Fail(f"{label}.{k} 必填")
        if schema.get("additionalProperties") is False and set(obj)-set(props):raise Fail(f"{label} 含未声明字段")
        for k in obj.keys() & props.keys(): check(obj[k],props[k],f"{label}.{k}")
    if isinstance(obj,str):
        if len(obj.strip())<schema.get("minLength",0) or len(obj)>schema.get("maxLength",len(obj)):
            raise Fail(f"{label} 长度不在允许范围")
    if isinstance(obj,list) and "items" in schema:
        if len(obj)<schema.get("minItems",0) or len(obj)>schema.get("maxItems",len(obj)):
            raise Fail(f"{label} 元素数量不在允许范围")
        for x in obj: check(x,schema["items"],f"{label}[]")
def multipart(body,file):
    fn=file["filename"]
    if not re.fullmatch(r'[^"\x00-\x1f/\\]{1,128}\.(xlsx|xls|csv)',fn,re.I):raise Fail("导入文件名必须为 Excel 或 CSV 文件名，不接受路径")
    try: raw=base64.b64decode(file["content_base64"],validate=True)
    except (ValueError,binascii.Error):raise Fail("组合导入不是有效的 Base64") from None
    if not 0<len(raw)<=10*1024*1024:raise Fail("组合导入文件须为 1 字节至 10 MiB")
    boundary="ifind-mcp-"+secrets.token_hex(16)
    lines=[]
    for k,v in body.items():
        if not re.fullmatch("[A-Za-z0-9_]+",k):raise Fail("上传字段名无效")
        if k=="file":raise Fail("导入文件须由 file 参数提供")
        value=v if isinstance(v,str) else enc(v)
        lines.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{value}\r\n'.encode())
    lines.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{fn}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),raw,f'\r\n--{boundary}--\r\n'.encode()])
    return b"".join(lines),"multipart/form-data; boundary="+boundary
def provider_code(data):
    v=data.get("errorcode",data.get("errorCode",0)) if isinstance(data,dict) else 0
    try:return int(v)
    except (TypeError,ValueError):return None
class Client:
    def __init__(self,opener=None):
        self.refresh = (
            os.environ.get(REFRESH_TOKEN_ENV, "").strip()
            or os.environ.get("IFIND_API_REFRESH_TOKEN", "").strip()
            or os.environ.get("IFIND_REFRESH_TOKEN", "").strip()
        )
        self.access=""
        self.valid_until=0
        self.opener=opener or request.build_opener(NoRedirect())
        self.cache=OrderedDict()
    def http(self, endpoint, body, headers, file=None):
        if endpoint not in ROUTES:raise Fail("不支持非官方接口")
        route = ROUTES[endpoint]
        headers = {**headers, "Accept": "application/json"}
        method = route.get("method", "POST")
        url = upstream_url(endpoint, route)
        if method == "GET":
            query = urlencode({key: enc(value) if isinstance(value, (list, dict)) else value
                               for key, value in body.items()})
            if query:
                url += "?" + query
            data = None
        else:
            data, ctype = multipart(body,file) if file else (enc(body).encode(),"application/json")
            if len(data)>14*1024*1024:raise Fail("请求体过大")
            headers["Content-Type"] = ctype
        try:
            rq=request.Request(url, data=data, headers=headers, method=method)
            with self.opener.open(rq,timeout=40) as f:
                raw=f.read(MAX_BODY+1)
        except error.HTTPError as e:
            raise HTTPFail(e.code) from None
        except (TimeoutError,error.URLError,OSError):
            raise Fail("连接 iFinD 官方 HTTPS 接口失败或超时；未自动重发网络失败的请求。") from None
        if len(raw)>MAX_BODY:raise Fail("返回超过 32 MiB；缩小代码、范围或日期后分批查询。")
        try:return json.loads(raw,parse_constant=lambda s:None)
        except (ValueError,RecursionError):
            if route.get("allow_text"):
                return raw.decode("utf-8", errors="replace")
            raise Fail("iFinD 返回非预期的 JSON") from None
    def obtain(self,rotate=False,force=False):
        if not self.refresh or not re.fullmatch(r'[\x21-\x7e]+',self.refresh):
            raise Fail(f"未配置有效的 {REFRESH_TOKEN_ENV} 环境变量。")
        if not rotate and not force and self.access and time.monotonic()<self.valid_until:return
        route="update_access_token" if rotate else "get_access_token"
        d=self.http(route,{},{"refresh_token":self.refresh})
        code=provider_code(d)
        payload=d.get("data") if isinstance(d,dict) else None
        token=payload.get("access_token") if isinstance(payload,dict) else None
        if code!=0 or not isinstance(token,str) or not re.fullmatch(r'[\x21-\x7e]+',token):raise Fail(f"iFinD 鉴权未成功（代码：{code}）。请核对 refresh token 或账户权限。")
        self.access=token
        self.valid_until=time.monotonic()+3600
    def sanitize(self,value):
        if isinstance(value,dict):
            return {self.sanitize(k):self.sanitize(v) for k,v in value.items() if re.sub("[^a-z]","",k.lower()) not in REDACT}
        if isinstance(value,list):return [self.sanitize(v) for v in value]
        if isinstance(value,str):
            for token in (self.refresh,self.access):
                if token:value=value.replace(token,"[redacted]")
        return value
    def format(self,data,err=False):
        if not isinstance(data,dict):data={"data":data}
        s=enc(data)
        if len(s)>MAX_CHUNK:
            uid=secrets.token_urlsafe(18)
            while len(self.cache)>=2:self.cache.popitem(last=False)
            pages=[s[i:i+MAX_CHUNK] for i in range(0,len(s),MAX_CHUNK)]
            self.cache[uid]=(time.monotonic()+600,pages)
            data={"result_id":uid,"pages":len(pages),"page":1,"json_fragment":pages[0],
                  "notice":"合并各页 json_fragment 后解析；缓存有效 10 分钟。"}
            s=enc(data)
        return {"content":[{"type":"text","text":s}],"structuredContent":data,"isError":err}
    def invoke(self,name,args):
        if name not in INDEX:raise Fail("未知工具")
        check(args,INDEX[name]["inputSchema"])
        if name == GUIDE_TOOL:
            if SKILLS is None:
                raise Fail("The build-time iFinD skill bundle is missing. Run python3 -m scripts.bundle_skill.")
            try:
                guide = SKILLS.guide(args.get("file", "SKILL.md"))
            except ValueError as e:
                raise Fail(str(e)) from None
            return {
                "content": [{"type": "text", "text": guide["text"]}],
                "structuredContent": guide,
                "isError": False,
            }
        endpoint=name[len(SEP):]
        if endpoint=="read_result_page":
            uid,i=args["result_id"],args["page"]
            expires,pages=self.cache.get(uid,(0,[]))
            if time.monotonic()>=expires or i>len(pages):raise Fail("结果已过期或页码无效。")
            return self.format_page(uid,i,pages)
        if endpoint in ("get_access_token","update_access_token"):
            self.obtain(rotate=endpoint=="update_access_token",force=True)
            return self.format({"authenticated":True,"rotation":endpoint=="update_access_token"})
        route = ROUTES[endpoint]
        auxiliary = route.get("method") == "GET"
        if auxiliary:
            b = {key: prop["default"] for key, prop in route["body"]["properties"].items() if "default" in prop}
            b.update(args.get("query", {}))
        else:
            b = args.get("body", {})
        file=args.get("file")
        if endpoint=="portfolio_manage" and b.get("func") not in WRITES | PMS_READS:
            raise Fail("不支持的 PMS 台账操作。")
        write = route.get("mutates", False) or (endpoint == "portfolio_manage" and b.get("func") in WRITES)
        if write and args.get("confirm") is not True:raise Fail("此操作需要用户显式确认。")
        if bool(file)!=(endpoint=="portfolio_manage" and b.get("func")=="fileimport"):raise Fail("只有 fileimport 允许且要求 file 参数。")
        self.obtain()
        def once():
            headers = {"access_token": self.access}
            if not auxiliary:
                headers["ifindlang"] = args.get("language", "cn")
            return self.http(endpoint, b, headers, file)
        try:
            d=once()
        except HTTPFail as e:
            if write or e.status!=401:raise
            self.obtain(force=True);d=once()
        else:
            if not write and provider_code(d) in (-1010,-1302):
                self.obtain(force=True);d=once()
        return self.format(self.sanitize(d),provider_code(d)!=0)
    @staticmethod
    def format_page(uid,i,pages):
        d={"result_id":uid,"pages":len(pages),"page":i,"json_fragment":pages[i-1]}
        return {"content":[{"type":"text","text":enc(d)}],"structuredContent":d,"isError":False}
def capabilities():
    result = {"tools": {}}
    if SKILLS is not None:
        result.update(resources={}, extensions={EXTENSION: {}})
    return result


def dispatch(client,m,p):
    if m == "server/discover":
        return cacheable(supportedVersions=[LATEST_PROTO], capabilities=capabilities(),
                         _meta={"io.modelcontextprotocol/serverInfo": {"name": "ifind-http-mcp", "version": VERSION}},
                         instructions=SERVER_INSTRUCTIONS)
    if m=="initialize":
        requested=p.get("protocolVersion")
        return {"protocolVersion":requested if requested in PROTO else "2025-11-25",
          "capabilities":capabilities(),"serverInfo":{"name":"ifind-http-mcp","version":VERSION},
          "instructions":SERVER_INSTRUCTIONS}
    if m in SKILL_METHODS:
        if SKILLS is None:
            raise KeyError(m)
        return SKILLS.dispatch(m, p)
    if m=="tools/list": return {"tools":TOOLS}
    if m=="ping": return {}
    if m=="tools/call":
        try:return client.invoke(p.get("name"),p.get("arguments",{}))
        except Fail as e:return client.format({"error":str(e)},True)
    raise KeyError(m)
def main():
    c=Client()
    for line in sys.stdin.buffer:
        req=None
        try:
            req=json.loads(line)
            if not isinstance(req,dict) or req.get("jsonrpc")!="2.0":raise ValueError()
            if "id" not in req:continue
            p=req.get("params") or {}
            if not isinstance(p,dict) or not isinstance(req.get("method"),str):raise ValueError()
            method = req["method"]
            result = dispatch(c, method, p)
            meta = p.get("_meta")
            if isinstance(meta, dict) and meta.get("io.modelcontextprotocol/protocolVersion") == LATEST_PROTO:
                result = cacheable(**result) if method == "tools/list" else {"resultType": "complete", **result}
            out = {"result": result}
        except KeyError:out={"error":{"code":-32601,"message":"Method not found"}}
        except (ValueError,TypeError):out={"error":{"code":-32602,"message":"Invalid request or params"}}
        except Exception:out={"error":{"code":-32603,"message":"Internal error"}}
        print(enc({"jsonrpc":"2.0","id":req.get("id") if isinstance(req,dict) else None,**out}),flush=True)
if __name__=="__main__":main()
