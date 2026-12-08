# DataPilot 项目结构与文件说明

> 版本：v3（2026-12-07）
> 范围：登录 + RBAC、意图路由、问数主链路、三个难点（危险语句 / 报错自愈 / 空结果归因）、三栏前端与过程回放、路由评测。
> 本文档定义「有哪些文件、每个文件干什么、暴露哪些函数」，并用状态标记当前完成度。

---

## 0. 当前进度

### 已完成（可运行、已验证）

| 模块 | 内容 | 验证方式 |
|---|---|---|
| 配置 | `.env` + `Settings`，密钥不入代码 | 读取值正确 |
| 数据库 | MySQL 两库、10 张表、演示数据、只读/读写账号 | `seed.py` 跑通，行数核对 |
| 连接层 | 双引擎 + `get_db` + 连接保活 | 真实查询返回 200 / 3 |
| ORM | `User` / `ChatSession` / `Turn` / `Execution` / `SchemaDoc` | ORM 查询真实表通过 |
| 鉴权 | bcrypt 哈希 + JWT 签发校验 + `current_user` | 正确密码 True、篡改被拒、401 |
| 登录接口 | register / login / me / logout | TestClient + 浏览器手动验证通过（无独立 pytest） |
| 前端 | 三栏工作台、登录页、登录态恢复、历史回放与继续会话 | 构建通过，浏览器验证 |
| SQL 安全校验 | `guard.py`：AST 白名单、单条只读、系统库 / 危险函数拦截、自动补 LIMIT | 57 条 pytest 全绿 |
| 只读执行 | `executor.py`：只读执行、语句超时（3024）、行数截断、原始错误带回、类型 JSON 化 | 16 条 pytest 全绿（含真实库） |
| 模型客户端 | `core/llm.py`：`chat` / `json` / `_strip_fence`，失败统一 `LLMError` | 14 条 pytest 全绿（含真实调用） |
| SQL 生成 | `services/generator.py`：调模型 + 去围栏 + 找 SELECT 起点，非 SQL 抛 `GeneratorError` | 15 条 pytest 全绿 |
| 错误修复 | `services/repair.py`：错误码/关键字分类 + 回喂文案，纯函数 | 23 条 pytest 全绿 |
| 空结果归因 | `services/attribution.py`：COUNT 判空表、去 WHERE 重查判"条件过严" | 13 条 pytest 全绿 |
| Schema 召回 | `services/retriever.py`：读 `schema_docs`、LLM 选表并判断 `relevant`、拼 schema 文本；明确无关返回空表，失败才退化为全表 | 11 条 pytest + 真库验证 |
| 结果解释 | `services/explainer.py`：把执行结果压成事实清单，调模型写中文回答，截断 / 空结果归因说清 | 21 条 pytest 全绿 |
| 权限过滤 | `services/permission.py`：角色可见表、敏感列、召回前过滤 + 生成后 AST 校验（排除 CTE 名） | 36 条 pytest 全绿 |
| Schema 查看 | `api/v1/schema.py`：`load_docs → filter_schema → 按表分组`，返回当前角色可见表结构 | 假数据实测分组与空列表 |
| 历史回放 | 三栏组件 `HistoryPanel / TurnReplay / SchemaPanel` + `api.js` 的会话与 schema 接口 | 构建通过，浏览器验证 |
| 意图路由 | `services/intent.py`：规则快速通道 + LLM few-shot 五分类（data/meta/identity/chitchat/unclear），失败按 data 放行 | 15 条 pytest 全绿 |
| 意图评测 | `eval/questions.json` + `run_eval.py`：五类 64 条样本，输出准确率、误拦率、漏拦率、混淆矩阵 | 64/64，准确率 100% |

### 待实现

核心功能已闭环。后续可选：语义层（业务术语 → 字段口径）、多轮上下文路由、评测集扩充真实 badcase。

### 明确不做

自然语言建模、图表生成、数据写入 / ETL、模型微调、Schema 向量召回。RAG 与 MCP 暂缓，理由见 `docs/decisions.md`。

---

## 0.5 整体架构图

> 六层，只能向下依赖；能力层内部互不调用，谁先谁后由 `orchestrator` 决定。

```mermaid
flowchart TB
    subgraph FE["前端 · Vue3（三栏工作台）"]
        L1["登录页 LoginPanel"]
        L2["问数页 App.vue"]
        L3["左栏 HistoryPanel"]
        L4["中栏 TurnReplay"]
        L5["右栏 SchemaPanel"]
    end

    subgraph APIL["接入层 · FastAPI / SSE"]
        A1["auth 注册登录"]
        A2["chat SSE 流"]
        A3["sessions 历史"]
        A4["schema 查看"]
    end

    subgraph AG["编排层 · agent（唯一有状态）"]
        O1["orchestrator 状态机"]
        O2["state 单轮上下文"]
        O3["events 事件构造"]
        O4["prompts 提示词"]
    end

    subgraph SV["能力层 · services（无状态，可单测）"]
        S1["retriever 召回"]
        S2["generator 生成"]
        S3["guard 校验"]
        S4["executor 执行"]
        S5["repair 错误分类"]
        S6["attribution 空结果归因"]
        S7["explainer 解释"]
        S8["intent 意图路由"]
    end

    subgraph CORE["基础层 · core / models"]
        C1["config 配置"]
        C2["db 双引擎"]
        C3["security JWT"]
        C4["llm 客户端"]
        C5["models ORM"]
    end

    subgraph EXT["外部依赖"]
        E1["业务库（只读）"]
        E2["元数据库（读写）"]
        E3["LLM API"]
    end

    FE --> APIL
    APIL --> AG
    AG --> SV
    SV --> CORE
    CORE --> EXT
```

