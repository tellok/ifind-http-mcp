"""Build the MCP route inventory from the official iFinD manual and HTML examples (no code from either is executed)."""
import argparse, hashlib, json, re
from pathlib import Path
DOC="https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/"
META={
"get_access_token":("验证 iFinD HTTP 鉴权；仅返回状态，不返回访问凭证。",""),
"update_access_token":("强制换发访问凭证，会使其他客户端现有 access_token 失效。仅在用户明确确认后调用；不会返回凭证。",""),
"basic_data_service":("查询基础数据及财务指标。","codes indipara"),
"date_sequence":("按日期序列查询指标。","codes startdate enddate indipara functionpara"),
"cmd_history_quotation":("查询历史行情。","codes indicators startdate enddate functionpara"),
"high_frequency":("查询日内或历史高频序列。","codes indicators starttime endtime functionpara"),
"real_time_quotation":("查询实时行情。","codes indicators"),
"snap_shot":("查询指定时间范围的日内快照（tick）。","codes indicators starttime endtime functionpara"),
"edb_service":("查询经济数据库指标。","indicators startdate enddate functionpara"),
"data_pool":("查询板块成分及数据池报表。","reportname functionpara outputpara"),
"portfolio_manage":("操作 iFinD PMS 投资组合台账；包含查询及明确确认后的台账变更，不提交券商订单。","func name group portfid functionpara importdata outputpara"),
"smart_stock_picking":("按问财语句查找证券。","searchstring searchtype"),
"fund_valuation":("查询基金盘中实时估值。","codes functionpara outputpara"),
"final_fund_valuation":("查询基金日最终估值。","codes functionpara outputpara"),
"get_trade_dates":("查询交易日、日历日或日期偏移。日期偏移在 functionpara 传 offset、output 等。","marketcode functionpara startdate enddate"),
"get_data_volume":("查询账户数据用量，不需要请求体参数。",""),
"get_error_message":("查 iFinD 错误码的含义。","errorcode"),
"get_thscode":("把行情代码或简称转换成同花顺证券代码。","seccode secname functionpara"),
"report_query":("查询证券公告；返回公告元数据及原文链接。","codes functionpara beginrDate endrDate outputpara"),
}
STR={
"codes":"同花顺证券代码；分隔符按该接口的官方口径。",
"indicators":"逗号分隔的指标 ID，保持官方拼写。",
"indipara":"指标对象列表；每项含 indicator，按需附 indiparams。",
"functionpara":"原样传递官方接口的嵌套参数。字段名、大小写和字符串枚举保持原样。",
"reportname":"官方数据池报表 ID。","outputpara":"官方输出字段串。",
"searchstring":"问财自然语言查询表达式。","searchtype":"iFinD 问财品类代码。",
"marketcode":"同花顺交易所代码，例如 212001。",
"seccode":"原行情代码。","secname":"原证券简称。","errorcode":"供应商返回的数值错误码。",
"func":"iFinD 组合管理功能编码。","group":"PMS 组合分组 ID。",
"portfid":"PMS 组合 ID。","name":"PMS 组合名称。"}
def field(k):
 desc=STR.get(k, "iFinD 官方日期或时点参数。" if k.lower().endswith(('date','time')) else "按 iFinD 文档传递。")
 ty={"functionpara":"object","group":"integer","portfid":"integer","errorcode":"integer","indipara":"array","importdata":"array"}.get(k,"string")
 f={"type":ty,"description":desc}
 if k=="indipara":
  f["items"]={"type":"object","required":["indicator"],"properties":{"indicator":{"type":"string","description":"官方指标 ID。"},"indiparams":{"type":"array","description":"按官方指标顺序传入的参数。","items":{}}},"additionalProperties":True}
 if k=="importdata":f["items"]={}
 return f
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--manual-text',type=Path,required=True);ap.add_argument('--manual-pdf',type=Path,required=True);ap.add_argument('--examples-html',type=Path,required=True);ap.add_argument('--web-manual-html',type=Path,required=True);ap.add_argument('out',type=Path);a=ap.parse_args()
 files=[a.manual_text,a.examples_html,a.web_manual_html]
 payload=[p.read_text() for p in files]; segments=[set(re.findall(r'/api/v1/\s*([a-z][a-z0-9_]+)',s)) for s in payload]
 routes=set.union(*segments)
 if routes!=set(META):raise SystemExit(f"Official inventory drift. New: {sorted(routes-set(META))}; missing: {sorted(set(META)-routes)}. Review before build.")
 section=payload[0].split('9、组合管理')[-1].split('10、智能选股')[0]
 funcs=sorted(set(re.findall(r'"func"\s*:\s*"([a-z_]+)"',section)))
 wanted={'newportf','importf','fileimport','query_commit','cashacs','deal','query_exchange_records','query_overview','query_positions','query_perform','query_risk_profits'}
 if not wanted <= set(funcs):raise SystemExit(f"Portfolio handbook mismatch {funcs}")
 req={"real_time_quotation":["codes","indicators"],"errorcode":[], "get_error_message":["errorcode"],"smart_stock_picking":["searchstring","searchtype"],"portfolio_manage":["func"]}
 info={}
 for n in sorted(routes):
  desc,keys=META[n]; props={k:field(k) for k in keys.split()}; body={"type":"object","properties":props,"additionalProperties":True}
  if n in req and req[n]:body["required"]=req[n]
  if n=="portfolio_manage": props["func"]["enum"]=sorted(wanted)
  info[n]={"description":desc,"body":body,"sources":[i for i,subset in zip(["official_pdf","examples","web_manual"],segments) if n in subset]}
 a.out.write_text(json.dumps({"sources":{"official_pdf":DOC+"download.html","examples":DOC+"example.html","web_manual":DOC+"help-center/manual.html"},"sha256":{k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in [("official_pdf",a.manual_pdf),("examples",a.examples_html),("web_manual",a.web_manual_html)]},"routes":info},indent=2,ensure_ascii=False)+"\n")
if __name__=='__main__':main()
