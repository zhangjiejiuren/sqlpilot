# 设计决策与问答记录

> 记录项目推进过程中确认过的“为什么”。用于复盘，也可直接作为面试时的技术选型说明。

---

## 一、项目定位

### Q1：这个项目的核心难点是什么？

不是“中文翻译成 SQL”，而是**生成错了之后怎么办**：

1. 生成的语句危险 → AST 白名单拦截 + 只读账号兜底
2. 执行报错 → 原始错误回喂模型，定向重写，最多 N 轮
3. 结果为空 → 诊断查询归因，区分“确实没数据”和“条件写错”

普通教程版本通常只做“生成 → 执行 → 展示”，异常就中断；本项目把异常当作一等公民。

### Q2：为什么不用 LangChain 的 SQL Agent？

- 控制流被框架包住，重试、归因、落库的时机无法精确干预
- 出错时难以解释“为什么走了这一步”，不利于面试讲解
- 单测困难，需要 mock 大量框架内部行为

结论：**自研显式状态机**，`services/` 无状态、可单测，`orchestrator` 负责串流程。

### Q3：RAG 和 MCP 要不要现在做？

暂缓。理由：核心闭环（guard / repair / attribution）没完成前，加 RAG 只是给空架子贴装饰。

规划：
- P1 业务知识 RAG（口径定义、同义词、枚举词典）
- P2 把问数能力包成 MCP Server
- 暂不做 Schema 向量召回（25 张表用表摘要 + LLM 选表足够）

---

## 二、整体架构

### Q4：一次请求经过哪些层？

```
前端 → FastAPI(SSE) → Orchestrator(状态机)
                          ├─ Retriever  找表
                          ├─ Generator  写 SQL
                          ├─ Guard      安全校验
                          ├─ Executor   执行
                          ├─ Repair     错误回喂
                          ├─ Attribution 空结果归因
                          └─ Explainer  解释
                     → 落库 → 前端时间线
```

原则：**只有 Orchestrator 有状态**，其余模块都是纯函数/无状态类。

### Q5：前端和后端是怎么通信的？

前端只发一个业务请求：

```http
POST /api/v1/chat/stream
{"question": "...", "session_id": "uuid"}
```

响应是 `text/event-stream`，每一行 `data: {...}` 是一个事件（schema_recalled / sql_generated / sql_executed / final 等）。

`session_id` 是**对话 ID**（业务数据），不是登录凭证；登录凭证是 `Authorization: Bearer <JWT>`。

---

## 三、数据库

### Q6：为什么要两个数据库？

| | 业务库 | 元数据库 |
|---|---|---|
| 存什么 | 用户、商品、订单、退款 | 账号、会话、执行历史、schema 元数据 |
| 归属 | 被查询的数据 | 系统自己的记忆 |
| 账号 | `sqlpilot_ro`（只读） | `sqlpilot_app`（读写） |
| 能否重建 | 能（跑 seed 重建） | 不能（丢了会话和账号全没） |

合并成一个库会出问题：

1. 只读账号被迫拥有系统表权限 → 可能查到 `password_hash`
2. schema 召回的候选表里混入 `app_users`
3. 重建演示数据时把账号和会话一起删掉

### Q7：为什么本机 MySQL，不用 Docker？

本机已装 MySQL 8.0 且服务在跑，直接连即可。Docker 的价值是“环境可复现”，对个人演示不是必需，反而多一层启动步骤。

### Q8：为什么不用 SQLite？

最初想用（零配置），后来改为 MySQL：更接近真实业务、报错信息更真实、只读账号可以在数据库层强约束。

### Q9：为什么元数据库用 ORM，业务库不用？

判断标准：**入口是什么**。

- 元数据库：代码里只有“新增一条 Turn”“改一个字段”这种**操作意图**，没有 SQL → 需要 ORM 把意图翻译成 SQL，还需要事务
- 业务库：SQL 是**现成字符串**（模型生成），直接执行即可；结果只是二维表，不需要对象

补充：业务库也可以用 ORM（技术上完全可行），但因为：
- 结果经常是聚合值、别名列、多表 JOIN，映射不到任何单表模型
- 即使结果恰好是整行，也只能 `session.execute(text(sql))`，Session 退化成连接包装
- 账号只读，ORM 的 add/commit 用不上

所以“可以但没必要”。

### Q10：Session 到底是什么？

**一次数据库工作的上下文**，即工作单元（Unit of Work），维护四样东西：

| 职责 | 作用 |
|---|---|
| 事务边界 | begin / commit / rollback |
| 身份映射 | 同一主键在一次会话内只有一个对象 |
| 变更追踪 | 哪些对象是新增、哪些属性被改 |
| flush | 把累积变更翻译成 SQL 发出去 |

它确实管理连接，但那是**副产品**：需要读写时才向 Engine 借。

### Q11：为什么一个请求一个 Session？

- 事务需要贯穿整个请求（一轮问答要写 Turn + 多条 Execution）
- Session 不是线程安全的，不能跨请求共享
- 全局共享会导致事务和身份映射互相污染

所以“请求级单例”是唯一安全又省资源的粒度。

### Q12：连接池什么时候初始化？为什么要循环预建？

**不需要预建。** `create_engine()` 返回的 Engine 内部就是池子，默认 lazy：用一条建一条，用完归还。

循环预建的代价：

1. 启动慢，且强依赖数据库可用
2. 低峰期大量连接闲置，占 MySQL `max_connections`
3. 空闲连接会被 MySQL 的 `wait_timeout`（默认 8 小时）掐断，池里变成死连接
4. 多 worker 时连接数按倍数放大

替代方案：`pool_pre_ping=True`（取连接前探活）+ `pool_recycle=3600`（到点主动换）。

### Q13：怎么保证用的是同一个连接池？

不是手写单例，而是 **Python 的模块机制**：

- 模块第一次 `import` 时执行顶层代码，创建 Engine
- 结果存进 `sys.modules`，后续 import 直接命中缓存
- 所以 `meta_engine = create_engine(...)` 整个进程只执行一次

成立条件：

1. 同一进程（多 worker 各自一套，属预期行为）
2. 模块名唯一（统一 `from app...`，不能混入 `src.app...`）

### Q14：为什么 `get_settings` 用 `@lru_cache`，而 `get_db` 不用？

| 函数 | 缓存范围 | 原因 |
|---|---|---|
| `get_settings` | 进程级（lru_cache） | 配置不变，全进程共享一份 |
| `get_db` | 请求级（FastAPI 依赖缓存） | Session 是一次性的，不能跨请求 |

给 `get_db` 加 `@lru_cache` 会导致第二次请求拿到已经耗尽的生成器。

### Q15：为什么 `.env` 有时读不到？

`env_file=".env"` 是**相对当前工作目录**，不是相对 `config.py`。

从 `sqlpilot` 目录启动才读得到；从别处启动会静默使用类里的默认值（`CHANGE_ME`）。

优先级：显式参数 > 系统环境变量 > `.env` > 类默认值。
注意 `.env` 里写 `KEY=`（空值）会覆盖默认值，而不是回退。

---

## 四、认证与安全

### Q16：为什么用 JWT，不用 Cookie + Session？

| | Cookie + Session | JWT |
|---|---|---|
| 用户信息 | 存服务端 SessionManager | 存在 token 的 payload 里 |
| 服务端状态 | 有 | 无 |
| 携带方式 | 浏览器自动带 | 前端手动加 `Authorization` 头 |
| 注销 | 删服务端 session 立即生效 | 需黑名单或短过期 |
| CSRF | 需要防护 | 天然免疫 |

本项目是前后端分离 + 跨端口开发，用 header 最省事，不用配 CORS credentials。

### Q17：JWT 的校验原理是什么？

```
signature = HMAC_SHA256(secret, base64(header) + "." + base64(payload))
```

校验时用同一把密钥重算签名并比对。payload 是 base64 明文，可读但改不了——改一个字符，签名就对不上。

`algorithms=[...]` 必须显式传白名单，否则攻击者可把 header 改成 `alg: none` 绕过签名。

### Q18：JWT_SECRET 是什么？

签发和验签用的密钥。泄露等于可以伪造任意用户的 token（包括管理员）。

- 只放 `.env`，不进代码、不进 Git
- 长度至少 32 字节（HS256 要求），否则 PyJWT 会警告

### Q19：密码为什么要哈希，为什么不能自己比较？

- `bcrypt.hashpw` 每次生成随机盐，盐内嵌在结果里（`$2b$12$...`），所以同一个密码两次哈希结果不同
- 因此不能 `hash_password(输入) == 数据库值`，必须用 `bcrypt.checkpw`，它会从哈希里取盐重算
- `checkpw` 做恒定时间比较，防止通过响应时间猜测内容

### Q20：为什么 `verify_password` 要 `try/except ValueError`？

`checkpw` 第一步是从哈希里拆盐。空串或损坏的哈希会抛 `ValueError: Invalid salt`。

这类情况应该算“密码不匹配”（返回 False），而不是让登录接口 500。

原则：**异常 = 这条路走不通；业务失败 = 路走通了但答案是“否”。**

### Q21：`except` 后面填什么异常？

判断顺序：

