# ifind-http-mcp

同花顺 iFinD HTTP API 的非官方 stdio MCP 适配器。以 iFinD 官网「下载中心 → HTTP API 用户手册」、在线函数手册、应用示例及官方 iFinD API Skill 合并核对 HTTP 端点。主手册目录由 generate_catalog.py 生成，Skill 目录依据包内文档和脚本核对。流水线为每次构建重新生成最终的工具清单。参数结构保留官方字段和返回数据。

- 主 HTTP 接口位于 `/api/v1/`，同时收录官方 Skill 中列出的数据路径。交易日查询和日期偏移共用 `get_trade_dates`，PMS 的 11 个操作共用 `portfolio_manage`。
- 官方 Skill 的 `/ds_service_basic/api/v1/` 下的 GET 接口覆盖标的、板块与指标检索、公告分类、财务 PIT 映射、配额、错误码和反馈。GET 参数使用 MCP 的 `query`，主接口仍使用 `body`。
- 另有 1 个本地大结果分页工具和 1 个内置 Skill 读取工具。套餐权限、接口配额与服务端错误码由 iFinD 决定；不会替接口绕过。
- 普通鉴权用 refresh token 在内存换取并缓存 access token。强制换发、写组合及提交反馈须用户明确确认；不自动强制刷新。大响应不静默截断。

## 启动

在仓库根目录执行以下构建和启动命令。构建步骤需要 PyYAML 与 Poppler 的 `pdftotext`。通过 MCP 客户端的凭证配置或父进程环境注入官方 Skill 使用的 `ifind_api_refresh_token`。大写形式 `IFIND_API_REFRESH_TOKEN` 也可用。现有部署可继续使用 `IFIND_REFRESH_TOKEN`。

```sh
bash scripts/check_upstream.sh --write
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

发布核验时，官方 Skill 的历史行情示例调用 `history_data` 返回 `-4210`（输入参数错误）。同一请求调用 HTTP 手册的 `cmd_history_quotation` 返回了行情数据。两个路径分别由 `ifind_history_data` 和 `ifind_cmd_history_quotation` 暴露。

### 公告及资讯范围

`report_query` 提供公告列表及附件链接。对照的 HTTP 手册及官方 Skill 中没有单独的个股新闻列表或正文端点。同花顺托管的 iFinD MCP 另有财经资讯能力。 [公告 HTTP 文档](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html#公告查询-ths-reportquery) · [iFinD 官方 MCP 说明](https://stock.10jqka.com.cn/20260312/c675239015.shtml)

### 官方资料

- [iFinD 下载中心](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/download.html)
- [在线函数手册](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)
- [HTTP 示例](https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/example.html)

运行 `python3 -m unittest -v` 执行测试。

## 镜像、版本和发布

GitHub Actions 构建 Linux AMD64 和 ARM64 镜像。可固定到对应 GitHub Release 的版本标签，Release 附带指向该版本镜像的 Docker MCP Gateway catalog。

每日流水线从 iFinD HTTP 手册、网页示例和官方 Skill 生成同一份接口快照。新路径自动生成工具，所有扫描来源都已移除的路径会从工具列表消失。已知工具沿用其约定的参数与行为。新接口按公开资料生成参数约束，资料缺少的字段由上游验证。尚未分类的新工具调用需要显式确认，且失败后不会自动重放。

生成的工具清单、Skill 内容和代码提交共同决定制品指纹。内容变化后，流水线自动构建并验证两个架构，再发布 `upstream-<指纹>` 并更新 GHCR 的 `latest`。相同指纹跳过发布。下载或验收失败时，客户端继续使用上一份已通过检查的镜像。快照更新直接发布制品，仓库中保留的 `catalog.json` 用作本地基准。

代码版本以仓库的 `VERSION` 为准。推送匹配的 `vX.Y.Z` 标签会发布固定版本及 GitHub Release。固定标签和定时更新的 `latest` 可按需要选择。

## 工具描述和 Schema 的来源

CI、发布流水线和每日检查都运行 `generate_catalog.py`，从官方 PDF 的表格和在线函数文档提取元数据，记录 PDF 页码、章节或网页锚点。在线示例只用于查找端点，**不**用于推断类型、必填项或响应契约。容器冒烟测试将官方 Skill 声明的 HTTP 方法和路径直接与镜像的 `tools/list` 比对，核验辅助接口的覆盖和工具名称。缺项、路径错误或下架残留会阻断发布。镜像包含生成的元数据和经校验的官方 Skill，iFinD 凭证由运行环境提供。

`tools/list` 同时提供 `inputSchema`、`outputSchema`、上游 HTTP 方法及 URL、文档出处。仅声明有依据的上游字段及类型；不确定的字段保留说明，不把它们写成强制类型。组合操作共用同一个 HTTP 端点，只有各操作共同要求的入参才标为顶层必填；混排表未能确定层级的字段仅作为说明。动态指标返回的结构以 iFinD 运行时实际结果为准。MCP 自身的分页、错误和鉴权状态由适配层定义，不暴露 token。
