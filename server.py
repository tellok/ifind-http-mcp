#!/usr/bin/env python3
"""iFinD HTTP to local MCP stdio. No credential material in MCP responses."""
import base64, binascii, json, os, re, secrets, sys, time
from collections import OrderedDict
from pathlib import Path
from urllib import request, error
CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text())
ROUTES = CATALOG["routes"]
VERSION = Path(__file__).with_name("VERSION").read_text().strip()
BASE = "https://quantapi.51ifind.com/api/v1/"
SEP = "ifind_"
MAX_BODY = 32 * 1024 * 1024
MAX_CHUNK = 48_000
WRITES = {"newportf", "importf", "fileimport", "cashacs", "deal"}
PROTO = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
REDACT = {"token","refreshtoken","accesstoken","authorization","apikey","password","cookie","secret"}
class Fail(Exception): pass
class HTTPFail(Fail):
    def __init__(self, status): self.status=status; super().__init__(f"iFinD HTTP {status}")
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *unused, **kw): return None
def enc(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(",",":"))
def make_tools():
    result=[]
    for n,e in ROUTES.items():
        p={}
        if n not in ("get_access_token","update_access_token"):
            p["body"]=e["body"]; p["language"]={"type":"string","enum":["cn","en"],"description":"iFinD ifindlang 请求头；默认 cn。"}
        if n in ("update_access_token","portfolio_manage"):
            p["confirm"]= {"type":"boolean","const":True,"description":"用户明确确认这项凭证或组合台账变更时才传 true；不要自行确认。"}
        if n=="portfolio_manage":
            p["file"]={"type":"object","description":"仅 fileimport 使用；显式提供 Excel 文件名和 Base64 内容，不从本地路径自动读取。","properties":{"filename":{"type":"string"},"content_base64":{"type":"string"}},"required":["filename","content_base64"],"additionalProperties":False}
        required=["confirm"] if n=="update_access_token" else ["body"] if n not in ("get_access_token","get_data_volume") else []
        result.append({"name":SEP+n,"description":e["description"],
            "inputSchema":{"type":"object","properties":p,"required":required,"additionalProperties":False},
            "annotations":{"readOnlyHint":n not in ("update_access_token","portfolio_manage"),"destructiveHint":n in ("update_access_token","portfolio_manage"),"openWorldHint":True}})
    result.append({"name":SEP+"read_result_page","description":"读取本次 MCP 进程缓存的大结果；返回指定页的原始 JSON 片段。","inputSchema":{"type":"object","properties":{"result_id":{"type":"string"},"page":{"type":"integer","minimum":1}},"required":["result_id","page"],"additionalProperties":False},"annotations":{"readOnlyHint":True,"openWorldHint":False}})
    return result
TOOLS=make_tools()
INDEX={t["name"]:t for t in TOOLS}
def check(obj,schema,label="arguments"):
    typ=schema.get("type")
    tests={"object":lambda:isinstance(obj,dict),"string":lambda:isinstance(obj,str),"array":lambda:isinstance(obj,list),"boolean":lambda:type(obj)is bool,"integer":lambda:type(obj)is int}
    if typ and not tests[typ]():raise Fail(f"{label} 必须是 {typ}")
    if "const" in schema and obj is not schema["const"]:raise Fail(f"{label} 需要用户显式确认")
    if "enum" in schema and obj not in schema["enum"]:raise Fail(f"{label} 值不在官方支持范围")
    if type(obj)is int and "minimum" in schema and obj<schema["minimum"]:raise Fail(f"{label} 数值过小")
    if isinstance(obj,dict) and typ=="object":
        props=schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in obj:raise Fail(f"{label}.{k} 必填")
        if schema.get("additionalProperties") is False and set(obj)-set(props):raise Fail(f"{label} 含未声明字段")
        for k in obj.keys() & props.keys(): check(obj[k],props[k],f"{label}.{k}")
    if isinstance(obj,list) and "items" in schema:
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
        self.refresh=os.environ.get("IFIND_REFRESH_TOKEN","").strip()
        self.access=""
        self.valid_until=0
        self.opener=opener or request.build_opener(NoRedirect())
        self.cache=OrderedDict()
    def http(self, endpoint, body, headers, file=None):
        if endpoint not in ROUTES:raise Fail("不支持非官方接口")
        data,ctype=multipart(body,file) if file else (enc(body).encode(),"application/json")
        if len(data)>14*1024*1024:raise Fail("请求体过大")
        try:
            rq=request.Request(BASE+endpoint,data=data,headers={**headers,"Content-Type":ctype,"Accept":"application/json"},method="POST")
            with self.opener.open(rq,timeout=40) as f:
                raw=f.read(MAX_BODY+1)
        except error.HTTPError as e:
            raise HTTPFail(e.code) from None
        except (TimeoutError,error.URLError,OSError):
            raise Fail("连接 iFinD 官方 HTTPS 接口失败或超时；未自动重发网络失败的请求。") from None
        if len(raw)>MAX_BODY:raise Fail("返回超过 32 MiB；缩小代码、范围或日期后分批查询。")
        try:return json.loads(raw,parse_constant=lambda s:None)
        except (ValueError,RecursionError):raise Fail("iFinD 返回非预期的 JSON") from None
    def obtain(self,rotate=False,force=False):
        if not self.refresh or not re.fullmatch(r'[\x21-\x7e]+',self.refresh):
            raise Fail("未配置有效的 IFIND_REFRESH_TOKEN 环境变量。")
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
        endpoint=name[len(SEP):]
        if endpoint=="read_result_page":
            uid,i=args["result_id"],args["page"]
            expires,pages=self.cache.get(uid,(0,[]))
            if time.monotonic()>=expires or i>len(pages):raise Fail("结果已过期或页码无效。")
            return self.format_page(uid,i,pages)
        if endpoint in ("get_access_token","update_access_token"):
            self.obtain(rotate=endpoint=="update_access_token",force=True)
            return self.format({"authenticated":True,"rotation":endpoint=="update_access_token"})
        b=args.get("body",{})
        file=args.get("file")
        write=endpoint=="portfolio_manage" and b.get("func") in WRITES
        if write and args.get("confirm") is not True:raise Fail("PMS 台账有变更，需用户显式确认。")
        if bool(file)!=(endpoint=="portfolio_manage" and b.get("func")=="fileimport"):raise Fail("只有 fileimport 允许且要求 file 参数。")
        self.obtain()
        def once():
            return self.http(endpoint,b,{"access_token":self.access,"ifindlang":args.get("language","cn")},file)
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
def dispatch(client,m,p):
    if m=="initialize":
        requested=p.get("protocolVersion")
        return {"protocolVersion":requested if requested in PROTO else "2025-11-25",
          "capabilities":{"tools":{}},"serverInfo":{"name":"ifind-http-mcp","version":VERSION},
          "instructions":"iFinD 官方 HTTP API。使用对应 ifind_* 工具，body 按供应商字段传参。组合写入和强制令牌换发须取得用户明确确认。"}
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
            out={"result":dispatch(c,req["method"],p)}
        except KeyError:out={"error":{"code":-32601,"message":"Method not found"}}
        except (ValueError,TypeError):out={"error":{"code":-32602,"message":"Invalid request or params"}}
        except Exception:out={"error":{"code":-32603,"message":"Internal error"}}
        print(enc({"jsonrpc":"2.0","id":req.get("id") if isinstance(req,dict) else None,**out}),flush=True)
if __name__=="__main__":main()