1. 看报错信息冒号前的类名
2. 看函数 docstring 声明的异常
3. 不确定就 `except Exception as e: print(type(e))` 探测一次

本项目填 `jwt.PyJWTError`，因为签名错、过期、格式错都是它的子类，对外统一是 401。

不要习惯性写裸 `except Exception`，会吞掉自己的 bug。

### Q22：为什么 `decode_token` 不在这里抛 HTTPException？

`core/security.py` 应该与 HTTP 无关：

- 安全层只负责“验”，失败抛 `PyJWTError`
- `deps.current_user` 负责把异常翻译成 401

好处：所有接口的 401 统一；以后换认证方式只改 deps；`security.py` 可脱离 FastAPI 单测。

### Q23：失败时函数该返回什么？

不返回，直接抛。`raise` 和 `return` 是互斥的两条路，`-> dict` 只描述成功路径。

如果设计成“失败返回 None”，每个调用方都要判空，漏一个就崩；异常让错误无法被忽略。

什么时候该返回 None：当“没有”是正常业务结果时（比如按用户名查不到用户）。

### Q24：登录接口为什么不能区分“用户不存在”和“密码错误”？

会泄露哪些账号存在。统一返回 401 + “用户名或密码错误”。

此外登录的 `LoginIn` 不限制密码长度：注册规则以后可能放宽，限制会挡住历史用户。

---

## 五、框架与语法

### Q25：FastAPI 相当于 C++ 里的什么？

相当于 `httplib::Server` + 路由注册 + 请求解析：

| C++ / cpp-httplib | FastAPI |
|---|---|
| `httplib::Server svr` | `app = FastAPI()` |
| `svr.Post("/x", handler)` | `@router.post("/x")` |
| `const httplib::Request& req` | 已解析、已校验的 Pydantic 参数 |
| `res.status = 403; res.set_content(...)` | `raise HTTPException(403, ...)` |

差别：FastAPI 是 ASGI 异步模型，适合 SSE 长连接；`httplib` 是一连接一线程的阻塞模型。

### Q26：为什么用 httpx，不用 httplib / http.client？

`http.client` 是标准库底层，要手写请求头、chunked、超时、重试，且在 `async def` 里会阻塞事件循环。

`httpx`：原生 async、连接池、超时、流式读取，和 FastAPI 同一套异步栈。

### Q27：`Depends` 的语法是什么？

```python
参数名: 类型 = Depends(可调用对象)
```

- 传的是**函数/类本身**，不是调用结果（`Depends(get_db)` 而不是 `Depends(get_db())`）
- 一次请求内，同一个依赖只执行一次（框架的请求级缓存）
- 可以嵌套：`current_user` 依赖 `get_db`

### Q28：为什么 `get_db` 的缓存在请求级？

如果不缓存，一个请求里多个函数各拿一个 Session，会分散事务；如果缓存到进程级，就会跨请求共享 Session，直接串数据。

### Q29：`bearer` 为什么不放进 `__all__`？

`__all__` 规定的是“这个模块对外提供什么”，不是“模块里有什么”。

- `get_db`、`current_user` 会被其他模块 import → 导出
- `bearer` 只在 `current_user` 内部使用 → 内部实现细节

`Depends` 是从 `fastapi` 导入的，更不属于本模块的导出。

### Q30：`HTTPBearer(auto_error=False)` 没人传参，它在操作什么？

它是个可调用对象，FastAPI 每次请求会把**当前 Request** 隐式注入给它。

`auto_error=False` 表示解析不到就返回 `None`，而不是自己抛错。

它返回的是 `HTTPAuthorizationCredentials` 对象（含 `scheme` 和 `credentials` 两个字段），不是 token 字符串本身。

### Q31：`Bearer` 是不是解析请求头？

是解析**一个特定的头**：`Authorization`。

HTTP 头转字典由 uvicorn/Starlette 完成；`HTTPBearer` 在上面再做一步：取 `authorization`、校验 scheme、拆出 token。

---

## 六、接口数据模型（schemas.py）

### Q32：schemas.py 是干嘛的？

定义接口的数据形状：

| 作用 | 说明 |
|---|---|
| 声明 | 规定字段名、类型、约束 |
| 校验 | 请求到达时自动执行，不合格返回 422 |
| 过滤 | 响应只输出声明过的字段，防止泄露 `password_hash` |
| 文档 | 自动生成 `/docs` 里的字段说明 |

### Q33：它是规定类型还是做校验？

都是。文件本身只**规定**，Pydantic 在类创建时按规定生成校验器，运行时执行。

和普通类型标注的区别：普通标注运行时不检查，Pydantic 真的检查。

### Q34：Pydantic 到底替我们做了什么？

把“机械的 if 判断”变成“声明式规则”。它自动生成：

- 字段存在性检查、类型检查、类型转换
- 长度/范围/正则约束
- 错误汇总（一次性列出所有问题）
- 422 响应体
- OpenAPI schema
- 输出序列化与字段过滤

### Q35：`Field` 负责执行校验吗？

不是。`Field(min_length=3)` 只是装规则的盒子（`FieldInfo`），执行者是 Pydantic 生成的校验器。

即使不写 `Field`，`username: str` 也会校验“必须是字符串”。

### Q36：`BaseModel` 为什么这么重要？

它是 FastAPI 数据层的地基，提供构造、校验、序列化、文档四类能力。

字段是你写的，方法全是继承来的（`model_validate`、`model_dump`、`model_dump_json`、`model_json_schema` ...）。

### Q37：`model_validate` 是干什么的？

把“别的形状的数据”转成模型实例：

| 输入形状 | 取值方式 |
|---|---|
| dict | `data["id"]` |
| ORM 对象 | `user.id` |
| JSON 字符串 | 用 `model_validate_json` |

“形状”指载体和取值方式，不是内容。

### Q38：为什么要 `from_attributes=True`？

Pydantic 默认只认 dict。ORM 对象是属性访问，不加这个配置会报 `model_type` 错误。

加了之后，`UserOut.model_validate(user)` 会按字段名去对象上找同名属性。

如果接口声明了 `response_model=UserOut`，FastAPI 会自动完成这一步，不用手写 `model_validate`。

---

## 七、前端

### Q39：为什么有 `frontend/` 又有 `src/app/static/`？

| 目录 | 是什么 |
|---|---|
| `frontend/` | 源码（Vue / JS / CSS） |
| `src/app/static/` | `npm run build` 生成的产物，由 FastAPI 托管 |

浏览器不认 `.vue` 和 `import` 语法，必须先编译。

开发时两个服务（Vite 5174 代理 `/api` 到 8000）；部署时只跑 FastAPI，静态目录挂到 `/`。

### Q40：前端发送的数据是什么？

```json
POST /api/v1/chat/stream
{"question": "上个月下单超过 3 次的用户有多少", "session_id": "uuid"}
```

- `question`：纯文本
- `session_id`：对话标识，存 localStorage，用于落库和回放
- 登录后还会带 `Authorization: Bearer <token>`

---

## 八、明确的边界

| 不做 | 原因 |
|---|---|
| 自然语言建模、图表生成 | 偏离“执行环可控”这条主线 |
| 数据写入 / ETL | 业务库只读是安全底线 |
| 模型微调 | 成本和收益不匹配 |
| Schema 向量召回 | 25 张表时收益低，维护成本高 |

---

## 九、SQL 安全校验（guard）

### Q41：为什么需要 guard？在 prompt 里写“不要生成危险 SQL”不够吗？

不够。模型输出是**不可信输入**：它在 prompt 里答应得好好的，实际可能给出多语句拼接、全表扫描或系统库查询。提示词只是建议，不是约束；能被代码保证的东西，不要交给模型自觉。

guard 是模型输出到数据库之间唯一的闸门，并且是纯函数，可以秒级单测。

### Q42：guard 具体挡哪三类？

| 闸门 | 挡什么 | 例子 |
|---|---|---|
| 单条 | 多语句拼接 | `select 1; drop table users` |
| 只读 | 写操作、锁、系统库、危险函数 | `truncate orders` / `for update` / `mysql.user` / `sleep(5)` |
| LIMIT | 无上限全表扫描 | `select * from orders` → 自动包 `LIMIT 200` |

前两类是拦截，第三类是修补。

### Q43：为什么用 AST 而不是正则匹配关键字？

正则会被两种情况坑：

- **误杀**：`select 'drop table'` 字符串里带关键字
- **漏杀**：`DrOp/**/TaBlE`、大小写变化、换行注释

sqlglot 把 SQL 解析成语法树，检查的是结构（根节点是不是 Select、树里有没有 Insert 节点），文本怎么变形都绕不过去。

### Q44：为什么用 `sqlglot.parse` 而不是 `parse_one`？

`parse` 返回**按语句拆开的列表**，能显式数条数；`parse_one` 只给一个表达式，多语句时的行为不可控（当前 sqlglot 30.x 会把它们包成一个 `Block` 节点，早期版本可能只取第一条）。

guard 需要的是"检测到 2 条语句"这种**可回喂给模型的原因**，而不是一个 `Block` 节点：