### 每个矩形的作用

| 层 | 矩形 | 作用 | 对应文件 | 状态 |
|---|---|---|---|---|
| 前端 | 登录页 | 用户名密码登录 / 注册切换，token 存入 localStorage | `frontend/src/components/LoginPanel.vue` | 已完成 |
| 前端 | 问数页 | 三栏工作台、提问、SSE 渲染、结果表格、登录态恢复、继续会话 | `frontend/src/App.vue` | 已完成 |
| 前端 | 左栏历史 | 会话列表、新对话、切换回放、删除 | `frontend/src/components/HistoryPanel.vue` | 已完成 |
| 前端 | 中栏回放 | 按轮展示 execution / SQL / 错误 / 归因 / 回答 | `frontend/src/components/TurnReplay.vue` | 已完成 |
| 前端 | 右栏数据源 | `/schema` 表字段（可展开）+ 分组示例问题 | `frontend/src/components/SchemaPanel.vue` | 已完成 |
| 前端 | 窄屏抽屉 | 宽度 ≤820px 时替代左栏 | `frontend/src/components/SessionList.vue` | 已完成 |
| 接入层 | auth | 注册 / 登录 / me / logout，校验密码并签发 JWT | `src/app/api/v1/auth.py` | 已完成 |
| 接入层 | chat | `POST /chat/stream`，把 orchestrator 的事件流转成 SSE | `src/app/api/v1/chat.py` | 已完成（6 条测试） |
| 接入层 | sessions | 当前用户的会话列表、轮次与执行记录、删除会话 | `src/app/api/v1/sessions.py` | 已完成 |
| 接入层 | schema | 按当前角色过滤后返回表结构 | `src/app/api/v1/schema.py` | 已完成 |
| 编排层 | orchestrator | 唯一有状态的模块：按"路由→召回→生成→校验→执行→修复/归因→解释"推进，并决定重试与落库时机 | `src/app/agent/orchestrator.py` | 已完成（19 条测试） |
| 编排层 | state | 单轮问答的上下文：问题、候选表、SQL、每次错误、结果 | `src/app/agent/state.py` | 已完成（7 条测试） |
| 编排层 | events | 把每一步包装成前端认识的事件（`sql_generated` 等） | `src/app/agent/events.py` | 已完成（11 条测试） |
| 编排层 | prompts | SQL 生成的 system / user 消息拼装；系统模板由能力层提供 | `src/app/agent/prompts.py` | 已完成 |
| 能力层 | retriever | 读 `schema_docs`，用表摘要 + LLM 选出相关表；明确无关时返回空表供澄清 | `src/app/services/retriever.py` | 已完成（11 条测试） |
| 能力层 | generator | 拼接 schema 与错误反馈，调用模型生成 SQL | `src/app/services/generator.py` | 已完成（15 条测试） |
| 能力层 | guard | AST 白名单、单条只读、系统库 / 危险函数拦截、自动补 LIMIT | `src/app/services/guard.py` | 已完成（57 条测试） |
| 能力层 | executor | 只读执行、语句超时、行数上限、原样带回数据库错误 | `src/app/services/executor.py` | 已完成（16 条测试） |
| 能力层 | repair | 把数据库原始错误分类（表不存在 / 字段不存在 / 语法 / 超时），生成回喂文案 | `src/app/services/repair.py` | 已完成（23 条测试） |
| 能力层 | attribution | 结果为空时做诊断查询，区分"确实没数据"与"条件写错"，必要时放宽重查 | `src/app/services/attribution.py` | 已完成（13 条测试） |
| 能力层 | explainer | 只依据 SQL、结果和归因写中文回答，不编造数据 | `src/app/services/explainer.py` | 已完成（21 条测试） |
| 能力层 | permission | 角色可见表 + 敏感列；召回前过滤 schema，生成后用 AST 二次校验 | `src/app/services/permission.py` | 已完成（36 条测试） |
| 能力层 | intent | 路由五类：data / meta / identity / chitchat / unclear；规则快速通道 + LLM few-shot，失败按 data 放行 | `src/app/services/intent.py` | 已完成（15 条测试） |
| 基础层 | config | 从 `.env` 读取配置，进程内单例 | `src/app/config.py` | 已完成 |
| 基础层 | db | 元数据库（读写）与业务库（只读）两个引擎 + `get_db` | `src/app/core/db.py` | 已完成 |
| 基础层 | security | bcrypt 密码哈希、JWT 签发与校验 | `src/app/core/security.py` | 已完成 |
| 基础层 | llm | OpenAI 兼容接口客户端，提供 `chat` 与 `json` 两种调用 | `src/app/core/llm.py` | 已完成（14 条测试） |
| 基础层 | models | `User` / `ChatSession` / `Turn` / `Execution` / `SchemaDoc` | `src/app/models/` | 已完成 |
| 外部 | 业务库（只读） | 被查询的演示数据，账号 `sqlpilot_ro` 仅 SELECT | MySQL `sqlpilot_business` | 已完成 |
| 外部 | 元数据库（读写） | 账号、会话、执行历史、schema 元数据 | MySQL `sqlpilot_meta` | 已完成 |
| 外部 | LLM API | OpenAI 兼容的模型服务（DeepSeek） | `.env` 中 `LLM_BASE_URL` | 已完成（真实调用） |

