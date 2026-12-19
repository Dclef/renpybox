# RenpyBox MCP Server

这是一个很薄的 stdio MCP Server：把**已经在跑**的本地 RenpyBox FastAPI（桌面 sidecar，默认 `http://127.0.0.1:9712`）暴露给外部 Harness。它只做 HTTP 转发，不重写抽取、词库、工作台或任务逻辑。

协议按 MCP stdio 传输手写：stdin/stdout 上每行一条 UTF-8 JSON-RPC 2.0 消息，日志只写 stderr。不引入官方 `mcp` SDK，避免给用户额外安装 `httpx2` / OpenTelemetry / `pywin32` 等依赖。HTTP 使用项目里已经安装的 `httpx`。

使用前请先启动 RenpyBox 桌面端，确认 sidecar 已监听。后端地址可用环境变量 `RENPYBOX_API_URL` 覆盖。

## 启动

在仓库根目录：

```powershell
.\.venv\Scripts\python.exe scripts\renpybox_mcp\server.py
```

等价写法：

```powershell
.\.venv\Scripts\python.exe -m scripts.renpybox_mcp.server
```

常用环境变量：

| 变量 | 默认值 | 作用 |
|---|---|---|
| `RENPYBOX_API_URL` | `http://127.0.0.1:9712` | FastAPI 根地址，对应 sidecar 的 `RENPYBOX_SIDECAR_PORT` |
| `RENPYBOX_PROJECT_KEY` | 空 | 词库 / 抽取类工具未传 `project_key` 时的默认值 |
| `RENPYBOX_OUTPUT_FOLDER` | 空 | 词库类工具未传 `output_folder` 时的默认值 |

工作台写入接口使用 `storage_key` / `revision`，请先调用 `renpybox_get_workbench` 或 `renpybox_get_glossary`。

长任务（抽取 TL、扫描禁翻、提取术语）返回的是 `{job: ...}` 任务句柄，需要再用 `renpybox_job_status` 轮询。其余工具返回最终结果。

破坏性或可能产生模型费用的工具不会替你填 `confirm=true`，参数按原样转发。

## 客户端配置

把下面路径换成你的仓库根目录。stdio 的 `command` 建议写虚拟环境解释器的绝对路径。

### DSH

已核实：DSH **不读** `mcp.json`。MCP 连接由内置插件 `@deepseek-ai/dsh-mcp-client` 提供，配置写在当前 profile 的 Cordis 补丁层。

查过的文件：

- `E:\deepseek-desktop\resources\app.asar` 内 `dsh/node_modules/@deepseek-ai/dsh-mcp-client/README.zh.md`
- 同包 `lib/types/config.js`（stdio schema）
- `dsh/node_modules/@deepseek-ai/dsh-agent-preset/skills/dsh-doc/references/mcp-bundle.md`
- 本机实际生效配置：`E:\DSH\profiles\desktop\cordis.patch.yml`（`$DSH_HOME/profiles/<profile>/cordis.patch.yml`）

stdio 条目字段：`name: '@deepseek-ai/dsh-mcp-client'`，`config.serverName`、`config.transport: stdio`、`config.command`、`config.args`、`config.env`、可选 `config.cwd`。默认 `toolCallTimeoutMs` 为 60000；若术语预估或回档较慢，可加大该值。DSH 会清洗继承环境里名称匹配 `/KEY|PASSWORD|SECRET|TOKEN/i` 以及 `DSH_*` 的变量，需要的 `RENPYBOX_*` 请写进 `env`。

把下面片段追加到 profile 的 `cordis.patch.yml`：

```yaml
- insert:
    - id: mcp-renpybox
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: renpybox
        transport: stdio
        command: 'E:\gametranslation\renpy\tool\newPorject\oldcatporject\.venv\Scripts\python.exe'
        args:
          - 'E:\gametranslation\renpy\tool\newPorject\oldcatporject\scripts\renpybox_mcp\server.py'
        cwd: 'E:\gametranslation\renpy\tool\newPorject\oldcatporject'
        env:
          RENPYBOX_API_URL: 'http://127.0.0.1:9712'
        toolCallTimeoutMs: 180000
        failOnStartupError: false
```

连接成功后，模型看到的工具名形如 `mcp__renpybox__renpybox_project_info`。

### Claude Code

项目根目录 `.mcp.json`（或用户级 `~/.claude.json` 的 `mcpServers`）：

