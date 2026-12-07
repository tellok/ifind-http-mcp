# ifind-http-mcp

本地 stdio MCP。以 iFinD 官网「下载中心 → HTTP API 用户手册」、在线函数手册及应用示例合并核对端点。catalog.json 由 generate_catalog.py 从下载的材料生成，含 SHA-256 和来源；发现未识别接口会报差异，不会静默漏掉。参数结构保留官方字段、灵活的供应商嵌套参数及返回的原始 JSON 结构。

- 19 个不同的 HTTP 路径；交易日查询和日期偏移共用 get_trade_dates，PMS 的 11 个功能共用 portfolio_manage（含文件导入）。组合操作仅作用于 iFinD PMS 台账，不对接券商下单。
- 另外有 1 个本地大结果分页工具。套餐权限、接口配额与服务端错误码由 iFinD 决定；不会替接口绕过。
- 仅使用 IFIND_REFRESH_TOKEN；普通鉴权在内存交换、缓存 access_token，不输出、不持久化。强制换发及写组合须用户明确确认；不自动强制刷新。大响应不静默截断。
- MacBook 默认由 launch.py 读取既有受保护的 eastmoney.env 中的单个 iFinD 变量；已有环境变量则优先使用。也可将 server.py 作为独立 stdio 入口，给它注入该变量。
- 本机通过 Codex MCP 配置按需启动，不监听网络端口。

资料：
- [iFinD 下载中心](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/download.html)
- [在线函数手册](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)
- [HTTP 示例](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/example.html)

测试：`python3 -m unittest -v test_server`。