### 三条依赖规则

1. **只能向下依赖**：前端 → 接入层 → 编排层 → 能力层 → 基础层 → 外部。出现反向 `import` 就是分层破了。
2. **能力层内部互不调用**：`executor` 不认识 `repair`，`repair` 不认识 `generator`，全部由 `orchestrator` 串起来。
3. **只有编排层有状态**：其余模块都是"输入 X → 输出 Y"，可以脱离 FastAPI 单独测试（`guard` 的 57 条测试就是例子）。

---

## 1. 目录总览

```
sqlpilot/
├── README.md
├── requirements.txt
├── .env.example
├── docs/
│   ├── project-structure.md          # 本文档（结构与进度）
│   └── decisions.md                  # 设计决策与问答记录
│
├── data/
│   ├── init/
│   │   ├── 00_databases.sql          # 建库 + 只读账号 / 应用账号授权
│   │   ├── 01_business_schema.sql    # 业务库建表
│   │   └── 02_meta_schema.sql        # 元数据库建表
│   └── seed.py                       # 造数脚本（连本机 MySQL）
│
├── eval/
│   ├── questions.json                # 评测问题 + 期望 route
│   ├── run_eval.py                   # 路由评测脚本（混淆矩阵 / 误拦 / 漏拦）
│   └── result.json                   # 最近一次评测结果（自动生成）
│
├── tests/
│   ├── fixtures/
│   │   ├── dangerous_sql.json        # 危险语句用例
│   │   └── db_errors.json            # 数据库报错样本
│   ├── test_guard.py                 # 57
│   ├── test_permission.py            # 36
│   ├── test_repair.py                # 23
│   ├── test_explainer.py             # 21
│   ├── test_orchestrator.py          # 19
│   ├── test_executor.py              # 16
│   ├── test_intent.py                # 15
│   ├── test_generator.py             # 15
│   ├── test_llm.py                   # 14
│   ├── test_attribution.py           # 13
│   ├── test_retriever.py             # 11
│   ├── test_events.py                # 11
│   ├── test_state.py                 # 7
│   └── test_chat.py                  # 6
│
├── src/
│   └── app/
│       ├── __init__.py
│       ├── main.py                   # FastAPI 入口
│       ├── config.py                 # 配置
│       ├── deps.py                   # 依赖注入
│       ├── schemas.py                # Pydantic 出入参
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   ├── db.py                 # 数据库引擎与连接
│       │   ├── security.py           # 密码哈希 + JWT
│       │   └── llm.py                # LLM 客户端
│       │
│       ├── models/
│       │   ├── __init__.py
│       │   ├── base.py               # ORM 基类
│       │   ├── user.py               # 用户与角色
│       │   ├── session.py            # 会话 / 轮次 / 执行记录
│       │   └── schema_doc.py         # 表结构元数据
│       │
│       ├── api/
│       │   └── v1/
│       │       ├── router.py         # 路由汇总
│       │       ├── auth.py           # 注册 / 登录 / 登出
│       │       ├── chat.py           # SSE 问数接口
│       │       ├── sessions.py       # 会话列表与回放
│       │       └── schema.py         # 数据源 schema 查看
│       │
│       ├── agent/
│       │   ├── __init__.py
│       │   ├── state.py              # 单轮问答状态
│       │   ├── events.py             # SSE 事件构造
│       │   ├── prompts.py            # Prompt 模板
│       │   └── orchestrator.py       # 状态机（核心）
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── permission.py         # 表级 / 字段级权限
│       │   ├── intent.py             # 意图路由（五分类）
│       │   ├── retriever.py          # Schema 召回
│       │   ├── generator.py          # SQL 生成
│       │   ├── guard.py              # SQL 安全校验
│       │   ├── executor.py           # 只读执行
│       │   ├── repair.py             # 错误分类与回喂
│       │   ├── attribution.py        # 空结果归因
│       │   └── explainer.py          # 结果解释
│       │
│       └── static/                   # 前端构建产物，不手改
│
└── frontend/
    ├── package.json
    ├── vite.config.js
    ├── index.html
    └── src/
        ├── main.js
        ├── api.js
        ├── auth.js
        ├── mock.js
        ├── App.vue
        ├── style.css
        └── components/
            ├── LoginPanel.vue            # 登录 / 注册
            ├── HistoryPanel.vue          # 左栏历史
            ├── TurnReplay.vue            # 中栏回放
            ├── SchemaPanel.vue           # 右栏数据源 + 示例
            ├── SessionList.vue           # 窄屏历史抽屉
            ├── ProcessTimeline.vue       # 对话过程时间线
            └── ResultTable.vue           # 对话结果表格
```