```json
{
  "mcpServers": {
    "renpybox": {
      "command": "E:\\gametranslation\\renpy\\tool\\newPorject\\oldcatporject\\.venv\\Scripts\\python.exe",
      "args": [
        "E:\\gametranslation\\renpy\\tool\\newPorject\\oldcatporject\\scripts\\renpybox_mcp\\server.py"
      ],
      "env": {
        "RENPYBOX_API_URL": "http://127.0.0.1:9712"
      }
    }
  }
}
```

也可以：

```powershell
claude mcp add --transport stdio --env RENPYBOX_API_URL=http://127.0.0.1:9712 renpybox -- E:\gametranslation\renpy\tool\newPorject\oldcatporject\.venv\Scripts\python.exe E:\gametranslation\renpy\tool\newPorject\oldcatporject\scripts\renpybox_mcp\server.py
```

### Cursor

项目级 `.cursor/mcp.json`，或全局 `~/.cursor/mcp.json`：

```json
{
  "mcpServers": {
    "renpybox": {
      "command": "E:\\gametranslation\\renpy\\tool\\newPorject\\oldcatporject\\.venv\\Scripts\\python.exe",
      "args": [
        "E:\\gametranslation\\renpy\\tool\\newPorject\\oldcatporject\\scripts\\renpybox_mcp\\server.py"
      ],
      "env": {
        "RENPYBOX_API_URL": "http://127.0.0.1:9712"
      }
    }
  }
}
```

## 典型工作流

外部 Agent 排查漏提并补角色卡：

1. 自己读游戏脚本，记下疑似漏提的角色名或对白。
2. 调用 `renpybox_list_llm_traces`，必要时用 `renpybox_get_llm_trace` 查看对应抽取 / 分析请求的输入预览、思考和返回正文，确认是漏提还是解析失败。
3. 调用 `renpybox_get_workbench` 拿到当前 `storage_key`、`revision` 和已有角色卡。
4. 批量调用 `renpybox_upsert_characters`，把缺的角色卡补进正式资料（`strategy` 建议 `merge`）。
5. 如需改世界观字段，再调用 `renpybox_update_worldbook`。

## 工具清单

| 工具名 | 对应路由 | 作用 |
|---|---|---|
| `renpybox_project_info` | `GET /api/project` | 读取当前项目路径信息 |
| `renpybox_list_snapshots` | `GET /api/extract/snapshots` | 列出 tl 快照 |
| `renpybox_restore_snapshot` | `POST /api/extract/snapshots/restore` | 回档 tl 快照（会改写译文目录） |
| `renpybox_extract_tl` | `POST /api/extract-to-tl/extract` | 启动抽取到 TL；支持已有译文时的增量 / 原地增量。返回任务句柄 |
| `renpybox_scan_preserve` | `POST /api/lexicon/preserve/rescan-variables` | 扫描禁翻变量并保存。需 `confirm=true`。返回任务句柄 |
| `renpybox_estimate_glossary` | `POST /api/lexicon/glossary/estimate-candidates` | 术语提取 dry-run 预估，不调用模型 |
| `renpybox_extract_glossary` | `POST /api/lexicon/glossary/scan-candidates` | Agent 提取术语候选。需 `confirm=true`，可能产生模型费用。返回任务句柄 |
| `renpybox_get_glossary` | `GET /api/workbench/glossary` | 读取正式术语与候选 |
| `renpybox_upsert_glossary` | `PATCH /api/workbench/glossary` | 按 rows 写回术语表 |
| `renpybox_get_workbench` | `GET /api/workbench` | 读取世界观、角色卡与草稿 |
| `renpybox_upsert_characters` | `POST /api/workbench/characters/upsert` | 新增或更新角色卡 |
| `renpybox_characters_from_worldbook` | `POST /api/workbench/characters/from-worldbook` | 从世界观补建角色卡；可能调用模型 |
| `renpybox_update_worldbook` | `PATCH /api/workbench/worldbook` | 局部更新世界观 |
| `renpybox_job_status` | `GET /api/jobs/{job_id}` | 查询后台任务 |
| `renpybox_list_llm_traces` | `GET /api/system/llm-traces` | 列出 LLM 调用摘要 |
| `renpybox_get_llm_trace` | `GET /api/system/llm-traces/{trace_id}` | 读取单条 LLM 调用详情 |
