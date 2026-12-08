# DataPilot

自然语言问数（Text-to-SQL）Agent：用中文提问，Agent 自己检索表结构、生成 SQL、安全校验、执行，出错自动重写，查不到时做归因，最后用中文解释结果。

> 当前进度：账号与登录、数据库层、接口模型、SQL 安全校验（`guard`）、只读执行（`executor`）、模型客户端（`llm`）、SQL 生成（`generator`）、错误修复（`repair`）、空结果归因（`attribution`）、Schema 召回（`retriever`）、结果解释（`explainer`）、权限过滤（`permission`）、编排状态（`state`）、SSE 事件（`events`）、SQL 消息拼装（`prompts`）、编排层（`orchestrator`）、SSE 接口（`chat`）、会话回放接口（`sessions`）、Schema 查看（`schema`）、意图路由（`intent`）、前端三栏工作台（历史 / 对话 / 数据源与示例、回放与继续会话）已完成，共 264 条测试；问数主链路已闭环（前端 → `chat` → `orchestrator` → 能力层），意图路由评测已完成（64/64）。整体架构见 `docs/project-structure.md` 的「0.5 整体架构图」。

---

## 一、环境要求

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | 3.12+ | 项目使用 `.venv` 虚拟环境 |
| MySQL | 8.0+ | 本机服务，默认 3306 |
| Node.js | 18+ | 仅在开发前端时需要 |

---

## 二、目录说明

```
sqlpilot/
├── data/               # 建库脚本 + 造数脚本
├── docs/               # 设计文档
├── eval/               # 意图路由评测集与脚本
├── frontend/           # Vue3 + Vite 前端源码
├── src/app/            # FastAPI 后端
│   ├── core/           # 数据库引擎、JWT、LLM 客户端
│   ├── models/         # SQLAlchemy 模型
│   ├── api/v1/         # 路由
│   ├── services/       # 能力层：意图路由、召回、生成、校验、执行、修复、归因、解释、权限
│   ├── agent/          # 编排层：状态机、状态、事件、提示词
│   └── static/         # 前端构建产物（自动生成）
├── tests/              # 单元测试
├── requirements.txt
└── .env.example
```

---

## 三、首次启动

### 1. 安装依赖

```powershell
cd c:\pycharmcode\sqlpilot
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
```

### 2. 配置环境变量

```powershell
Copy-Item .env.example .env
```

然后编辑 `.env`，至少确认这几项：

```ini
# 元数据库（应用账号，读写）
META_DB_URL=mysql+pymysql://sqlpilot_app:SqlPilot_app_2026@127.0.0.1:3306/sqlpilot_meta?charset=utf8mb4
# 业务库（只读账号）
BUSINESS_DB_URL=mysql+pymysql://sqlpilot_ro:SqlPilot_ro_2026@127.0.0.1:3306/sqlpilot_business?charset=utf8mb4

JWT_SECRET=<至少 32 字节的随机串>
LLM_API_KEY=<你的模型密钥>
```

生成 JWT_SECRET：

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

> `.env` 必须放在 `sqlpilot/` 根目录，并且从这里启动服务，否则读不到。

### 3. 初始化数据库

需要 MySQL root 权限：

```powershell
$env:MYSQL_ROOT_PASSWORD="你的root密码"
.\.venv\Scripts\python.exe data\seed.py
```

脚本会完成：

- 建 `sqlpilot_business`、`sqlpilot_meta` 两个库
- 建只读账号 `sqlpilot_ro` 与应用账号 `sqlpilot_app`
- 建 10 张表
- 写入演示数据（200 用户 / 26 商品 / 861 订单 / 160 退款）
- 生成 3 个演示账号和 26 条 schema 元数据