---

## 2. 分层职责

| 层 | 目录 | 职责 | 状态 |
|---|---|---|---|
| 接入层 | `api/v1/` | 鉴权、参数校验、SSE 输出 | 无状态 |
| 编排层 | `agent/` | 决定「下一步做什么」，持有单轮状态 | **唯一有状态** |
| 能力层 | `services/` | 意图路由、权限、召回、生成、校验、执行、修复、归因、解释 | 无状态，可单测 |
| 基础层 | `core/` `models/` | 数据库、鉴权、LLM、ORM | 无状态 |
| 前端 | `frontend/` | 展示与交互 | 只依赖接口 |

原则：**能力层不互相调用**（`repair` 不调 `generator`），由 `orchestrator` 串起来。

---

## 3. 后端文件清单

### 3.1 入口与配置

#### `src/app/main.py`
| 函数 / 对象 | 作用 |
|---|---|
| `create_app() -> FastAPI` | 注册 `/api/v1` 路由；`src/app/static` 存在时挂到根路径 |
| `app: FastAPI` | 模块级实例，`uvicorn app.main:app` 的入口 |
| `lifespan(app)` | 启动 / 关闭钩子，当前留空；建表与造数由 `data/init` + `seed.py` 负责 |

#### `src/app/config.py`
| 函数 / 对象 | 作用 |
|---|---|
| `Settings(BaseSettings)` | 从 `.env` 读配置：模型密钥、库地址、JWT 密钥、`max_attempts`、`max_rows`、`statement_timeout_ms` |
| `get_settings() -> Settings` | 带缓存的单例 |

#### `src/app/deps.py`
| 函数 | 作用 |
|---|---|
| `get_db()` | 从 `core.db` 再导出，供路由统一 import |
| `current_user(credentials, db) -> User` | Bearer 解析 → 验签 → 查用户；无 token / 失效 / 停用均 401 |

没有 `require_role`：角色只在能力层 `permission` 里生效，接入层不重复做角色判断。

#### `src/app/schemas.py`
| 类 | 作用 |
|---|---|
| `RegisterIn / LoginIn` | 用户名 3–32、密码 ≥6 |
| `UserOut` | `{ id, username, role }`，不含密码 |
| `TokenOut` | `{ access_token, token_type, user }` |
| `ChatIn` | `{ question(1–500), session_id(1–36) }` |

sessions / schema 接口当前直接返回 `dict`，没有单独定义出参模型。

---

### 3.2 基础层 `core/`

#### `core/db.py`
| 对象 / 函数 | 作用 |
|---|---|
| `meta_engine` | 元数据库引擎（应用账号，读写），`pool_pre_ping` + `pool_recycle=3600` |
| `MetaSessionLocal` | 元数据库 `sessionmaker`，`autoflush=False`、`expire_on_commit=False` |
| `business_engine` | 业务库引擎（只读账号），供 `executor` 使用 |
| `get_db()` | FastAPI 依赖：每个请求一个元数据库 Session，`finally` 关闭 |

元数据库（会话、用户、历史）和业务库（演示数据）是 MySQL 上两个独立的 schema，分别用应用账号和只读账号连接。

#### `core/security.py`
| 函数 | 作用 |
|---|---|
| `hash_password(raw) -> str` | bcrypt 哈希 |
| `verify_password(raw, hashed) -> bool` | 校验密码 |
| `create_access_token(user_id, role) -> str` | 签发 JWT |
| `decode_token(token) -> dict` | 解析 JWT，非法抛 `PyJWTError` |

登出采用无状态方案：前端删 token，服务端不维护黑名单。

