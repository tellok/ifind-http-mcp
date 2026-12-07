import io,json,os,unittest
from unittest.mock import patch
import server
class Fake:
    def __init__(self,results):self.results=list(results);self.calls=[]
    def open(self,r,timeout):
        self.calls.append(r)
        return io.BytesIO(json.dumps(self.results.pop(0)).encode())
class Suite(unittest.TestCase):
    def client(self,*results):
        f=Fake(results)
        with patch.dict(os.environ,{"IFIND_REFRESH_TOKEN":"synthetic-refresh"}): c=server.Client(f)
        return c,f
    def test_catalog(self):
        self.assertEqual(len(server.ROUTES),19)
        self.assertEqual(len(server.TOOLS),21)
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
    def test_docs_first_and_without_credentials(self):
        protocol=server.dispatch(None,"initialize",{})
        self.assertTrue(protocol["instructions"].startswith("MUST call ifind_read_official_docs"))
        for t in server.TOOLS:
            self.assertTrue(t["description"].startswith("MUST call"))
        with patch.dict(os.environ,{"IFIND_REFRESH_TOKEN":""}):
            f=Fake([])
            c=server.Client(f)
        end=c.invoke(server.DOC_TOOL,{"tool_name":"ifind_real_time_quotation"})
        self.assertFalse(end["isError"])
        docs=end["structuredContent"]["documents"]
        self.assertTrue(docs[0]["url"].startswith(server.CATALOG["sources"]["web_manual"]+"#"))
        self.assertTrue(any(x.get("pdf_page") for x in docs))
        self.assertNotIn("tool_name",c.invoke(server.DOC_TOOL,{})["structuredContent"])
        with self.assertRaises(server.Fail):
            c.invoke(server.DOC_TOOL,{"tool_name":"https://example.invalid/"})
        self.assertEqual(f.calls,[])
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