- `parse("select 1; drop table users")` → `[Select, Drop]`，能报"只允许一条，检测到 2 条"
- `parse_one(同一条)` → `Block`，根节点检查只会报"检测到 Block 操作"，模型看不懂
- 空串：`parse` 返回 `[None]`（可过滤），`parse_one` 直接抛 `ParseError: No expression was parsed from ''`

所以 guard 用 `parse` 自己数条数，不把多语句的判断交给库的默认行为。

### Q45：为什么 `sql.strip() is None` 永远为 False？

`str.strip()` 永远返回 `str`，空字符串是 `""`，不是 `None`。`is None` 问的是“是不是 None 这个特殊对象”，不是“是不是空”。

正确写法是判真值：

```python
if not (sql or "").strip():
```

`sql or ""` 顺便把 `None` 兜住。

### Q46：`check_ast` 为什么要遍历整棵树？

因为危险操作可能藏在任何位置：子查询、JOIN、CTE。只看 FROM 后面的第一张表，会漏掉：

```sql
select * from orders o join mysql.user u on 1 = 1
```

`node.walk()` 一次遍历所有节点，包括根节点自己。

### Q47：为什么 `table.db` 是空字符串而不是 `None`？

实测 sqlglot 对没有库名的表返回 `db=''`、`catalog=''`。所以判断库名要先兜底再统一大小写：

```python
schema = (sub.db or sub.catalog or "").lower()
```

`lower()` 必须加，`MYSQL.USER` 能正常解析，库名会保留原大小写。

### Q48：为什么危险函数只查 `exp.Anonymous`？

因为已知函数会被解析成具体类：`count` → `exp.Count`，`md5` → `exp.MD5`，根本不经过 `Anonymous`。

而 `sleep` / `load_file` / `benchmark` 这类“sqlglot 不认识”的函数，全部落在 `Anonymous` 上，正好是我们的黑名单对象。只查它，天然不会误杀聚合函数。

另外函数名保留原大小写，查表前要 `.lower()`，否则 `SLEEP(5)` 会漏。

### Q49：`reason` 是什么？在哪定义？

它不是某个变量，而是 `validate` 返回 dict 的字段，内容来自 `raise GuardError(...)` 的 message：

```
check_ast 抛 GuardError("禁止的 SQL 操作：Lock")
  → validate 捕获，reason = str(exc)
  → 返回 {"ok": False, "reason": ...}
```

三个消费方共用这一根字符串：前端时间线（用户看）、回喂 prompt（模型看）、落库回放（事后复盘）。所以要写成人能看懂的话，并带上节点类型或库名。

### Q50：`has_limit` 为什么只看最外层？

结果集大小由最外层决定。内层有 LIMIT 不代表安全：

```sql
select * from (select * from orders limit 10) t
```

外层没有限制，一旦加 JOIN 或聚合就可能放大。所以只认最外层；内层有没有 LIMIT 不影响判断。

### Q51：为什么 `(select 1) limit 5` 必须“先查自己再拆”？

因为 limit 可能挂在 `Subquery` 自己身上。实测：

```
(select 1) limit 5     → 根 Subquery 的 args["limit"] = 5，内层 Select 没有
(select * from t limit 3) → 根 Subquery 没有，内层 Select 有
```

先拆一层再查，第一种会漏判，`apply_limit` 就会多包一层。正确顺序是循环里先查 `args.get("limit")`，不是 Subquery 才退出。

### Q52：为什么不把已有的 LIMIT 数值收敛到上限？

当前只判“有没有”，不判大小：`limit 1000000` 会原样放行。收紧要处理 `LIMIT n`、`LIMIT offset, n`、`LIMIT n OFFSET m` 三种写法，演示库数据量小、收益低，先留作已知边界。

面试时主动说明这一点，比假装没有边界更好。

### Q53：`validate` 为什么返回 dict 而不是抛异常？`limit_applied` 什么意思？

校验失败在业务上是**正常分支**（模型写错了，重写就行），不是程序出错。返回 dict 让调用方不必用 try 包裹。

`limit_applied` 表示“我这次有没有补 LIMIT”，不是“原 SQL 有没有 LIMIT”——两者正好相反：

| 原 SQL | has_limit | 实际补了吗 | limit_applied |
|---|---|---|---|
| `select * from orders` | False | 补了 | True |
| `select * limit 10` | True | 没补 | False |

它最终进 SSE 事件，前端时间线要显示“已自动添加 LIMIT 200”。

---

## 十、执行层（executor）

### Q54：为什么业务库用 `Engine` 直连，不走 ORM Session？

SQL 是现成字符串，结果只是二维表；没有对象要映射，也没有写操作要提交（账号只读）。用 Session 只会把执行退化成“连接包装”，还多一层事务和身份映射。

元数据库相反：只有“新增一条 Turn”这类意图，需要 ORM 翻译和事务。

### Q55：超时怎么实现？为什么不用 `read_timeout`？

`read_timeout` 是**网络层**超时：一段时间收不到数据就断开，管不了“数据库一直在算但没返回”。

SQL 执行超时用 MySQL 原生变量：

```sql
SET SESSION max_execution_time = 5000   -- 毫秒，只对 SELECT 生效
```

超时后 MySQL 主动中断并返回错误码 3024。

### Q56：为什么必须每次执行前设一次？

`max_execution_time` 是**连接级**设置，而连接来自池子。这次借到连接 A，下次可能是连接 B，B 上没有这个设置。所以只能在拿到连接后立刻设。

### Q57：`with engine.connect()` 到底保证什么？连接获取失败怎么办？

只保证一件事：**借到了连接，离开代码块时一定 close 归还**，无论正常结束、`return` 还是抛异常。

如果 `connect()` 本身就失败（池满、数据库挂了），代码块不会进入，也没有连接要还，异常直接抛出。因此 `try` 要把整个 `with` 包住，让“连不上数据库”也变成 `ok=False + error_raw`，而不是 500。

### Q58：为什么 `fetchmany(max_rows + 1)` 要多取一行？

表面原因：`fetchmany(n)` 只返回最多 n 行，**不返回“还有没有更多”这个标记**。只取 n 行时，“恰好 n 行”和“超过 n 行”拿到的结果完全一样，截断状态无法区分。

| 实际行数 | `fetchmany(200)` | `fetchmany(201)` | truncated |
|---|---|---|---|
| 50 | 50 | 50 | False |
| 200 | 200 | 200 | False |
| 500 | 200 | **201** | True |

为什么不能靠“总数”元数据：

- `COUNT(*)`：要再查一次，成本翻倍；两次查询之间数据还可能变化（除非同一事务快照）
- `rowcount`：PyMySQL 默认游标是**客户端全量缓冲**的，`execute` 之后 `rowcount` 才等于行数（实测 50）；换成服务端游标就不可用
- `SQL_CALC_FOUND_ROWS`：MySQL 8 已弃用，而且更慢

真正的根因（也是这个设计最容易讲错的地方）：PyMySQL 默认的 `Cursor` 在 `execute` 时就把**全部结果**读进了客户端内存（源码里 `self._rows = result.rows`）。所以 `fetchmany(n+1)` 限制的只是“交给应用 / SSE 的行数”，**不是**“数据库发了多少、内存里占了多少”。

实测：直接 `execute("select id from orders", max_rows=5)`，驱动已经把 861 行全部拉下来了，`fetchmany(6)` 只是在已有的列表上切了 6 个。

因此防护是两层的：

| 层 | 手段 | 管什么 |
|---|---|---|
| 数据库侧 | guard 补的 `LIMIT 200` | 数据库最多只发 200 行，控制传输与内存 |
| 应用侧 | `fetchmany(max_rows + 1)` | 交给前端 / 落库的行数，以及截断标记 |

如果 SQL 没经过 guard（手写、其他调用方），要真正流式读取必须 `execution_options(stream_results=True)`，pymysql 方言会切换到 `SSCursor`。

结论：`+1` 是“用多读一行来观测截断”，因为截断这个事实不存在于任何元数据里；而内存安全不能靠它，靠的是 guard 的 `LIMIT`。

### Q59：`truncated` 表示“数据库里还有更多数据”吗？

不是。它只表示“executor 这一次取数超出上限、被我们切掉”。数据库被 guard 的 `LIMIT 200` 截断这件事由 `limit_applied` 表达，前端分别提示。

因此在正常链路里 `truncated` 几乎恒为 `False`：SQL 已被 guard 包成 `LIMIT 200`，数据库不会返回第 201 行。它真正会触发的场景是模型自带超大 `LIMIT`、绕过 guard 直接调用 `executor`，或 `validate` 与 `execute` 的 `max_rows` 不一致；`+1` 是防御性设计，不是主链路信号。

### Q60：为什么 `_jsonable` 放在 executor？为什么不 `json.dumps(default=str)`？

pymysql 返回 `Decimal` / `datetime` / `bytes`，都不是 JSON 类型。转换规则只跟**数据库类型**有关，与事件格式无关，而且回放历史数据也要用同一套规则，所以放在最靠近数据源的地方。

`default=str` 能让序列化不报错，但会把 `Decimal('1234.50')` 变成字符串 `"1234.50"`，前端排序、求和全变成字典序，类型信息在传输层被抹平。

### Q61：为什么用 `perf_counter`？失败分支为什么也计时？