#### `core/llm.py`
| 函数 | 作用 |
|---|---|
| `LLMClient.chat(messages, temperature=0) -> str` | 普通对话补全，返回文本 |
| `LLMClient.json(messages) -> dict` | 去掉 markdown 围栏后解析成 dict |
| `LLMClient._strip_fence(text) -> str` | 去掉 ```json 围栏（静态方法） |
| `get_llm_client() -> LLMClient` | 用 `.env` 默认配置造实例 |
| `LLMError` | 调用失败、超时、返回结构异常的统一异常 |

直连 OpenAI 兼容接口（httpx），不引 LangChain。

**chat 的响应结构**（DeepSeek / OpenAI 兼容）：

```json
{
  "id": "chatcmpl-xxx",
  "object": "chat.completion",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "你好！有什么可以帮你？"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 10, "completion_tokens": 8}
}
```

取文本的路径固定是 `data["choices"][0]["message"]["content"]`：

- 路径上任何一层缺失 → `KeyError`，空数组 → `IndexError`，统一转成 `LLMError("模型返回结构异常")`
- `content` 是空字符串或 `None` → `LLMError("模型返回为空")`

---

### 3.3 数据模型 `models/`

#### `models/base.py`
`Base`：SQLAlchemy 2.0 的 `DeclarativeBase`，没有额外的 Mixin。

#### `models/user.py`
| 类 | 字段 |
|---|---|
| `User` | `id, username, password_hash, role, is_active, created_at` |

角色是字符串（`admin / analyst / guest`），没有单独的枚举类；未知角色在 `permission.visible_tables` 里降级为 `guest`。

#### `models/session.py`
| 类 | 字段与作用 |
|---|---|
| `ChatSession` | `id(String36), user_id, title, created_at, updated_at` |
| `Turn` | `id, session_id, question, answer, attempts, elapsed_ms, created_at` |
| `Execution` | `id, turn_id, attempt, stage, sql_text, status, error_raw, error_type, row_count, elapsed_ms, empty_cause, relaxed, created_at` |

`Execution` 一行 = 一次尝试，是回放的数据源。列名是 `sql_text`（`sql` 是保留字），不存结果行。

#### `models/schema_doc.py`
| 类 | 字段 |
|---|---|
| `SchemaDoc` | `id, table_name, column_name, dtype, column_comment, samples(JSON)` |

---

### 3.4 接口层 `api/v1/`

#### `router.py`
`api_router`：聚合 auth / chat / sessions / schema 四个子路由，并提供 `GET /health`。

#### `auth.py`
| 函数 | 路由 | 作用 |
|---|---|---|
| `register(payload, db)` | `POST /auth/register` | 注册，默认角色 `guest`（最小权限） |
| `login(payload, db)` | `POST /auth/login` | 校验密码，签发 token |
| `me(user)` | `GET /auth/me` | 返回当前用户 |
| `logout()` | `POST /auth/logout` | 空操作，前端删除 token |

#### `chat.py`
| 函数 | 作用 |
|---|---|
| `chat_stream(body, user, db)` | `POST /chat/stream`，构造 `Orchestrator` 并返回 `StreamingResponse` |
| `_event_source(orch, body, user)` | 转发 `run()` 的帧；未预期异常转成 `error` 帧 |

`SSE_HEADERS` 关闭缓存与代理缓冲。鉴权由 `current_user` 在建立流之前完成，因此 401 是普通 HTTP 响应；进入流之后状态码已固定为 200。

#### `sessions.py`
| 函数 | 路由 | 作用 |
|---|---|---|
| `_owned_session(db, session_id, user)` | — | 归属校验；不存在或不属于当前用户一律 404 |
| `list_sessions(user, db)` | `GET /sessions` | 会话列表；一次 `group by` 统计 `turn_count` |
| `list_turns(session_id, user, db)` | `GET /sessions/{id}/turns` | 轮次 + 执行记录；两次查询 + 内存分组，避免 N+1 |
| `delete_session(session_id, user, db)` | `DELETE /sessions/{id}` | 按 executions → turns → chat_sessions 顺序删 |

三张表之间没有外键，删除必须手动按依赖顺序。`ChatSession` 由 `orchestrator._ensure_session` 在每轮开场创建并校验归属；列表按 `created_at` 排序，因为 `updated_at` 没有 `onupdate`。

该文件目前没有独立 pytest，归属 404、级联删除、空 turns 靠手工验证。

#### `schema.py`
| 函数 | 路由 | 作用 |
|---|---|---|
| `get_schema(user, db)` | `GET /schema` | 按当前角色过滤后的表结构（`load_docs → filter_schema → 按表分组`） |

该文件目前没有独立 pytest，用假 docs 手工验证过分组与空列表。

---

### 3.5 编排层 `agent/`

#### `state.py`
| 类 | 作用 |
|---|---|
| `TurnState` | 单轮问答的全部上下文：`question, user_id, role, session_id, tables, column_count, schema_text, sql, attempt, result, error_history, attribution, answer, started_at` |
| `TurnState.add_error(attempt, error_raw, error_type)` | 追加一次失败记录，供错误回喂与执行记录落库 |
| `TurnState.elapsed_ms()` | 返回整轮耗时（毫秒整数） |
| `TurnState.to_turn_row()` | 转成落库用的 `Turn`，不负责提交 |

#### `events.py`
| 函数 | 作用 |
|---|---|
| `encode(event) -> str` | 序列化成 `data: {...}\n\n` |
| `schema_recalled(tables, column_count)` | 召回完成；第二个参数是字段总数 |
| `sql_generated(attempt, sql)` | 生成 SQL |
| `sql_validated(attempt, passed, reason, limit_applied)` | 校验结果 |
| `sql_executed(attempt, columns, rows, elapsed_ms, truncated)` | 执行结果 |
| `sql_failed(attempt, error_raw, error_type)` | 执行失败 |
| `empty_attributed(cause, detail, relaxed)` | 空结果归因 |
| `final(answer, attempts, elapsed_ms)` | 收尾 |
| `error(message)` | 全局错误 |

事件名与前端 `App.vue` 的 `apply()` 一一对应，新增事件必须同步改前端。

#### `prompts.py`
| 函数 | 作用 |
|---|---|
| `build_sql_prompt(question, schema_text, system_prompt, feedback=None)` | 拼 SQL 生成用 messages；重写时追加失败反馈 |

系统提示模板归属能力层，由调用方传入；选表和解释消息当前分别由 `retriever`、`explainer` 自行拼装，本文件不重复实现。

#### `orchestrator.py`（核心）
| 函数 | 作用 |
|---|---|
| `run(question, user_id, role, session_id)` | 异步生成器，逐步 yield SSE 帧；召回前先做意图路由 |
| `_route_reply(state, route)` | 非 data 分支的最终回答入口 |
| `_identity_reply(state)` | 查 `app_users` 回答登录账号与角色，不碰业务库 |
| `_meta_reply(state)` | 复用 `load_docs + filter_schema` 列出可查表 |
| `_recall(state)` | `load_docs → filter_schema → recall`，权限第一次生效 |
| `_generate(state, feedback)` | 拼消息 + 调 `generator`，异常不在此捕获 |
| `_validate(state)` | `guard` + `permission` 合并成一次判断，返回**带 LIMIT** 的 sql；失败用 `kind` 标记 `guard` / `permission` |
| `_execute(state, sql)` | `asyncio.to_thread` 执行，避免阻塞事件循环 |
| `_attribute(state)` | `asyncio.to_thread` 归因（`diagnose` 是同步函数） |
| `_explain(state)` | 调 `explainer`，直接 await |
| `_ensure_session(state) -> bool` | 补建 `ChatSession`；已存在时校验 `user_id`，属于别人返回 `False` |
| `_persist_turn(state)` | 开场创建占位 `Turn`，返回自增 id |
| `_finish_turn(turn_id, state)` | 结束回填 `answer / attempts / elapsed_ms` |
| `_persist_execution(turn_id, state, stage, status)` | 每次尝试写一行 `Execution` |

控制流：

```
intent 路由（非 data → final 对应回答，直接返回，不落库）
  ├─ identity → 登录账号 / 角色
  ├─ meta → 当前角色可查的表与字段数
  ├─ chitchat → 引导语
  └─ unclear → 澄清 + 建议问题
  ↓ data