### 4. 启动后端

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir src --reload --port 8000
```

打开：

- 接口文档：http://127.0.0.1:8000/docs
- 健康检查：http://127.0.0.1:8000/api/v1/health

### 5. 启动前端（开发模式）

```powershell
cd frontend
npm install
npm run dev
```

访问 http://localhost:5174 ，`/api` 会代理到 8000。

不想启动前端时，也可以直接构建后由 FastAPI 托管：

```powershell
npm run build     # 产物输出到 src/app/static
```

---

## 四、演示账号

seed 脚本已创建：

| 用户名 | 密码 | 角色 |
|---|---|---|
| admin | admin123 | admin |
| analyst | analyst123 | analyst |
| guest | guest123 | guest |

也可以用 `POST /api/v1/auth/register` 自行注册，新用户默认角色 `guest`。

---

## 五、已实现的接口

| 方法 | 路径 | 说明 | 需要登录 |
|---|---|---|---|
| GET | `/api/v1/health` | 健康检查 | ❌ |
| POST | `/api/v1/auth/register` | 注册（201） | ❌ |
| POST | `/api/v1/auth/login` | 登录，返回 JWT | ❌ |
| GET | `/api/v1/auth/me` | 当前用户（刷新恢复登录态） | ✅ |
| POST | `/api/v1/auth/logout` | 登出（204） | ❌ |
| POST | `/api/v1/chat/stream` | 问数（SSE 流式） | ✅ |
| GET | `/api/v1/sessions` | 会话列表 | ✅ |
| GET | `/api/v1/sessions/{id}/turns` | 轮次与执行记录（回放） | ✅ |
| DELETE | `/api/v1/sessions/{id}` | 删除会话 | ✅ |
| GET | `/api/v1/schema` | 当前角色可见的表结构 | ✅ |

### 命令行验证

```powershell
# 登录
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/login `
  -H "Content-Type: application/json" `
  -d '{\"username\":\"analyst\",\"password\":\"analyst123\"}'

# 带 token 访问
curl.exe http://127.0.0.1:8000/api/v1/auth/me `
  -H "Authorization: Bearer <上一步返回的 access_token>"
```

---

## 六、数据库说明

两个库物理分开，权限不同：

| 库 | 用途 | 账号 | 权限 |
|---|---|---|---|
| `sqlpilot_business` | 被查询的业务数据 | `sqlpilot_ro` | 仅 SELECT |
| `sqlpilot_meta` | 用户、会话、执行历史 | `sqlpilot_app` | 读写该库 |

业务库的只读是**数据库层强制的**：即使应用层校验被绕过，该账号也写不进去。

数据里刻意埋了几种情况，用于测试归因与自愈：

- 122 笔订单 `pay_time` 为 NULL（未支付 / 已取消）
- `refund_status` 使用英文枚举 `refunded / pending / rejected`
- 约 1/17 的用户没有任何订单

---

## 七、常见问题

**Q：启动报 `Access denied for user 'sqlpilot_app'`**

`.env` 没生效，或工作目录不对。确认在 `sqlpilot/` 目录下启动，且 `.env` 存在。

**Q：`ModuleNotFoundError: No module named 'app'`**

启动命令少了 `--app-dir src`。

**Q：`.env` 改了没生效**

`get_settings()` 有 `lru_cache`，进程内只读一次。重启服务（`--reload` 下保存任意 `.py` 也会重启）。

**Q：PyCharm 里 `import app` 报红**

右键 `src` 目录 → Mark Directory as → Sources Root。

**Q：前端 401 一直跳登录页**

检查 localStorage 里的 token 是否过期；默认有效期 720 分钟（12 小时）。

---

## 八、开发命令速查

```powershell
# 启动后端
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir src --reload

# 启动前端
cd frontend; npm run dev

# 构建前端
cd frontend; npm run build

# 初始化/重置数据库
$env:MYSQL_ROOT_PASSWORD="xxx"; .\.venv\Scripts\python.exe data\seed.py

# 运行测试
.\.venv\Scripts\python.exe -m pytest tests -q
```

---

## 九、文档

| 文件 | 内容 |
|---|---|
| `docs/project-structure.md` | 整体架构图、每个矩形的作用、文件职责与函数清单 |
| `docs/decisions.md` | 设计决策与“为什么”问答记录 |
