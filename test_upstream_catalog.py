import base64
import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from generate_catalog import SOURCES, compile_catalog
from scripts.bundle_skill import build_catalog, verify_skill_http_tools
import server


def catalog(names):
    links = "\n".join(f"https://quantapi.51ifind.com/api/v1/{name}" for name in names)
    return {"sources": SOURCES, "sha256": {}, "routes": compile_catalog("", "", links)}


def skill(data=None, helpers=None):
    scripts = [f"data_api_url({name!r})" for name in data or ()]
    scripts += [f"request_skill_api({name!r})" for name in helpers or ()]
    content = base64.b64encode("\n".join(scripts).encode()).decode()
    return {"sha256": "synthetic", "files": {"scripts/routes.py": content}}


class Reply:
    def __init__(self):
        self.calls = []

    def open(self, request, timeout):
        self.calls.append(request)
        result = ({"data": {"access_token": "synthetic-access"}}
                  if len(self.calls) == 1 else {"errorcode": 0, "data": []})
        return io.BytesIO(json.dumps(result).encode())


class UpstreamCatalog(unittest.TestCase):
    def test_image_audit_detects_an_omission_shared_by_catalog_and_tool_list(self):
        upstream = skill(
            ("history_data",),
            ("get_limit_policy", "get_entities", "get_blocks", "search_edb", "get_indicators",
             "get_indicator_params", "get_financial_pit", "get_history_quotes_indicators",
             "get_highfreq_realtime_indicators", "get_announcement_class", "feedback_submit",
             "get_data_volume", "get_error_message"),
        )
        generated = build_catalog(catalog(("get_access_token",)), upstream)
        with patch.object(server, "ROUTES", generated["routes"]), patch.object(server, "SOURCES", generated["sources"]):
            complete = {tool["name"]: tool for tool in server.make_tools()}
            self.assertEqual(len(verify_skill_http_tools(upstream, complete)), 13)

            # Both the generated inventory and the served list omit the route.
            del generated["routes"]["get_limit_policy"]
            incomplete = {tool["name"]: tool for tool in server.make_tools()}
            with self.assertRaisesRegex(ValueError, "api/v1/get_limit_policy"):
                verify_skill_http_tools(upstream, incomplete)

    def test_image_audit_follows_upstream_removal_and_preserves_current_aliases(self):
        upstream = skill(helpers=("get_data_volume", "new_helper"))
        generated = build_catalog(catalog(("get_access_token",)), upstream)
        with patch.object(server, "ROUTES", generated["routes"]), patch.object(server, "SOURCES", generated["sources"]):
            served = {tool["name"]: tool for tool in server.make_tools()}
        self.assertEqual(verify_skill_http_tools(upstream, served), ["get_data_volume", "new_helper"])
        renamed = {**served}
        renamed["ifind_skill_get_data_volume"] = renamed.pop("ifind_get_remaining_quota")
        with self.assertRaisesRegex(ValueError, "missing tool names.*ifind_get_remaining_quota"):
            verify_skill_http_tools(upstream, renamed)
        with self.assertRaisesRegex(ValueError, "stale helpers.*new_helper"):
            verify_skill_http_tools(skill(helpers=("get_data_volume",)), served)

    def test_documented_additions_and_removals_change_tools(self):
        before = build_catalog(catalog(("get_access_token", "report_query")),
                               skill(("history_data",), ("get_data_volume", "get_blocks")))
        after = build_catalog(catalog(("get_access_token", "new_data", "read_result_page")),
                              skill(("new_skill_data",), ("get_data_volume", "new_helper")))
        self.assertEqual(set(before["routes"]) - set(after["routes"]),
                         {"report_query", "history_data", "get_blocks"})
        self.assertEqual(set(after["routes"]) - set(before["routes"]),
                         {"new_data", "data_read_result_page", "new_skill_data", "skill_new_helper"})
        with patch.object(server, "ROUTES", after["routes"]), patch.object(server, "SOURCES", after["sources"]):
            names = {tool["name"] for tool in server.make_tools()}
        self.assertIn("ifind_skill_new_helper", names)
        self.assertNotIn("ifind_get_blocks", names)
        self.assertNotIn("ifind_report_query", names)
        self.assertEqual(after["routes"]["get_remaining_quota"]["endpoint"], "get_data_volume")

    def test_new_endpoints_route_with_the_existing_confirmation_policy(self):
        after = build_catalog(catalog(("get_access_token", "new_data")), skill(helpers=("new_helper",)))
        with patch.object(server, "ROUTES", after["routes"]), patch.object(server, "SOURCES", after["sources"]):
            index = {tool["name"]: tool for tool in server.make_tools()}
            with patch.object(server, "INDEX", index), patch.dict(os.environ, {server.REFRESH_TOKEN_ENV: "synthetic-refresh"}):
                for name, arguments, method, path in (
                    ("ifind_new_data", {"body":{"codes":"600519.SH"}}, "POST", "/api/v1/new_data"),
                    ("ifind_skill_new_helper", {"query":{"codes":["600519.SH"]}},
                     "GET", "/ds_service_basic/api/v1/new_helper"),
                ):
                    with self.subTest(tool=name):
                        fake = Reply()
                        client = server.Client(fake)
                        with self.assertRaises(server.Fail):
                            client.invoke(name, arguments)
                        self.assertEqual(fake.calls, [])
                        self.assertFalse(client.invoke(name, {**arguments, "confirm": True})["isError"])
                        self.assertEqual(len(fake.calls), 2)
                        sent = fake.calls[-1]
                        self.assertEqual(sent.get_method(), method)
                        parsed = urlsplit(sent.full_url)
                        self.assertEqual(parsed.hostname, "quantapi.51ifind.com")
                        self.assertEqual(parsed.path, path)
                        if method == "GET":
                            self.assertEqual(json.loads(parse_qs(parsed.query)["codes"][0]), ["600519.SH"])
                        else:
                            self.assertEqual(json.loads(sent.data), arguments["body"])


if __name__ == "__main__":
    unittest.main()