_ensure_session（补建会话；不属于当前用户 → final 提示并结束）
  ↓
_persist_turn（开场，拿 turn_id）
  ↓
recall（空表 → final 澄清，不生成）
  ↓
[generate → guard → execute] × up to max_attempts
         ├─ guard 失败（危险语句 / 语法）→ 回喂原因重写
         ├─ permission 失败（越权表 / 敏感列）→ final 明确提示，直接终止
         ├─ 执行报错 → add_error + repair.build_feedback 重写
         ├─ 结果为空 → attribute → empty_attributed
         └─ 有结果 → explain → final
  ↓
_finish_turn（回填 answer / attempts / elapsed_ms）

校验通过后统一用 `_validate` 返回的 sql（含自动补的 LIMIT）执行与落库。
```

---

### 3.6 能力层 `services/`

#### `permission.py`
| 函数 | 作用 |
|---|---|
| `visible_tables(role) -> set[str]` | 角色可访问的表；未知角色降级 `guest`，返回副本 |
| `is_sensitive_column(name) -> bool` | 敏感列判断（去空白、反引号、大小写后比对） |
| `filter_schema(docs, role) -> list[SchemaDoc]` | 召回前过滤：删越权表 + 敏感列，不改入参 |
| `check_sql_permission(node, role) -> dict` | 生成后校验 `{ok, reason}`；表 / 敏感列 / `*` 三类越权 |

权限配置是模块常量 `ROLE_TABLES` / `SENSITIVE_COLUMNS`，不落库。`check_sql_permission` 收 `guard.validate` 返回的 AST，自己不再 parse（能力层不互调）。
字段级权限按**列名**判断，不区分表，避免 JOIN 归属分析带来的复杂度；`*` 按父节点区分：`Select` / `Column` 拦，`Count`（`COUNT(*)`）放行。

#### `retriever.py`
| 函数 | 作用 |
|---|---|
| `load_docs(db) -> list[SchemaDoc]` | 读全部字段行，按表名、字段顺序稳定排序 |
| `build_schema_text(docs, tables=None) -> str` | 把选中表拼成「表名 + 字段 类型 -- 注释」文本 |
| `recall(question, docs, client=None) -> dict` | 拼候选摘要、LLM 选表并判断 `relevant`，返回 `{tables, columns, schema_text}`；明确无关时 `tables` 为空 |

`recall` **不读库**：`docs` 由 orchestrator 传入，且必须先经 `permission.filter_schema` 过滤。模型只看到摘要（每表前 8 个字段名），完整结构只给选中的表。

空表有两种含义，处理不同：

- 模型明确返回 `relevant=false` 且没有可用表 → `tables=[]`、`schema_text=""`，orchestrator 转澄清
- LLM 失败 / 没给 `relevant` / 只是返回空列表 → 退化为全部表，保证主链路不中断

#### `generator.py`
| 函数 | 作用 |
|---|---|
| `generate(messages, client=None) -> str` | 调模型并清洗，返回以 SELECT / WITH 开头的单条 SQL |
| `_extract_sql(text) -> str` | 去围栏、找 SELECT / WITH 起点；找不到抛 `GeneratorError` |
| `GeneratorError` | 模型输出无法提取 SQL 时抛出 |

#### `guard.py`
| 函数 | 作用 |
|---|---|
| `parse_single(sql) -> Expression` | 解析，要求恰好一条语句 |
| `check_ast(node) -> None` | 根节点必须是 Select；遍历拦截 DDL/DML/系统表/危险函数，违规抛 `GuardError` |
| `has_limit(node) -> bool` | 最外层是否已有 LIMIT |
| `apply_limit(sql, limit) -> str` | 外层包一层 `SELECT * FROM (...) LIMIT n` |
| `validate(sql, max_rows=None) -> dict` | 对外总入口，返回 `{ok, sql, reason, node, limit_applied}` |
| `GuardError` | 校验失败时抛出，由 `validate` 接住转成 `ok=False` |

方言固定在模块常量 `DIALECT = "mysql"`，不作为参数传入。

#### `executor.py`
| 函数 | 作用 |
|---|---|
| `execute(sql, max_rows=None, timeout_ms=None) -> dict` | 只读连接执行，返回 `{ok, columns, rows, row_count, elapsed_ms, truncated, error_raw}` |
| `_jsonable(value)` | Decimal / datetime / bytes 等转成可 JSON 序列化的值 |

执行失败不抛异常：返回 `ok=False` 并带上数据库原文 `error_raw`，由 `repair` 分类。

#### `repair.py`
| 函数 | 作用 |
|---|---|
| `classify(error_raw) -> str` | 先按 4 位错误码、再按关键字归类，返回类型字符串 |
| `build_feedback(error_raw, error_type) -> str` | 拼"原始错误 + 修正提示 + 输出要求"，供下一轮生成 |

类型是字符串（`table_not_found / unknown_column / syntax_error / ambiguous_column / permission_denied / timeout / other`），不是枚举类。

#### `attribution.py`
| 函数 | 作用 |
|---|---|
| `diagnose(question, sql, columns, run=execute) -> dict` | 解析主表 → `COUNT(*)` 判空表 → 去 WHERE 重查，返回 `{cause, detail, relaxed_sql}` |
| `_main_table(node) -> str \| None` | 从 AST 取主表名 |
| `_relax(sql) -> str \| None` | 去掉 WHERE / HAVING，生成放宽后的 SQL |

`cause` 是字符串：`no_data`（表本身为空）、`condition_too_strict`（去条件后有数据）、`other`（解析失败）。

#### `explainer.py`
| 函数 | 作用 |
|---|---|
| `explain(question, sql, result, attribution=None, client=None) -> str` | 拼 system 提示 + 事实清单，调模型写中文回答，再清洗 |
| `_build_facts(result, attribution) -> str` | 列名 / 行数 / 截断标记 / 前 20 行（`None` → `NULL`）/ 归因，纯函数 |
| `_clean(text) -> str` | 去首尾空白与 ``` 围栏；清洗后为空返回兜底句，保证 `final.answer` 非空 |

