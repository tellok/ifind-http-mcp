# ifind-http-mcp

同花顺 iFinD HTTP API 的非官方 stdio MCP 适配器。以 iFinD 官网「下载中心 → HTTP API 用户手册」、在线函数手册及应用示例合并核对端点。catalog.json 由 generate_catalog.py 从下载的材料生成，含 SHA-256 和来源；发现未识别接口会报差异，不会静默漏掉。参数结构保留官方字段、灵活的供应商嵌套参数及返回的原始 JSON 结构。

- 19 个不同的 HTTP 路径；交易日查询和日期偏移共用 get_trade_dates，PMS 的 11 个功能共用 portfolio_manage（含文件导入）。组合操作仅作用于 iFinD PMS 台账，不对接券商下单。
- 另有 1 个本地大结果分页工具和 1 个内置 Skill 读取工具。套餐权限、接口配额与服务端错误码由 iFinD 决定；不会替接口绕过。
- 普通鉴权用 refresh token 在内存换取并缓存 access token。强制换发及写组合须用户明确确认；不自动强制刷新。大响应不静默截断。

## 启动

在仓库根目录执行以下构建和启动命令。构建步骤需要 PyYAML。通过 MCP 客户端的凭证配置或父进程环境注入官方 Skill 使用的 `ifind_api_refresh_token`。大写形式 `IFIND_API_REFRESH_TOKEN` 也可用。现有部署可继续使用 `IFIND_REFRESH_TOKEN`。

```sh
python3 -m scripts.bundle_skill
python3 server.py
```

容器版从同一环境变量获取凭证。MCP 客户端通过标准输入和标准输出通信。

```sh
docker run --rm -i -e ifind_api_refresh_token ghcr.io/tellok/ifind-http-mcp:latest
```

凭证获取方式见 [iFinD 官方部署说明](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/deploy.html)。

## 官方 iFinD API Skill

支持 MCP Skills 扩展的客户端可通过 `skills/list`、`skills/get` 和 `resources/read` 加载 `skill://ifind-http-mcp/ifind-data-api/SKILL.md` 及其引用文件。其他客户端可调用 `ifind_get_skill_guide` 读取同一份内容，`file` 默认是 `SKILL.md`，再传相对路径读取相关参考文档。

CI 与发布流水线每次构建都从[同花顺官网下载官方 Skill ZIP](https://quantapi.51ifind.com/ds_service_basic/skills/download/ifind-supercommand/ifind-data-api)，校验包结构并记录 Skill 版本和 ZIP 的 SHA-256。发布流程把同一份包传给两个架构的构建任务。镜像在运行时通过 MCP 提供包内资源，读取说明文件无需 iFinD 凭证。

### 官方资料

- [iFinD 下载中心](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/download.html)
- [在线函数手册](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)
- [HTTP 示例](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/example.html)

运行 `python3 -m unittest -v` 执行测试。

## 镜像、版本和发布

GitHub Actions 构建 Linux AMD64 和 ARM64 镜像。可固定到对应 GitHub Release 的版本标签，Release 附带指向该版本镜像的 Docker MCP Gateway catalog。

发布版本以仓库的 `VERSION` 为准。更新版本和变更日志后，推送匹配的 `vX.Y.Z` 标签即可发布。

Actions 每日核对官方 HTTP 文档的接口清单；发现差异会让检查报错供维护者复核，不会用未经验证的接口自动发版。

## 工具描述和 Schema 的来源

CI、发布流水线和每日检查都运行 `generate_catalog.py`，从官方 PDF 的表格和在线函数文档提取元数据，记录 PDF 页码、章节或网页锚点。在线示例只用于查找端点，**不**用于推断类型、必填项或响应契约。生成结果与提交版本不符时阻断发布。完整官方资料与其中的示例凭据不打包。

`tools/list` 同时提供 `inputSchema`、`outputSchema` 和文档出处。仅声明有依据的上游字段及类型；不确定的字段保留说明，不把它们写成强制类型。组合操作共用同一个 HTTP 端点，只有各操作共同要求的入参才标为顶层必填；混排表未能确定层级的字段仅作为说明。动态指标返回的结构以 iFinD 运行时实际结果为准。MCP 自身的分页、错误和鉴权状态由适配层定义，不暴露 token。
