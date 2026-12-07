from textwrap import dedent
import unittest

from generate_catalog import compile_catalog


class Extractor(unittest.TestCase):
    def test_published_contract_not_example(self):
        pdf = dedent("""
            1、演示接口
              https://quantapi.51ifind.com/api/v1/read_test
              formData
              key           是否必须       value                         示例
              ids           是             半角逗号分隔的所有代码           "ids":"EXAMPLE"
              options       否             key-value格式                  {"options":{}}
              示例
               {"sampleOnly": 33, "access_token": "SAMPLE_SECRET"}
              输出：
              字段          字段名称       字段描述
              data          记录列表       返回匹配结果
              err           错误信息       说明失败原因
        """)
        api = compile_catalog(pdf, "", "")["read_test"]
        self.assertEqual(api["description"], "演示接口")
        self.assertEqual(api["body"]["required"], ["ids"])
        self.assertEqual(api["body"]["properties"]["ids"]["type"], "string")
        self.assertNotIn("sampleOnly", api["body"]["properties"])
        self.assertNotIn("SAMPLE_SECRET", repr(api))
        self.assertEqual(set(api["response"]["properties"]), {"data", "err"})
        self.assertNotIn("type", api["response"]["properties"]["err"])
        self.assertTrue(api["provenance"])

    def test_html_http_example_locates_only_the_title_and_prose(self):
        html = """<h3 id="foo">官方函数名</h3><p>查询项目。</p>
        <pre>requestURL:https://quantapi.51ifind.com/api/v1/foo
        formData:{"example_only":12}</pre>"""
        api = compile_catalog("", html, "")["foo"]
        self.assertIn("官方函数名", api["description"])
        self.assertIn("查询项目", api["description"])
        self.assertEqual(api["body"]["properties"], {})
        self.assertEqual(api["response"]["properties"], {})


if __name__ == "__main__":
    unittest.main()