`time.time()` 是墙上时钟，被 NTP 校时或手动改时间会影响，可能算出负数；`perf_counter` 单调递增，专门测间隔。

失败分支计时是因为耗時本身是诊断信息：`3ms` 说明秒失败（表名错），`5004ms` 说明被超时掐断，两者排查方向完全不同。而且这行的成本可以忽略。

### Q62：为什么只捕获 `SQLAlchemyError`？不会漏吗？

不会。它是 SQLAlchemy 所有异常的基类：

```
SQLAlchemyError
├── DBAPIError
│   ├── ProgrammingError   表/字段不存在、语法错、权限不足
│   ├── OperationalError   连不上、语句超时 3024
│   └── IntegrityError     唯一键冲突
├── TimeoutError           连接池等连接超时
└── StatementError         SQL 参数绑定问题
```

其他异常（`NameError`、`TypeError`）是代码 bug，必须抛出去。若写 `except Exception`，自己少写一对括号的 `TypeError` 会被伪装成“SQL 执行失败”，排查方向全错。

### Q63：`error_raw` 为什么必须是字符串？`orig` / `getattr` / `or` / `str` 各干什么？

下游三个地方都只认字符串：`json.dumps`（SSE）、`"1146" in error_raw`（repair 分类）、`Execution.error_raw` 的 Text 列。

| 零件 | 作用 |
|---|---|
| `exc.orig` | SQLAlchemy 包装前、pymysql 抛出的原始异常，里面是 MySQL 的码和原文 |
| `getattr(exc, "orig", None)` | 安全取属性：没有 `orig` 的异常（如池超时）不抛 `AttributeError`，返回 `None` |
| `A or B` | 返回第一个真值，不是布尔值：有 `orig` 用它，没有或为 `None` 用 `exc` |
| `str(...)` | 把选中的异常对象转成文本 |

少了 `str` 拿到的是对象（JSON 直接 `TypeError`）；少了 `getattr` 遇到无 `orig` 的异常直接崩。

### Q64：为什么不能用 `select sleep(2)` 测语句超时？

MySQL 被 `max_execution_time` 打断时，`SLEEP()` 会**返回 1 而不是抛 3024**，`BENCHMARK` 同样如此，查询看起来“成功”了。

要触发 3024 得用真正扫描数据行的查询，比如三重 JOIN；这也是 `test_executor.py` 里超时用例的写法。

---

## 十一、分层与配置

### Q65：三层依赖规矩是什么？

1. 只能向下依赖：前端 → 接入层 → 编排层 → 能力层 → 基础层 → 外部。出现反向 `import` 就是分层破了
2. 能力层内部互不调用：`executor` 不认识 `repair`，`repair` 不认识 `generator`，全部由 `orchestrator` 串
3. 只有编排层有状态：其余模块都是“输入 X → 输出 Y”，可以脱离 FastAPI 单测

### Q66：`max_rows` 和 `statement_timeout_ms` 是“Agent 执行时间”吗？

不是。三个配置属于不同层：

| 字段 | 谁用 | 约束什么 |
|---|---|---|
| `max_attempts` | `orchestrator` | Agent 最多重试几轮 |
| `max_rows` | `executor` | 结果集行数上限 |
| `statement_timeout_ms` | `executor` | 单条 SQL 在 MySQL 里最多执行多久 |

`statement` 指 SQL 语句，不是 Agent。目前没有“一次提问总耗时”的限制；若需要，会是新的 `agent_timeout_ms`，由 orchestrator 控制。

### Q67：`.env` 里的 `MAX_ROWS` 是怎么被读到的？

`config.py` 声明了 `max_rows: int = 200`，pydantic-settings 读环境变量时**大小写不敏感**，`MAX_ROWS` 会自动映射到 `max_rows`。

所以 `get_settings().max_rows` 能拿到 `.env` 的值；函数参数默认写 `None` 而不是 200，避免“改了配置不生效”。

---

## 十二、错误修复（repair）

### Q68：为什么 `classify` 和 `build_feedback` 要拆成两个函数？

`error_type` 有两个去处：一是给 `build_feedback` 决定说什么，二是落库到 `Execution.error_type`，回放和评测都要用。合并成一个函数后，只能拿到最终文案，分类字段就丢了。

拆开还有个好处：测试粒度不同。“分类对不对”和“文案有没有带原始错误”是两件事，分开断言，挂了能立刻定位。

### Q69：为什么先查错误码，再查关键字？

错误码精确，关键字只是兜底：

1. `re.search(r"\((\d{4})", text)` 命中 → 查 `ERROR_CODE_TYPES`
2. 码不认识或抽不到 → 转小写逐条匹配 `KEYWORD_TYPES`
3. 都不中 → `other`

关键字匹配必须区分方向：是 `key in text`，不是 `text in key`。

### Q70：`build_feedback` 为什么保留原始错误？

模型需要看到具体错误码和表名（`1146`、`orders2`），才能定向修改。把原始错误“翻译成友好句子”会丢掉这些线索。

所以文案结构固定为：说明 + **原始错误原文** + 修正方向 + 输出要求。

### Q71：为什么分类失败统一归 `other`，不新增更多类型？

`other` 是兜底，不追求穷举。新增类型必须有对应的修正策略，否则分类没有意义。

当前只有 6 个已知类型（表不存在、字段不存在、语法错、歧义、无权限、超时），其余一律 `other`。

---

## 十三、空结果归因（attribution）

### Q72：为什么只做“去掉 WHERE”这一种放宽？

这是唯一能安全自动化的一种：语义明确、可解释、可还原。

其他放宽（改时间范围、放宽阈值、换 LIKE）都需要理解业务意图，容易把语义改错。宁可归因为 `other` 让用户自己判断，也不要给一个“看起来有结果、实际答非所问”的查询。

### Q73：为什么先 `COUNT(*)` 再去 WHERE？

先判断“表本身有没有数据”：

| 顺序 | 结果 | 动作 |
|---|---|---|
| 先 COUNT | 0 行 | 直接 `no_data`，省一次查询 |
| 先 COUNT | 有数据 | 再放宽，继续诊断 |

反过来的话，空表也要跑一次放宽查询，纯浪费。

### Q74：“表里有数据”为什么不是结论？

它只是**继续诊断的前提**。结论只有三种：`no_data`、`condition_too_strict`、`other`。

代码里的典型错误是把 `if total == 0 ... else: return other` 写成终点，导致 `condition_too_strict` 永远出不来。

### Q75：为什么诊断失败也返回 `other`，不抛异常？

归因是“锦上添花”：诊断查询超时、表名解析不到、权限不足，都不应该让一次本来已经成功的问数变成 500。

所有异常收敛成 `{"cause": "other", ...}`，主链路继续走 explainer。

### Q76：为什么允许用 sqlglot 重新生成 SQL？

因为诊断用的 SQL 只用于“探测有没有行”，不展示给用户，也不落库。重新排版可以接受。

反过来，最终执行的 SQL 不能用 AST 再生成——会丢注释、改大小写，回放页面上和模型生成的原文对不上。这也是 `guard.apply_limit` 用字符串包一层、而不是改 AST 的原因。

---

## 十四、Schema 召回（retriever）

### Q77：候选清单和 schema 文本为什么要拼两次？

服务两个不同任务，详略不同：

| | 候选清单 | schema 文本 |
|---|---|---|
| 时机 | 选表前 | 选表后 |
| 范围 | 全部表（5 张） | 选中的 1–3 张 |
| 内容 | 表名 + 字段名 | 类型 + 注释 + 样例 |
| 目的 | 判断相关性 | 生成正确 SQL |

一开始就给完整 schema，就失去了召回省 token 的意义；选完表还给精简清单，模型会缺字段类型和含义。

### Q78：召回失败为什么退回全部表？

召回是优化，不是主链路前提。模型超时、返回非法 JSON、选了空列表，都应该继续生成 SQL。

空 schema 会导致生成必错，所以兜底必须是“全部表”。

### Q79：为什么要过滤模型返回的表名？

模型会编造 `orders2` 这种不存在的表。不过滤的话，`build_schema_text` 里找不到对应数据，输出的 schema 会缺表，而表面上“召回成功”。

用真实表名集合过滤，未知名字直接丢弃；过滤后为空则退回全部表。

### Q80：`load_docs` 为什么一定要 `order_by`？

MySQL 不保证返回顺序。顺序不稳定会导致：

- 提示词每次都不同，模型输出跟着抖
- 测试断言随机挂

按 `table_name, id` 排序后，同一份数据每次拼出的文本完全一致。

### Q81：`build_schema_text` 为什么把空列表当成“全部表”？

`None` 和 `[]` 在调用方语义上都是“没有指定具体表”。如果 `[]` 返回空字符串，那么“召回失败 → 退回全部表”这个兜底会在这里失效。

统一成“空 = 全部”，两层语义才一致。

---

## 十五、ORM 与查询写法

### Q82：`db.get` / `db.query` / `select` 三者怎么选？

| 写法 | 适用 | 返回 |
|---|---|---|
| `db.get(User, 1)` | 按**主键**取一条 | 对象 / `None` |
| `db.execute(select(User).where(...))` | 任意条件、列表、分页 | `Result`（行） |
| `db.scalars(select(User)...)` | 单实体或单列 | `ScalarResult` |
| `db.query(User)` | 1.x 遗留写法 | `Query` |

