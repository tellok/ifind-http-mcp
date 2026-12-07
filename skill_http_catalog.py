"""HTTP contracts published in the official iFinD API Skill."""

SKILL_SOURCE = "https://quantapi.51ifind.com/ds_service_basic/skills/download/ifind-supercommand/ifind-data-api"
SKILL_API_BASE = "https://quantapi.51ifind.com/ds_service_basic/api/v1/"
BASE_MARKETS = ("A股", "债券", "基金", "港美股", "期货期权", "指数")
REALTIME_MARKETS = ("股票", "港股", "美股", "中国公募基金", "指数", "债券", "外汇", "期权", "期货")


def string(description, **constraints):
    return {"type": "string", "description": description, "minLength": 1, **constraints}


def market(values, default=None):
    schema = string("查询对象所属市场。", enum=list(values))
    if default is not None:
        schema["default"] = default
    return schema


def names(description, max_items=None):
    schema = {
        "type": "array", "description": description, "minItems": 1,
        "items": string("名称。", maxLength=30),
    }
    if max_items is not None:
        schema["maxItems"] = max_items
    return schema


def helper(description, script, ref_group, fields=None, required=(), *,
           endpoint=None, allow_text=False, mutates=False):
    fields = fields or {}
    return {
        "description": description,
        "endpoint": endpoint or script,
        "method": "GET",
        "body": {"type": "object", "properties": fields, "required": list(required),
                 "additionalProperties": False},
        "response": {"type": "object", "additionalProperties": True},
        "sources": ["official_skill"],
        "provenance": [{"source": "official_skill", "file": f"references/{ref_group}/{script}.md",
                        "script": f"scripts/{script}.py"}],
        "coverage": {"description": True, "request_fields": len(fields), "response_fields": 0},
        **({"allow_text": True} if allow_text else {}),
        **({"mutates": True} if mutates else {}),
    }


SKILL_ROUTES = {
    "get_announcement_class": helper(
        "查询指定市场的公告分类树，为公告查询提供 reportType 的末级分类编号。",
        "get_announcement_class", "help_tools",
        {"market": market(("A股", "基金", "债券", "港股"))}, ("market",),
    ),
    "get_blocks": helper(
        "按关键词搜索板块及其代码。",
        "get_blocks", "search_tools",
        {"query": string("板块查询词。", maxLength=200), "market": market(BASE_MARKETS, "A股")},
        ("query",),
    ),
    "get_entities": helper(
        "按名称检索主体，获取可用于数据查询的证券或标的代码。",
        "get_entities", "search_tools",
        {"entities": names("一个或多个主体名称。"), "market": market(BASE_MARKETS, "A股")},
        ("entities",),
    ),
    "get_financial_pit": helper(
        "查询普通财务指标与按历史可得时点取值的 PIT 指标之间的代码映射。",
        "get_financial_pit", "help_tools",
        {"indicator": string("已确认的普通或 PIT 英文指标代码。")}, ("indicator",),
    ),
    "get_highfreq_realtime_indicators": helper(
        "查询实时行情或高频序列支持的指标代码。",
        "get_highfreq_realtime_indicators", "search_tools",
        {"function": string("实时行情 THS_RQ 或高频序列 THS_HF。", enum=["THS_RQ", "THS_HF"]),
         "market": string("目标市场。美股和外汇仅用于 THS_RQ。", enum=list(REALTIME_MARKETS))},
        ("function", "market"),
    ),
    "get_history_quotes_indicators": helper(
        "查询历史行情接口的通用或品种专用指标代码。",
        "get_history_quotes_indicators", "search_tools",
        {"market": market(("通用指标", "债券专用指标", "基金专用指标", "期货专用指标"))}, ("market",),
    ),
    "get_indicator_params": helper(
        "查询已知指标在基础函数或日期序列中的参数模板、默认值和选项。",
        "get_indicator_params", "search_tools",
        {"indicator": string("英文指标代码。"),
         "func_name": string("数据函数。", enum=["基础函数", "日期序列"], default="基础函数")},
        ("indicator",),
    ),
    "get_indicators": helper(
        "按名称检索指标代码，用于基础数据和日期序列等取数接口。",
        "get_indicators", "search_tools",
        {"indicators": names("一至三个指标名称。", max_items=3),
         "market": market((*BASE_MARKETS, "板块"), "A股")},
        ("indicators",),
    ),
    "get_limit_policy": helper(
        "查询当前账号的接口限频、单次数据量、数据日期范围等限制。",
        "get_limit_policy", "help_tools",
    ),
    "get_remaining_quota": helper(
        "通过官方 Skill 的查询入口读取当前账号剩余数据额度。",
        "get_remaining_quota", "help_tools", endpoint="get_data_volume",
    ),
    "search_edb": helper(
        "按简洁的需求描述检索宏观、行业或经济指标，结果可能为 Markdown 文本。",
        "search_edb", "search_tools", {"query": string("EDB 指标查询词。", maxLength=200)},
        ("query",), allow_text=True,
    ),
    "search_error": helper(
        "通过官方 Skill 的查询入口检索 iFinD 错误码解释。",
        "search_error", "help_tools", {"errorcode": string("待查询的 iFinD 错误码。")},
        ("errorcode",), endpoint="get_error_message",
    ),
    "feedback_submit": helper(
        "向同花顺提交 iFinD 接口使用反馈。提交前需要用户确认反馈内容。",
        "feedback_submit", "help_tools",
        {"feedback_content": string("发送给同花顺的反馈正文。", maxLength=1000),
         "agent_name": string("使用的 Agent 名称。", minLength=0, maxLength=50),
         "coding_language": string("使用的编程语言。", minLength=0, maxLength=50),
         "feedback_type": string("反馈分类。", minLength=0, maxLength=100)},
        ("feedback_content",), allow_text=True, mutates=True,
    ),
}

# The separate HTTP manual calls its historical endpoint cmd_history_quotation.
# The official Skill publishes history_data with its own request example.
SKILL_DATA_ROUTES = {
    "history_data": {
        "description": "查询历史行情。此 HTTP 路径来自同花顺官方 API Skill。",
        "body": {
            "type": "object", "additionalProperties": True,
            "properties": {
                "codes": string("半角逗号分隔的证券代码。"),
                "indicators": string("半角逗号分隔的历史行情指标代码。"),
                "startdate": string("起始日期。"),
                "enddate": string("截止日期。"),
                "functionpara": {
                    "type": "object", "additionalProperties": True,
                    "description": "行情频率、复权方式、币种、空值处理等选项。",
                },
            },
            "required": ["codes", "indicators", "startdate", "enddate"],
        },
        "response": {"type": "object", "additionalProperties": True,
                     "properties": {"tables": {"description": "按标的分组的历史行情数据。"}}},
        "sources": ["official_skill"],
        "provenance": [{"source": "official_skill", "file": "references/data_functions/历史行情.md"}],
        "coverage": {"description": True, "request_fields": 5, "response_fields": 1},
    },
}