> 实现与早期设计稿的差异：facts 直接从 `executor` 的返回结果拼，不从 AST 抽；`sql` 只作上下文交给模型，不参与事实计算。理由见 `docs/decisions.md`。

---

### 3.7 数据与评测

#### `data/init/*.sql` + `data/seed.py`
| 文件 / 函数 | 作用 |
|---|---|
| `00_databases.sql` | 建 `sqlpilot_business` / `sqlpilot_meta`，创建只读账号与应用账号 |
| `01_business_schema.sql` | 业务库 5 张表 |
| `02_meta_schema.sql` | 元数据库 5 张表 |
| `seed.main()` | 执行 init 脚本 → 造业务数据 → 写演示账号与 `schema_docs` |
| `seed.seed_business(conn, now)` | 用户 / 商品 / 订单 / 明细 / 退款；订单时间不早于注册、支付不晚于现在（Q102） |
| `seed.seed_meta(conn, now)` | 演示账号 + 从 `information_schema` 抽字段生成 `schema_docs` |

`seed.py` 会 DROP 并重建两个库，执行需要 MySQL root 密码。

#### `eval/run_eval.py`（意图路由评测）
| 函数 | 作用 |
|---|---|
| `parse_args()` | `--questions / --limit / --output / --sleep` |
| `run_cases(cases, sleep)` | 逐条调 `check_intent`，记录 gold / pred / confidence |
| `summarize(results)` | 准确率、误拦率、漏拦率、每类召回、混淆矩阵 |
| `print_report(summary)` | 打印汇总、混淆矩阵、错误样本 |
| `main()` | 读题 → 跑 → 输出，可选写 JSON |

#### `eval/questions.json`
每条：`{ question, route }`，共 64 条：data 23 / meta 13 / identity 8 / chitchat 10 / unclear 10。