新代码只用前三种。`db.get` 会先查身份映射，命中就不发 SQL。

### Q83：`scalars` 和 `execute` 的区别是什么？

同一个 SQL，返回形状不同：

- `execute(stmt).all()` → 每行是 `Row`，行里有几个"结果项"就几个元素
- `scalars(stmt).all()` → 每行只取**第一个结果项**

| `select` 的内容 | execute 每条结果 | scalars 每条结果 |
|---|---|---|
| 实体 `select(User)` | `(User对象,)` | `User对象` |
| 单列 `select(User.id)` | `(1,)` | `1` |
| 多列 `select(id, name)` | `(1, 'admin')` | `1`（第二列被丢） |

所以多列查询不要用 `scalars`。

### Q84：为什么业务库不用 Session，元数据库用？

| | 元数据库 | 业务库 |
|---|---|---|
| 访问方式 | `Session` | `Connection` |
| 结果 | ORM 对象 | 二维行 |
| 原因 | 有写操作、需要事务和对象追踪 | 只读、SQL 是现成字符串、结果是聚合/JOIN，映射不到单表模型 |

技术上业务库也能用 `Session(bind=business_engine)`，但没有收益，反而多一层身份映射。

### Q85：为什么 `"no_data"` 这类字符串必须严格写？

它们不是文案，是**契约常量**。`orchestrator`、事件、落库、评测都按字符串匹配：

```python
if info["cause"] == "no_data":
    ...
```

写成 `"no data"` 后这个分支永远不成立，前端也不会提示“数据本身为空”，而且不会有任何报错——属于最难发现的 bug。

---

## 十六、工程细节

### Q86：为什么不能用生成器当成员集合？

```python
tables = set(tables) if tables else (d.table_name for d in docs)
```

生成器只能消费一次。`in` 每查一次就往前推进，走过的不再回来。它偶尔“看起来能跑”，是因为遍历顺序恰好和查询顺序一致；换个顺序就漏。

需要反复成员判断，就老老实实建 `set`。

### Q87：为什么 `count(*)` 查询的 `row_count` 是 1？

`row_count` 表示“结果有几行”，不是“计数结果”。

```python
{"columns": ["count(*)"], "rows": [[861]], "row_count": 1}
```

真实数字在 `rows[0][0]`。所有聚合查询都适用这个规则。

### Q88：提示词模板应该放哪一层？

放**能力层**（services），不放 agent。

`prompts.py` 是纯字符串模板，无状态；如果放 agent，`services/generator.py` 去 import 它就变成“能力层依赖编排层”，方向反了。

当前 `TABLE_SELECT_SYSTEM` 暂时写在 `retriever.py` 内部；后续建 `services/prompts.py` 时统一收拢。约定：**orchestrator 负责决定用哪套提示词和拼接反馈，service 只负责调用模型和清洗结果**。

---

## 十七、结果解释（explainer）

### Q89：事实清单为什么从执行结果拼，而不是从 AST 抽？

早期设计稿写的是 `sql_facts(ast) -> dict`，实现时改成读 `executor` 的返回。原因是解释要回答的是"**查到了什么**"，不是"查了什么"：

| 信息 | AST | 执行结果 |
|---|---|---|
| 过滤条件、JOIN、聚合 | 有 | 没有 |
| 实际返回几十行 | 不知道 | `row_count` |
| 是否被截断 | 不知道 | `truncated` |
| 值为 `NULL` 的单元格 | 不知道 | `rows` 里直接看到 |

行数和截断是解释里最容易说错、也最影响可信度的两个事实，AST 根本给不出。所以 `sql` 只作为上下文塞给模型，不参与事实计算；模型看到的数字全部来自 `result`，不会算错。

### Q90：为什么 `_build_facts` 只给前 20 行？

两个理由：token 成本，和"模型忍不住算数"。

把 200 行全塞进 prompt，模型很容易顺手给出"平均金额大约……"这类没被要求、也没校验过的结论，而它的算术恰恰是最不可靠的部分。给 20 行 + 明确的总行数，既够模型看出数据长什么样，又不给它编造统计量的机会。

### Q91：`_clean` 清洗后为空，为什么返回兜底句而不是抛异常？

`final.answer` 的契约是"永远非空"，前端不处理空串，`orchestrator` 也不该为这件事加分支。

`LLMError` 的语义是"模型调用失败"，而模型回一对空围栏（` ```\n``` `）只是小失误，此时整轮查询其实成功了，值得给一句"查询结果如下"让用户自己看表格，而不是降级成错误事件。

同理，`temperature` 用 0.2 而不是生成 SQL 时的 0：解释是自然语言，允许一点措辞变化；SQL 必须稳定复现。

---

## 十八、权限过滤（permission）

### Q92：权限为什么不建表，写成模块常量？

演示项目里权限是**配置**，不是业务数据：三档角色、五张表、一个敏感列，写死成 `ROLE_TABLES` / `SENSITIVE_COLUMNS` 比建表少一整套迁移、ORM、管理接口。

代价是改权限要发版。如果这是真业务，权限一定进库（角色表 + 角色-表关联 + 角色-字段关联），并且要支持运行时变更和审计。面试被问到时主动说明这个边界，比假装设计得很通用更有说服力。

### Q93：为什么要在"召回前"和"生成后"各拦一次？

两次拦的是两类不同的东西：

| 时机 | 拦什么 | 手段 |
|---|---|---|
| 召回前 `filter_schema` | 模型**不该知道**的表和字段 | 从 schema 文本里删掉 |
| 生成后 `check_sql_permission` | 模型**猜出来**的表和字段 | AST 校验，拒绝执行 |

只做前者，模型可以凭常识写 `SELECT * FROM users`；只做后者，模型每次都会看到 `users` 的存在，越权尝试率大幅上升，而且生成的 SQL 频繁被拒，体验很差。

字段级只按列名判断（`phone` 在哪个表都算敏感），不做"列归属表"的分析：JOIN 之后 `u.phone` 的归属要追踪别名，收益远小于复杂度。

### Q94：`SELECT *` 为什么按父节点区分，`COUNT(*)` 却放行？

`find_all(exp.Star)` 会把所有星号都找出来，但星号有两种含义：

| SQL | 星号父节点 | 含义 | 处理 |
|---|---|---|---|
| `SELECT * FROM orders` | `Select` | 取出整行所有列 | 拒 |
| `SELECT u.* FROM users u` | `Column` | 同上，带限定名 | 拒 |
| `SELECT COUNT(*) FROM orders` | `Count` | 只返回一个计数 | 放行 |

一刀切拒绝会让"有多少订单"这种最基础的问法失效；只看父节点是 `Select` 又会漏掉 `u.*`（它被当成列节点，`name` 是 `*`）。所以判据是 `isinstance(star.parent, (exp.Select, exp.Column))`。

注意 `SELECT *` 在 `find_all(exp.Column)` 里**什么都不返回**——这是必须单独处理星号的根因，只靠列名检查永远抓不到它。

---

## 十九、编排接线

### Q95：`recall` 为什么改成收 `docs`，而不是自己 `load_docs(db)`？

因为权限过滤必须插在"读完表结构"和"交给模型选表"之间，而这个位置原来被封在 `recall` 函数体里。

两种改法：

| 做法 | 问题 |
|---|---|
| `recall` 加 `role` 参数，内部调 `filter_schema` | `retriever` 依赖 `permission`，能力层从树变成网 |
| **`recall` 收 `docs`，`load_docs` 提到 orchestrator** | 改签名和 4 条测试，但依赖方向保持干净 |

选后者。调用顺序变成：

```python
docs = retriever.load_docs(db)
docs = permission.filter_schema(docs, role)
recalled = await retriever.recall(question, docs, client)
```

`recall` 从"读库 + 选表的一条龙"变成"纯加工"：给什么数据就选什么表，不关心数据从哪来。这正好对应"能力层无状态、编排由 orchestrator 负责"的约定。

副产品：测试不再需要用 `monkeypatch` 伪造 `load_docs`，直接传 `DOCS` 列表即可，比原来更简单。

如果只靠生成后的 `check_sql_permission` 兜底，guest 问 `users` 会连续被拒 3 次——模型在 schema 里看得到这张表，就会一直写它。这是"必须做第一次过滤"的直接证据。

### Q96：为什么落库拆成"开场建 Turn + 结束回填"？

因为 `executions.turn_id` 非空，必须先有 `Turn` 的自增 id 才能写过程记录：

```text
_persist_turn   开场 INSERT，answer 先占位
   ↓ 拿到 turn_id
_persist_execution   每次尝试写一行
   ↓
_finish_turn    结束 UPDATE，补 answer / attempts / elapsed_ms
```

如果不需要过程记录（`executions` 表），一次写入就够，不必拆。拆分的代价是 `run` 里多几处落库调用，收益是回放页面能看到"第一次写错表名、第二次改对"的自愈过程。

两个实现细节：

