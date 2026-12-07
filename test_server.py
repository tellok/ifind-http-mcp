import base64,hashlib,io,json,os,unittest
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit
import server
class Fake:
    def __init__(self,results):self.results=list(results);self.calls=[]
    def open(self,r,timeout):
        self.calls.append(r)
        value = self.results.pop(0)
        return io.BytesIO(value if isinstance(value, bytes) else json.dumps(value).encode())
class Suite(unittest.TestCase):
    def client(self,*results):
        f=Fake(results)
        with patch.dict(os.environ,{server.REFRESH_TOKEN_ENV:"synthetic-refresh"}): c=server.Client(f)
        return c,f
    def test_refresh_token_environment_names(self):
        cases = (
            ({server.REFRESH_TOKEN_ENV: " official ", "IFIND_API_REFRESH_TOKEN": "uppercase",
              "IFIND_REFRESH_TOKEN": "legacy"}, "official"),
            ({server.REFRESH_TOKEN_ENV: " ", "IFIND_API_REFRESH_TOKEN": " uppercase ",
              "IFIND_REFRESH_TOKEN": "legacy"}, "uppercase"),
            ({"IFIND_REFRESH_TOKEN": " legacy "}, "legacy"),
            ({}, ""),
        )
        for env, expected in cases:
            with self.subTest(names=tuple(env)), patch.dict(os.environ, env, clear=True):
                self.assertEqual(server.Client(Fake([])).refresh, expected)

    def test_catalog(self):
        self.assertEqual(len(server.ROUTES),33)
        self.assertEqual(len(server.TOOLS),35)
        self.assertEqual(len(server.WRITES | server.PMS_READS),11)
        for tool in server.TOOLS:
            self.assertTrue(tool["description"])
            self.assertEqual(tool["inputSchema"]["type"],"object")
            self.assertEqual(tool["outputSchema"]["type"],"object")
        route=server.ROUTES["real_time_quotation"]
        self.assertEqual(route["body"]["properties"]["codes"]["type"],"string")
        self.assertIn("description",route["response"]["properties"]["errorcode"])
        self.assertNotIn("type",route["response"]["properties"]["errorcode"])
        self.assertIn("official_pdf",route["sources"])
        self.assertFalse(server.ROUTES["snap_shot"]["body"]["properties"])
        self.assertNotIn("required",server.ROUTES["get_thscode"]["body"])
        self.assertNotIn("access_token",server.AUTH_SCHEMA["properties"])
    def test_native_skill_and_guide_without_credentials(self):
        from skill_resources import EXTENSION, SKILL_URI, SKILL_URI_PREFIX, SkillBundle

        files = {
            "SKILL.md": b"---\nname: ifind-data-api\ndescription: Test field reference\n---\n# Guide\n",
            "references/使用说明.md": b"Use a security code and indicator.",
            "assets/example.bin": b"\x00\xff",
        }
        bundle = SkillBundle({
            "frontmatter": {"name": "ifind-data-api", "description": "Test field reference",
                            "metadata": {"version": "test"}},
            "files": {name: base64.b64encode(data).decode() for name, data in files.items()},
        })
        f = Fake([])
        with patch.object(server, "SKILLS", bundle), patch.dict(os.environ, {}, clear=True):
            c = server.Client(f)
            for method in ("initialize", "server/discover"):
                protocol = server.dispatch(c, method, {})
                self.assertIn(EXTENSION, protocol["capabilities"]["extensions"])
                self.assertIn("resources", protocol["capabilities"])
                self.assertIn("ifind_get_skill_guide", protocol["instructions"])
            self.assertNotIn("ifind_read_official_docs", server.INDEX)
            listing = server.dispatch(c, "skills/list", {})
            self.assertEqual(listing["resultType"], "complete")
            item = server.dispatch(c, "skills/get", {"uri": SKILL_URI})["skill"]
            self.assertEqual(listing["skills"], [item])
            self.assertEqual(item["frontmatter"]["metadata"]["version"], "test")
            resources = server.dispatch(c, "resources/list", {})["resources"]
            self.assertEqual({x["uri"] for x in resources}, {x["uri"] for x in item["resources"]})
            for resource in item["resources"]:
                name = unquote(resource["uri"].removeprefix(SKILL_URI_PREFIX))
                data = files[name]
                result = server.dispatch(c, "resources/read", {"uri": resource["uri"]})["contents"][0]
                content = result["text"].encode() if "text" in result else base64.b64decode(result["blob"])
                self.assertEqual(content, data)
                self.assertEqual(resource["size"], len(data))
                self.assertEqual(resource["digest"], "sha256:" + hashlib.sha256(data).hexdigest())
            guide = c.invoke(server.GUIDE_TOOL, {})["structuredContent"]
            self.assertEqual(guide["uri"], SKILL_URI)
            self.assertEqual(guide["text"], files["SKILL.md"].decode())
            guide = c.invoke(server.GUIDE_TOOL, {"skill": "ifind-data-api", "file": "references/使用说明.md"})
            self.assertEqual(guide["content"][0]["text"], files["references/使用说明.md"].decode())
            self.assertIn("%", guide["structuredContent"]["uri"])
            with self.assertRaises(server.Fail):
                c.invoke(server.GUIDE_TOOL, {"file": "../SKILL.md"})
            with self.assertRaises(ValueError):
                server.dispatch(c, "resources/read", {"uri": "file:///etc/passwd"})
        self.assertEqual(f.calls, [])

    def test_read_and_retry(self):
        c,f=self.client({"data":{"access_token":"secret-a"}},{"errorcode":-1302},{"data":{"access_token":"secret-b"}},{"errorcode":0,"tables":[],"access_token":"secret-b","echo":"synthetic-refresh"})
        r=c.invoke("ifind_real_time_quotation",{"body":{"codes":"600839.SH","indicators":"latest"}})
        self.assertFalse(r["isError"]); self.assertEqual(len(f.calls),4)
        self.assertTrue(f.calls[0].full_url.endswith("/get_access_token"))
        self.assertEqual(f.calls[3].get_header("Access_token"),"secret-b")
        self.assertNotIn("secret-",json.dumps(r)); self.assertNotIn("synthetic-refresh",json.dumps(r))
    def test_write_requires_confirmation(self):
        c,f=self.client()
        for n,p in [("ifind_update_access_token",{}),("ifind_portfolio_manage",{"body":{"func":"deal"}}),("ifind_portfolio_manage",{"body":{"func":"invented"}})]:
            with self.assertRaises(server.Fail):c.invoke(n,p)
        self.assertEqual(len(f.calls),0)
    def test_official_skill_http_queries(self):
        cases = {
            "get_announcement_class": {"market": "A股"},
            "get_blocks": {"query": "上证50"},
            "get_entities": {"entities": ["同花顺", "四川长虹"]},
            "get_financial_pit": {"indicator": "ths_np_stock"},
            "get_highfreq_realtime_indicators": {"function": "THS_RQ", "market": "股票"},
            "get_history_quotes_indicators": {"market": "通用指标"},
            "get_indicator_params": {"indicator": "ths_np_stock"},
            "get_indicators": {"indicators": ["净利润"]},
            "get_limit_policy": {},
            "get_remaining_quota": {},
            "search_edb": {"query": "中国GDP"},
            "search_error": {"errorcode": "-4210"},
        }
        self.assertEqual(set(cases), set(server.SKILL_ROUTES) - {"feedback_submit"})
        for name, query in cases.items():
            with self.subTest(name=name):
                expected = b"EDB result" if name == "search_edb" else {"errorcode": 0}
                client, upstream = self.client({"data": {"access_token": "synthetic-access"}}, expected)
                result = client.invoke("ifind_" + name, {"query": query} if query else {})
                auth, request = upstream.calls
                endpoint = server.SKILL_ROUTES[name]["endpoint"]
                self.assertTrue(auth.full_url.endswith("/api/v1/get_access_token"))
                self.assertEqual(request.get_method(), "GET")
                self.assertIsNone(request.data)
                self.assertEqual(request.get_header("Access_token"), "synthetic-access")
                parsed = urlsplit(request.full_url)
                self.assertEqual(parsed.path, "/ds_service_basic/api/v1/" + endpoint)
                info = server.INDEX["ifind_" + name]["_meta"]["ifind-http-mcp/documentation"]
                self.assertEqual(info["method"], "GET")
                self.assertEqual(urlsplit(info["url"]).path, parsed.path)
                self.assertFalse(result["isError"])
                self.assertNotIn("synthetic-access", json.dumps(result))
                if name == "get_entities":
                    params = parse_qs(parsed.query)
                    self.assertEqual(params["market"], ["A股"])
                    self.assertEqual(json.loads(params["entities"][0]), query["entities"])
                if name == "search_edb":
                    self.assertEqual(result["structuredContent"], {"data": "EDB result"})

    def test_feedback_requires_confirmation_and_is_not_replayed(self):
        client, upstream = self.client({"data": {"access_token": "synthetic-access"}}, {"errorcode": -1010})
        args = {"query": {"feedback_content": "Synthetic feedback"}}
        with self.assertRaises(server.Fail):
            client.invoke("ifind_feedback_submit", args)
        with self.assertRaises(server.Fail):
            client.invoke("ifind_feedback_submit", {"query": {"feedback_content": "x" * 1001}, "confirm": True})
        self.assertEqual(upstream.calls, [])
        result = client.invoke("ifind_feedback_submit", {**args, "confirm": True})
        self.assertTrue(result["isError"])
        self.assertEqual(len(upstream.calls), 2)
        self.assertEqual(upstream.calls[1].get_method(), "GET")
        self.assertFalse(server.INDEX["ifind_feedback_submit"]["annotations"]["readOnlyHint"])

    def test_history_data_posts_to_the_documented_path(self):
        client, upstream = self.client({"data": {"access_token": "synthetic-access"}}, {"errorcode": -4210})
        body = {"codes": "600519.SH", "indicators": "close", "startdate": "2026-06-02", "enddate": "2026-06-02"}
        result = client.invoke("ifind_history_data", {"body": body})
        self.assertEqual(upstream.calls[1].full_url, server.BASE + "history_data")
        self.assertEqual(json.loads(upstream.calls[1].data), body)
        self.assertTrue(result["isError"])

    def test_mixed_table_options_do_not_become_top_level_required(self):
        c,f=self.client({"data":{"access_token":"synthetic-new"}},{"errorcode":0})
        r=c.invoke("ifind_get_thscode",{"body":{"seccode":"300033","functionpara":{"mode":"seccode"}}})
        self.assertFalse(r["isError"])
        self.assertEqual(len(f.calls),2)
    def test_multipart(self):
        c,f=self.client({"data":{"access_token":"abc"}},{"errorcode":0})
        r=c.invoke("ifind_portfolio_manage",{"confirm":True,"body":{"func":"fileimport","portfid":1},"file":{"filename":"input.xlsx","content_base64":"ZHVtbXk="}})
        self.assertFalse(r["isError"])
        self.assertIn(b'name="file"; filename="input.xlsx"',f.calls[1].data)
        self.assertTrue(f.calls[1].get_header("Content-type").startswith("multipart/form-data"))
    def test_pagination(self):
        c,_=self.client()
        original={"data":[list(range(15000))]}
        x=c.format(original)["structuredContent"]; pages=[x["json_fragment"]]
        for i in range(2,x["pages"]+1):pages.append(c.invoke("ifind_read_result_page",{"result_id":x["result_id"],"page":i})["structuredContent"]["json_fragment"])
        self.assertEqual(json.loads("".join(pages)),original)
if __name__=="__main__":unittest.main()