#### `tests/`（264 条）
| 文件 | 条数 | 覆盖 |
|---|---|---|
| `test_guard.py` | 57 | 危险语句全拦截、正常语句零误拦、LIMIT 补齐 |
| `test_permission.py` | 36 | 表过滤、字段过滤、越权拦截、CTE |
| `test_repair.py` | 23 | 错误码 / 关键字分类、回喂文案 |
| `test_explainer.py` | 21 | 事实清单、截断与空结果说明、兜底 |
| `test_orchestrator.py` | 19 | 重试、权限终止、路由分支、归属校验、落库 |
| `test_executor.py` | 16 | 真实库、超时、截断、错误带回 |
| `test_intent.py` | 15 | 规则通道、LLM 五分类、失败放行 |
| `test_generator.py` | 15 | 去围栏、取 SELECT、非 SQL 报错 |
| `test_llm.py` | 14 | 响应结构、失败统一 `LLMError` |
| `test_attribution.py` | 13 | 空表 / 条件过严 / 解析失败 |
| `test_retriever.py` | 11 | 选表、`relevant=false` 空表、失败退化 |
| `test_events.py` | 11 | 8 种事件的字段契约 |
| `test_state.py` | 7 | 失败记录、耗时、转 Turn |
| `test_chat.py` | 6 | SSE 帧、401、422、异常兜底 |

`sessions.py` 和 `schema.py` 目前没有独立测试文件。

---

## 4. 前端文件清单

| 文件 | 状态 | 职责 |
|---|---|---|
| `package.json` / `vite.config.js` / `index.html` | ✅ 已有 | 工程配置，`/api` 代理到 8000 |
| `src/main.js` | ✅ 已有 | 应用入口 |
| `src/style.css` | ✅ 已有 | 三栏网格、侧栏、回放、抽屉、登录页，断点 1180 / 820 |
| `src/api.js` | ✅ 已有 | SSE 问数、登录鉴权、`listSessions / fetchTurns / deleteSession / fetchSchema`；请求自动带 `Authorization` |
| `src/auth.js` | ✅ 已实现 | token / user / session_id 的存取与清理；登出时一起清，避免下个账号复用 |
| `src/mock.js` | ✅ 已有 | 演示事件流、演示登录、演示 schema（`?mock=1`） |
| `src/App.vue` | ✅ 已有 | 三栏工作台：左历史 / 中对话与回放 / 右数据源与示例；登录态恢复、SSE 渲染、继续会话 |
| `components/LoginPanel.vue` | ✅ 已实现 | 登录 / 注册切换表单 |
| `components/SessionList.vue` | ✅ 已完成 | 窄屏历史抽屉（宽屏由左栏承担）：会话列表 → 拉取 turns → 展示执行记录，支持删除 |
| `components/HistoryPanel.vue` | ✅ 已完成 | 左栏历史列表：新对话、切换会话回放、删除 |
| `components/TurnReplay.vue` | ✅ 已完成 | 中栏回放视图：按轮展示 execution、SQL、错误、归因与回答，支持继续此会话 |
| `components/SchemaPanel.vue` | ✅ 已完成 | 右栏：`/schema` 返回的表与字段（可展开）+ 按主题分组的示例问题 |
| `components/ProcessTimeline.vue` | ✅ 已有 | 对话视图的过程时间线（回放用 `TurnReplay`，不复用本组件） |
| `components/ResultTable.vue` | ✅ 已有 | 对话视图的结果表格（历史结果未落库，回放不显示） |

---

## 5. 一次请求的调用链

```
POST /api/v1/chat/stream
  → api/v1/chat.py: chat_stream
    → deps.py: current_user                    # Bearer → 验签 → 用户，失败 401
    → agent/orchestrator.py: run
        ├─ services/intent.py: check_intent    # 五分类；非 data 直接 final
        ├─ _ensure_session                     # 补建会话 / 归属校验
        ├─ _persist_turn                       # 落占位 Turn，拿 turn_id
        ├─ services/retriever.py: load_docs
        ├─ services/permission.py: filter_schema      # 权限第一次
        ├─ services/retriever.py: recall              # 选表 + 可回答性
        └─ while attempt <= max_attempts
             ├─ services/generator.py: generate
             ├─ _validate                      # guard.validate + permission.check_sql_permission
             ├─ services/executor.py: execute  # 只读执行（to_thread）
             ├─ services/repair.py: classify / build_feedback   # 执行失败回喂
             ├─ services/attribution.py: diagnose                # 0 行归因
             └─ services/explainer.py: explain                   # 成功收尾
    → agent/events.py: encode                  # 转 "data: {...}\n\n"
  → StreamingResponse
```

---

## 6. 约定

1. **状态只存在于 `Orchestrator`**，`services/` 全部无状态、可独立单测。
2. **SSE 事件名固定**，共 8 种；新增事件必须同时改 `events.py` 和前端 `apply()`。
3. **错误 / 归因类型用固定字符串**：`repair.classify` 返回 `table_not_found / unknown_column / syntax_error / ambiguous_column / permission_denied / timeout / other`，`attribution.diagnose` 返回 `no_data / condition_too_strict / other`；各层不自定义新值。
4. **权限两处生效**：召回前过滤（模型看不到），生成后 AST 校验（SQL 被拦截）。字段级按列名；CTE 名不算真实表。
5. **落库时机**：开场 `_persist_turn` 写占位 `Turn`，每次尝试写一条 `Execution`，结束 `_finish_turn` 回填 `answer / attempts / elapsed_ms`；失败也要落库。
6. **会话归属三道**：前端登出清 `session_id` → `_owned_session` 拦接口 → `_ensure_session` 拦写入。
7. **前端产物**：`src/app/static` 由 `npm run build` 生成，不手改。