- `turn_id` 必须在 `try` 之前赋值，否则 `finally` 里 `UnboundLocalError`
- MySQL 下 `flush` 时自增 id 已回填，`refresh` 不是必需；只有要读 `created_at` 这类 `server_default` 列时才需要

### Q97：查到 0 行时，为什么要回喂重试而不是直接结束？

两种情况都被归因为 `condition_too_strict`，但含义不同：

| 情况 | 例子 | 正确行为 |
|---|---|---|
| 用户条件本身对，就是没数据 | 问"1 月的退款"，退款表有 500 条但 1 月确实没有 | 直接告诉用户"确实没有" |
| 模型把意图翻译窄了 | 问"最近的订单"，模型写成 `created_at = '2026-01-01'` | 放宽条件重新生成 |

当前实现选择**一律回喂重试**：

```python
if result_dict["row_count"] == 0:
    state.attribution = await self._attribute(state)
    yield empty_attributed(cause, detail, relaxed)
    feed_back = "上一次查询返回 0 行，条件可能太严，请根据用户原问题适当放宽后重新生成。"
    state.attempt += 1
    continue
```

理由：模型能看到用户原话，它判断"该放宽哪个条件"比机械去掉 WHERE 更准。三次用尽后推 `error`。

已知代价：

- 真没数据时也会重试 3 次，最后是 `error` 而不是"确实没有数据"
- 模型可能放宽过头，返回不相关的结果

改进方向（已实现，见 Q110）：按 `attribution["cause"]` 分支——`no_data` 直接 final，只有 `condition_too_strict` 才重试。

另外，`state.attribution` 和 `state.result` 必须在每轮生成前清空，否则第二轮成功时 `_explain` 会读到上一轮的归因，写出"共 2 条，但没有数据"这类矛盾回答。

### Q98：`GET /schema` 为什么先 `for` 分组，再写嵌套推导？

`load_docs` 返回的是"一行一个字段"的扁平列表，直接遍历会一表多行、表重复。所以先按 `table_name` 分组：

```python
schema_group_by_tablename = {}
for doc in docs:
    schema_group_by_tablename.setdefault(doc.table_name, []).append(doc)
```

- **append 的是 `doc` 对象，不是 `doc.column_name`**：返回里要 `dtype / column_comment / samples`，只存列名会丢信息，后续 `item.column_name` 也会 `AttributeError`。
- 外层推导遍历 `schema_group_by_tablename.items()`（表），内层遍历该表的 `columns`（字段）；外层不能再遍历 `docs`，否则同表按列数重复。
- 列表推导式的 `for` 前只能有一个元素表达式，`}` 闭合后不能紧跟另一个表达式（`}item for ...` 是语法错误）。
- `load_docs` 是同步读库，放 `asyncio.to_thread`，避免阻塞事件循环。
- 必须先过 `permission.filter_schema`：模型看不到的表，前端也不该看到，和问数链路保持同一口径。

该接口前端暂未调用，属于可选功能；没有单独测试文件，用假 docs 实测了正常分组与空列表两种输入。

### Q99：历史回放为什么复用 ResultTable，却不复用 ProcessTimeline？

`ProcessTimeline` 吃的是**实时事件流**拼出来的 `steps`（`running / done / error`、`sql`、`detail`），数据在 `App.vue` 的 `apply()` 里边收边构造。回放读的是 `executions` 表，字段是 `attempt / stage / status / sql_text / error_raw / error_type / row_count / elapsed_ms / empty_cause / relaxed`，和 `steps` 结构对不上。

强行复用需要在前端写一层"executions → steps"的转换，还会丢掉 `row_count`、`empty_cause` 这些回放时才关心的字段。所以回放页用独立的 `.exec-row` 渲染：

- `stage` 映射：`generate / guard / execute / attribute` → 生成 / 校验 / 执行 / 归因
- `status` 映射：`ok / blocked / error / empty` → 成功 / 拦截 / 失败 / 空结果
- `empty_cause` 用和问数页相同的 `CAUSE` 文案

其他取舍：

- 抽屉（`.drawer-mask`）而不是新路由：不打断当前对话，关掉就能继续提问。
- 三个请求遇到 401 统一 `emit('unauthorized')`，交给 `App.vue` 的 `onLogout()`，避免每个组件各自维护登出逻辑。
- 删除后若删的是当前打开会话，先清空右侧再重新拉列表，防止详情区显示已删除数据。
- MOCK 模式下三个函数直接返回空列表 / 空轮次 / 删除成功，保证 `?mock=1` 演示时抽屉可用。

### Q100：为什么要同时起 uvicorn 和 Vite？`npm run dev` 与 `npm run build` 差在哪？

后端和前端是两个独立进程，浏览器最终看到的页面来源不同：

| 指令 | 谁在干活 | 端口 | 作用 | 何时用 |
|---|---|---|---|---|
| `uvicorn app.main:app --app-dir src --reload` | Python Web 服务器 | 8000 | 提供 `/api/v1/**` 接口，本身不编译 `.vue` | 每次开发都要 |
| `npm run dev` | Vite 开发服务器 | 5174 | 现场编译 `frontend/src`，热更新，`/api` 代理到 8000 | 改前端页面时 |
| `npm run build` | Vite 打包 | — | 把源码压成静态文件输出到 `src/app/static` | 改完前端、想只开 8000 时 |
| `pytest tests -q` | pytest | — | 跑单元测试 | 改完后端后 |
| `python data\seed.py` | 造数脚本 | — | 重建数据库与演示数据 | 需要重置数据时 |

关键点：

- **uvicorn 不带页面**：`main.py` 只在 `src/app/static` 存在时才挂 `StaticFiles`，没有构建产物时访问 8000 只有接口。
- **Vite 的两种模式**：`dev` 是"边写边看"，不落盘、启动快、有热更新；`build` 是一次性生成成品，之后 FastAPI 直接从 `static` 发文件。
- **两种运行组合**：
  - 写前端：终端 1 uvicorn，终端 2 `npm run dev`，浏览器开 5174。
  - 只看效果 / 写后端：只开 uvicorn，先 `npm run build`，浏览器开 8000。
- 不在 FastAPI 里内嵌 Vite：开发时会失去热更新，且把前端构建工具耦合进后端进程，违背分层。
- `npm run dev` 和 `npm run build` 不是两个工具，都是 Vite，区别只在 `dev` / `build` 这个子命令。

### Q101：为什么合法的 `WITH ... AS (...)` 会被权限校验误拦？

现象：模型生成

```sql
WITH recent_users AS (SELECT id FROM users WHERE ...),
first_paid AS (...)
SELECT ... FROM recent_users ru LEFT JOIN first_paid fp ...
```

被 `check_sql_permission` 拦下，提示「用户无权查看表 recent_users AS ru」。

原因：sqlglot 会把 CTE 的**引用**也解析成 `exp.Table`。实测：

```
Table 节点: [('recent_users', ''), ('users', '')]
CTE 名字: ['recent_users']
```

`recent_users` 是 `WITH` 定义的临时结果集，不是真实表；但校验只比对 `ROLE_TABLES`，就把它当成了越权表。

修复：先收集所有 CTE 名，遍历表时跳过；CTE 内部引用的真实表（`users`、`orders`）仍在 AST 里，照常检查。

```python
cte_names = {cte.alias_or_name.lower() for cte in node.find_all(exp.CTE)}
for table in node.find_all(exp.Table):
    table_name = table.name.lower()
    if table_name in cte_names:
        continue
    if table_name not in tables:
        return {"ok": False, "reason": f"用户无权查看表{table_name}"}
```

同时把拒绝原因里的 `{table}` 改成 `{table_name}`，否则前端看到的是带别名的整段 `recent_users AS ru`，不好读。

测试补了两条：合法多 CTE 查询（analyst）放行；CTE 外壳下引用 guest 不可见的 `users` 仍然拒绝。测试数 238。

### Q102：seed 数据为什么要修「订单早于注册」？

现象：验证「近半年新增用户首单转化率」时发现，近半年用户里有 187 笔订单的 `pay_time` 早于该用户的 `registered_at`。

原因：`seed_business` 里用户注册时间和订单时间各自独立随机——用户注册可能在 `now - 10 天`，订单却随机到 `now - 100 天`，两者没有约束。

修复（`data/seed.py`）：

1. 用户循环记录 `registered_at` 列表，订单生成时取对应用户的注册时间
2. `window_start = max(注册时间, now - 180 天)`，`created_at` 只在 `[window_start, now]` 内随机
3. `pay_time = min(created + 1~120 分钟, now)`，不允许支付时间超过"现在"
4. 退款以该订单的 `pay_time`（未支付用 `created_at`）为锚点，`refund_time` 在其后 60 天内且不超过 now

重跑后校验：订单早于注册 0、支付早于注册 0、支付晚于现在 0、退款早于订单 0、退款晚于现在 0。

注意：`seed.py` 会 DROP 并重建两个库，会话历史和注册账号会被重置。重跑需要 MySQL root 密码（`MYSQL_ROOT_PASSWORD` 环境变量）。

### Q103：为什么输入「你好」也会去查表？怎么拦？

现象：用户输入「你好，你好」，链路照样召回 5 张表、生成 `SELECT ... FROM orders JOIN users ...`、执行并返回 100 行，最后模型还给这段数据编了段解释。

