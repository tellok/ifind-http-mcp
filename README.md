# ifind-http-mcp

本地 stdio MCP。以 iFinD 官网「下载中心 → HTTP API 用户手册」、在线函数手册及应用示例合并核对端点。catalog.json 由 generate_catalog.py 从下载的材料生成，含 SHA-256 和来源；发现未识别接口会报差异，不会静默漏掉。参数结构保留官方字段、灵活的供应商嵌套参数及返回的原始 JSON 结构。

- 19 个不同的 HTTP 路径；交易日查询和日期偏移共用 get_trade_dates，PMS 的 11 个功能共用 portfolio_manage（含文件导入）。组合操作仅作用于 iFinD PMS 台账，不对接券商下单。
- 另外有 1 个本地大结果分页工具和 1 个官方文档导航工具。套餐权限、接口配额与服务端错误码由 iFinD 决定；不会替接口绕过。
- 仅使用 IFIND_REFRESH_TOKEN；普通鉴权在内存交换、缓存 access_token，不输出、不持久化。强制换发及写组合须用户明确确认；不自动强制刷新。大响应不静默截断。
- MacBook 默认由 launch.py 读取既有受保护的 eastmoney.env 中的单个 iFinD 变量；已有环境变量则优先使用。也可将 server.py 作为独立 stdio 入口，给它注入该变量。
- 本机通过 Codex MCP 配置按需启动，不监听网络端口。

## Agent 先读官方文档

MCP 握手的 `instructions` 和每个业务工具的描述开头都带 `MUST` 提示。先调用只读的 `ifind_read_official_docs`，可传工具名（例如 `ifind_real_time_quotation`），然后打开并阅读返回的官方在线手册章节、HTTP API 手册对应页或示例。这个工具无需 token，只返回文档链接及从流水线生成的定位信息，不下载或执行网页内容。它是给 Agent 的操作指引，不会在服务器端拦截未先读文档的工具调用。

资料：
- [iFinD 下载中心](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/download.html)
- [在线函数手册](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)
- [HTTP 示例](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/example.html)

测试：`python3 -m unittest -v test_server`。

## 镜像、版本和发布

`ghcr.io/tellok/ifind-http-mcp:latest` 是 GitHub Actions 构建的 Linux AMD64 / ARM64 镜像。可固定到对应 GitHub Release 的版本标签；Release 附带指向该版本的 Docker MCP Gateway catalog。容器只需要运行时注入 `IFIND_REFRESH_TOKEN`，不需要有 MacBook 的凭证文件。

```sh
docker run --rm -i -e IFIND_REFRESH_TOKEN ghcr.io/tellok/ifind-http-mcp:latest
```

iFinD 是托管 HTTP API，不是有可打包上游版本的 CLI。版本以仓库的 `VERSION` 为准；更新版本和变更日志后推送匹配的 `vX.Y.Z` 标签即可发布。不编造 iFinD 版本。已发布的版本可以从同一标签重新运行，同名 Release 附件覆盖，不生成额外后缀。

Actions 每日核对官方 HTTP 文档的接口清单；发现差异会让检查报错供维护者复核，不会用未经验证的接口自动发版。

## 工具描述和 Schema 的来源

CI、发布流水线和每日检查都运行 `generate_catalog.py`，从官方 PDF 的表格和在线函数文档提取元数据，记录 PDF 页码、章节或网页锚点。在线示例只用于查找端点，**不**用于推断类型、必填项或响应契约。生成结果与提交版本不符时阻断发布。完整官方资料与其中的示例凭据不打包。

`tools/list` 同时提供 `inputSchema`、`outputSchema` 和文档出处。仅声明有依据的上游字段及类型；不确定的字段保留说明，不把它们写成强制类型。组合操作共用同一个 HTTP 端点，只有各操作共同要求的入参才标为顶层必填；混排表未能确定层级的字段仅作为说明。动态指标返回的结构以 iFinD 运行时实际结果为准。MCP 自身的分页、错误和鉴权状态由适配层定义，不暴露 token。