原因：`run()` 没有任何意图判断，从 `_recall` 直接开始。

修复：新增 `services/intent.py`，`run()` 在召回前先判 `relevant`，不相关就推 `final` 引导语并 `return`（不建会话、不写 Turn、不召回）。

判断分两层：

1. **规则**：纯问候 / 客套（`你好`、`hi`、`在吗`、`谢谢`，允许重复和尾随标点）以及纯标点 / 空白，直接判无关，**不调模型**
2. **LLM**：其余问题用一条短 prompt 让模型只回 `{"relevant": bool, "reason": "..."}`

几个取舍：

- **LLM 失败时放行**（`relevant=True`）：宁可让一次闲聊走完链路，也不能因为模型抖动把所有正常问数都拦掉。
- **复用 `final` 而不是新增事件**：`error` 是红色错误条，语气像故障；`final` 显示为正常回答。代价是前端 `apply()` 的 `final` 分支要补一句 `finish(turn, 'plan')`，否则"理解问题"步骤会一直停在 running。
- **意图不符不落库**：避免历史列表里堆满「你好」。因此这一步必须放在 `_persist_turn` / `_ensure_session` 之前。
- **成本**：正常问题会多一次 LLM 调用。规则能挡掉最常见的问候，只有真正的业务问题才付这次开销。

测试：`test_intent.py` 12 条（规则命中不调模型、LLM 分类、LLMError 放行、缺字段默认放行），`test_orchestrator.py` 加 1 条（不相关只推 final、不创建 Turn）。全量 251 条。

### Q104：为什么把前端改成三栏工作台？

原来的单栏布局 `max-width: 920px` 居中，两侧大面积留白，同时用户"不知道问什么"。

改成三栏：

| 位置 | 内容 | 作用 |
|---|---|---|
| 左栏 232px | `HistoryPanel`：历史会话、新对话、删除 | 会话切换常驻，不再藏在抽屉里 |
| 中栏 | 对话 / `TurnReplay` 回放 | 主工作区，两种视图互斥切换 |
| 右栏 300px | `SchemaPanel`：`/schema` 表字段 + 示例问题 | 告诉用户"能查什么、可以怎么问" |

几个取舍：

- **右栏用 `/schema`**：接口和问数链路共用 `permission.filter_schema`，这里看到的表和模型看到的一致，不会出现"界面能看、提问却无权"。
- **示例问题按主题分组**（订单与销售 / 用户 / 商品 / 退款），点击直接提问，解决"不知道问什么"。示例是前端常量，不占后端接口。
- **响应式**：`≤1180px` 隐藏右栏，`≤820px` 隐藏左栏并显示顶栏「历史」按钮，复用原来的 `SessionList` 抽屉。
- **中间两视图互斥**：`view = 'chat' | 'replay'`，回放不打断当前对话，返回后原对话还在。

### Q105：回放为什么能"继续此会话"？历史轮次为什么没有结果表格？

点击左栏会话 → 回放视图 → 「继续此会话」：

1. 前端把 `sessionId` 切成该会话 id，并写回 localStorage
2. `turns` 用回放数据转成聊天流，切回 `chat` 视图
3. 后续提问带原 `session_id`，`orchestrator._ensure_session` 发现会话已存在就复用，新 `Turn` 追加到同一会话

历史轮次转换：`Execution` → `ProcessTimeline` 的 step，映射关系 `stage → 标签`、`status → done/error`、`sql_text → sql`、`row_count/elapsed_ms → detail`。`answer / attempts / elapsed_ms` 直接复用。

**没有结果表格**：`Execution` 只存 SQL、错误、行数、耗时，没有存结果行。所以历史 `turn.result` 留空，并打上 `historical` 标记，界面上显示"历史轮次，仅还原过程与回答，未保存结果明细"。完整还原需要给 `Execution` 加结果 JSON 列，成本和存储都高，当前阶段不做。

其他：`running` 时禁止切换会话，避免正在流式输出的轮次被覆盖。

### Q106：为什么权限拒绝不能像语法错误一样回喂重试？

现象：guest 身份问「用户一的手机号是多少」：

1. 模型生成 `SELECT u.phone FROM users u WHERE u.id = 1`
2. 权限拦下「无权查看表 users」
3. 模型被回喂后改写成 `SELECT ... FROM orders WHERE user_id = 1`
4. `orders` 对 guest 可见，执行成功，返回 4 行订单
5. 最终回答变成一段订单解释，答非所问

数据没有泄露（`phone` 没执行），但**行为错了**：权限失败后重试，模型会换表、换语义来"绕过"拒绝。

根因：`_validate` 把 `guard`（危险语句 / 语法）和 `permission`（越权）合并成同一个失败结果，`run` 里统一回喂重写。语法问题重写能修，权限问题重写只会让模型降级成另一个问题。

修复：

- `_validate` 的返回值加 `kind`：`guard` / `permission`
- `run` 里分支处理：
  - `guard` 失败 → 原逻辑，回喂原因重写
  - `permission` 失败 → 推 `sql_validated(passed=false)` 后直接推 `final`：
    「当前角色无权查看相关数据：{reason}。请换一个问题，或联系管理员申请权限。」并 `return`
- 顺手修正 guard 失败的反馈文案（原来写的是"越权操作"，实际可能是语法 / 危险函数）

实测（guest 问手机号）：

```
事件序列: schema_recalled → sql_generated → sql_validated → final
回答: 当前角色无权查看相关数据：用户无权查看表users。请换一个问题，或联系管理员申请权限。
```

测试调整：

- 原「校验失败重试」用例改用 `SELECT SLEEP(5)`（危险函数，`kind=guard`），继续验证回喂重试
- 新增「guest 访问 users 直接终止」用例：只推一次 `sql_generated`，不执行 SQL
- 全量 252 条

### Q107：为什么把意图判断从二分类升级成五类路由？

现象：guest 问「我是哪一个用户」，被当成业务数据问题，查出最近一笔订单的 `user_id=57`，回答"你就是用户 57"。

这是二分类（问数据 / 不问数据）的局限：只判"是不是数据问题"，回答不了"属于哪类非数据问题"。继续加正则（补一个"我是谁"）不可持续：

- 长尾无穷：还有"你能干嘛""刚才那个数对吗""帮我画个图"
- 正则越加越宽，容易误伤正常问题
- 没有评测集，改完不知道整体是变好还是变坏

升级为五类路由：

| route | 含义 | 处理 |
|---|---|---|
| `data` | 问业务数据 | 进入召回 → 生成 → 校验 → 执行 |
| `meta` | 问能查哪些表 / 字段 / 口径 | `load_docs + filter_schema`，列出表与字段数 |
| `identity` | 问自己的账号 / 角色 / 权限 | 查 `app_users`，不碰业务库 |
| `chitchat` | 问候、感谢、闲聊 | 固定引导语 |
| `unclear` | 像问题但无法判断要什么数据 | 澄清 + 2–3 个建议问题 |

判断分两层：

1. **规则快速通道**：空输入 / 纯标点 / 问候 → `chitchat`；`我是谁 / 我的账号.* / 我的角色.* / whoami` → `identity`，都不调模型
2. **LLM few-shot**：一条短 prompt + 15 个示例（每类 3 个），输出 `{"route", "confidence", "reason"}`；`route` 不在白名单退回 `data`，`confidence` 非法退回 0.5

**LLM 失败按 `data` 放行**：路由误拦正常问数的代价，比漏拦一次闲聊大得多。

实测：

```
我是哪一个用户   → ['final'] 你的登录账号是 guest，角色是 guest……
你能查哪些表     → ['final'] 当前角色可以查看这些表：orders（7 个字段）、products（4 个字段）……
你好            → ['final'] 我是 DataPilot 问数助手……
昨天天气怎么样   → ['final'] 我不太确定你想问哪方面的数据。可以试试……
上个月各品类销售额 → schema_recalled → sql_generated → sql_validated → sql_executed → final
```

与 Q106 的分工：路由决定"要不要进链路"，权限决定"链路内能不能执行"。

后续（未实现）：

- **可回答性**：`retriever` 选表时返回 `relevant=false`，空表不再退化成全表，由 orchestrator 澄清
- **评测集**：`eval/questions.json` 按五类各 15–20 条，`run_eval.py` 输出混淆矩阵、误拦率、漏拦率，用数据证明改动有效

测试：`test_intent.py` 15 条（10 条规则 + LLM 分类 / 非法 route / 非法 confidence / 失败放行），`test_orchestrator.py` 新增 5 条路由分支。全量 260 条。

### Q108：路由判成 data，但数据里没有这类表怎么办？

路由只能判断"像不像数据问题"，判断不了"现有表能不能回答"。例如「昨天的气温是多少度」可能被路由成 `data`，但业务库里没有天气表。

给召回加"可回答性"信号：

1. `retriever` 的选表 prompt 多要一个字段：
   ```json
   {"tables": ["orders"], "relevant": true}
   ```
   模型认为现有表回答不了时返回 `{"tables": [], "relevant": false}`

2. `recall` 的空表处理分两种情况：
   - 模型**明确** `relevant=false` 且没有可用表 → 返回 `tables=[]`、`schema_text=""`
   - LLM 失败 / 没给 `relevant` / 只是返回空列表 → 仍退化为全部表
   - 差别就在于"模型明确说无关"才信，失败时保守放行，避免误杀正常问数

3. `orchestrator` 召回后判断：
   ```python
   if not state.tables:
       state.answer = NO_RELEVANT_TABLE_REPLY
       yield final; return
   ```
   此时还没生成 SQL，成本就是一次模型调用。

关于 `schema_text`：`build_schema_text(docs, [])` 原来会把空列表当成"全部表"，所以这里必须写成 `build_schema_text(...) if final_table else ""`，否则空表会拼出全库 schema。

实测：`昨天天气怎么样`、`昨天的气温是多少度`、`帮我分析一下股票行情` 都在路由层被拦成 `unclear`，直接澄清；召回层的兜底由单测覆盖（`test_recall_relevant_false_returns_empty`、`test_unanswerable_question_returns_clarification`）。

当前局限：路由和召回两处都可能拦，属于互补而不是重复——路由拦"明显不是数据问题"，召回拦"像数据问题但表里没有"。「有哪些商品」「商品是什么」这类问法已划入 `data`（查明细数据），`meta` 只用于问表名、字段、取值范围、口径；边界样本已加入评测集。

测试：retriever 新增 2 条、orchestrator 新增 1 条，全量 263 条。

### Q109：路由评测集为什么这么设计？100% 说明什么？

路由好不好不能靠"试几个问题感觉一下"，所以建一个可重复的评测集。

**数据集**（`eval/questions.json`，64 条）：

| route | 条数 | 例子 |
|---|---|---|
| data | 23 | "上个月各品类销售额"、"有哪些商品"、"商品是什么" |
| meta | 13 | "你能查哪些表"、"refund_status 有哪些取值"、"products 表有哪些字段" |
| identity | 8 | "我是谁"、"我的权限有哪些" |
| chitchat | 10 | "你好"、"讲个笑话" |
| unclear | 10 | "昨天天气怎么样"、"帮我写一首诗" |

字段只有 `question` 和 `route`，不依赖数据库，只依赖 `check_intent`。

**指标**（`eval/run_eval.py`）：

- 总体准确率
- **误拦率**：`data` 被判成非 data 的比例——最需要盯，误拦等于正常问数用不了
- **漏拦率**：非 data 被判成 data 的比例——会让无关问题进入链路，但后面还有召回兜底
- 每类召回 + 混淆矩阵
- 错误样本逐条列出

支持 `--limit N`（控制调用成本）、`--output`（保存 JSON 做前后对比）。

**边界样本**：`data` 包含"有哪些商品 / 商品是什么 / 订单里涉及哪些城市"这类查明细或枚举实际数据的问题；`meta` 仅限"表名、字段、字段含义、取值范围、表关系、口径"。两者最容易混，因此专门放进评测集。

**结果**：64/64，准确率 100%，误拦率 0%，漏拦率 0%。

**这个 100% 不等于生产可靠，要主动讲清楚局限：**

1. 样本是自建的 64 条，覆盖有限，真实用户问法更杂
2. 问候、身份、`whoami` 等由规则命中，不调 LLM，会拉高整体数字；但这正代表线上的快速通道，保留是合理的
3. 没有覆盖多轮、超长句、一句里混合多个意图
4. 下一步应该把线上 badcase 回流进 `questions.json`，再跑 `--output` 做前后对比，而不是继续加正则

面试时的用法：先说指标定义（尤其误拦率），再给混淆矩阵和 100% 的结果，最后主动说局限和下一步——比只报"准确率 100%"可信得多。

---

## 二十、近期演进（2026-12）

### Q110：空结果归因的三个分支怎么落地？

**背景**：Q97 记录了一个取舍——所有 0 行都回喂重试，真没数据也会重试 3 次，最后推 `error`。

**修复**（`src/app/agent/orchestrator.py` L256-273）：

| cause | 行为 |
|---|---|
| `no_data` | 直接推 `final`，回答「没有查到数据：该表没有数据」，不再重试 |
| `condition_too_strict` | 回喂「条件可能太严，请根据用户原问题适当放宽后重新生成」 |
| `other` | 回喂「诊断后仍无法确定原因，请检查过滤条件是否与问题一致」 |

三个实现细节：

1. `final` 的 `attempts` 用当前 `state.attempt`，不额外加 1；
2. attribute 的 Execution 必须在 `return` 之前写，否则 `no_data` 分支会漏掉归因记录；
3. `return` 仍会走 `finally`，`_finish_turn` 正常回填 `answer / attempts / elapsed_ms`。

**未完成**：`no_data` 的 `detail` 还是「该表没有数据」，没带表名；`test_orchestrator.py` 也没有专门覆盖 `no_data → final` 的用例。下一步把 detail 改成 `f"表 {table_name} 本身没有数据"` 并补测试。

### Q111：`executions.relaxed` 到底表示什么？

**背景**：`relaxed` 建表时就有（`data/init/02_meta_schema.sql` L55），但 `_persist_execution` 一直写死 `False`；SSE 事件却用 `bool(attribution["relaxed_sql"])`。

**问题**：`cause="other"` 时 `relaxed_sql` 也可能非空，事件会误报 `True`；而数据库里又永远 `False`。同一件事，实时时间线和回放页给出相反答案。

**统一后的口径**：

```python
relaxed = (attribution["cause"] == "condition_too_strict")
```

它表示「诊断发现去掉条件后有数据」，不是「系统真的执行了放宽后的 SQL」。当前链路并没有用 `relaxed_sql` 重查，真正放宽由模型下一轮重新生成。

**改动**：

- `orchestrator.py` 的事件和 `_persist_execution` 用同一个表达式；
- 前端 `App.vue` / `TurnReplay.vue` / `SessionList.vue` 的 `CAUSE` 键改成后端契约 `no_data / condition_too_strict / other`（原来写的是 `no_data_in_scope / filter_too_strict`，完全对不上）；
- 回放 badge 从「已放宽」改成「放宽后有数据」。

**兼容**：历史行保持 `0`。如需回填，只更新归因行：

```sql
UPDATE executions
SET relaxed = (empty_cause = 'condition_too_strict')
WHERE stage = 'attribute';
```

**边界**：如果以后真的自动执行 `relaxed_sql` 重查，这个字段应升级成「是否重查过」，语义会变。

### Q112：解释阶段为什么要注入业务表背景？

**现象**：问「users 表有几个用户，这个表是记录什么的」，模型回答「只统计了 id 数量，没有字段说明，看不出这张表记录什么」。SQL 本身没错，是解释阶段缺上下文。

**根因**：`explainer.explain` 只收到 `question / sql / result / attribution`，没有表注释；`SELECT COUNT(id)` 的结果只有一个数字，模型无法从事实里推断表用途。

**修复**（`src/app/services/explainer.py` L16-33）：在 `EXPLAIN_SYSTEM` 里静态写入 5 张业务表的用途、字段含义、枚举值和表关系，并加两条规则：

1. 用户问「这张表是什么 / 记录什么 / 有几个用户」时，必须结合表说明回答用途和统计口径；
2. 算退款率、转化率时要说明分子分母来自哪些表，事实里没有分母就不要编。

**代价**：这段是静态业务说明，和 `schema_docs` 是两套数据源，改表结构要手动同步；表变多时应改成把过滤后的 `schema_text` 传给 explainer。当前 5 张表，静态写死更简单。

### Q113：为什么把产品名从 SQLPilot 改成 DataPilot？

**范围**：只改用户可见的展示名——页面标题、登录页、主界面标题、闲聊引导语、路由/解释提示词、`Settings.app_name`、README/文档/面试稿。前端重新 `npm run build`，同步 `src/app/static`。

**不改**：数据库名 `sqlpilot_business / sqlpilot_meta`、账号 `sqlpilot_ro / sqlpilot_app`、`.env` 连接串、`auth.js` 的 localStorage key、包名和目录名。

**理由**：

- 改数据库名和账号要重跑 `seed.py`，会清空现有账号、会话和执行历史；
- 改 localStorage key 会让已登录用户直接掉线；
- 这些都是内部标识，不影响展示，没必要为改名付数据迁移成本。

### Q114：为什么做一个离线交互式面试题库？

**目标**：把项目复盘变成可重复的面试训练——抽题、作答、对照打分点自评、跳回源码。

**形态**：单文件 HTML + 两个本地 JS（题目数据、页面逻辑），没有 CDN、没有后端，双击即可用；进度写 localStorage。`面试题.md` 由同一份题目数据生成，避免网页和文档两套内容漂移。

**功能**：

- 按类别、难度、关键词筛选，随机抽题优先抽没自评过的；
- 作答自动保存，打分点可逐条勾选并计算覆盖率；
- 0–5 自评，侧栏显示已自评数、平均分和完成环；
- 每题带追问、加分项、扣分项、参考答案和代码定位；
- 「打开」用相对链接查看文件，「复制定位」得到 `绝对路径:行号`，粘到 PyCharm 的 Go to File。

**取舍**：纯本地、不做账号和后端；语音模拟时仍需把提示词和题目发给豆包，网页只负责文字训练和进度记录。
