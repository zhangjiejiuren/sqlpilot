"""初始化演示库：建库建表 + 造数 + 元数据。

用法（需要 root 权限）：
    $env:MYSQL_ROOT_PASSWORD="你的root密码"
    .\\.venv\\Scripts\\python.exe data\\seed.py

可选参数：--host --port --user --password
"""

import argparse
import json
import os
import random
from datetime import datetime, timedelta
from pathlib import Path

import bcrypt
import pymysql

INIT_DIR = Path(__file__).resolve().parent / "init"

CITIES = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "西安", "南京", "重庆"]

CATEGORIES = {
    "家电": ["空气净化器", "电饭煲", "扫地机器人", "微波炉", "加湿器"],
    "数码": ["降噪耳机", "机械键盘", "移动电源", "显示器", "网络摄像头"],
    "图书": ["算法图解", "深入理解计算机系统", "SQL 必知必会", "流畅的 Python"],
    "家居": ["乳胶枕", "收纳箱", "香薰机", "床品四件套"],
    "服饰": ["连帽卫衣", "运动鞋", "双肩包", "牛仔裤"],
    "食品": ["坚果礼盒", "咖啡豆", "速溶麦片", "牛肉干"],
}

COLUMN_COMMENTS = {
    ("users", "id"): "用户 ID",
    ("users", "name"): "用户昵称",
    ("users", "city"): "所在城市",
    ("users", "phone"): "手机号（敏感字段）",
    ("users", "registered_at"): "注册时间",
    ("products", "id"): "商品 ID",
    ("products", "name"): "商品名称",
    ("products", "category"): "商品品类：家电/数码/图书/家居/服饰/食品",
    ("products", "price"): "商品标价",
    ("orders", "id"): "订单 ID",
    ("orders", "user_id"): "下单用户 ID，关联 users.id",
    ("orders", "pay_time"): "支付时间，未支付或已取消时为空",
    ("orders", "status"): "订单状态：paid/cancelled/unpaid/refunded",
    ("orders", "amount"): "订单金额",
    ("orders", "city"): "下单城市",
    ("orders", "created_at"): "下单创建时间",
    ("order_items", "id"): "订单明细 ID",
    ("order_items", "order_id"): "所属订单 ID，关联 orders.id",
    ("order_items", "product_id"): "商品 ID，关联 products.id",
    ("order_items", "quantity"): "购买数量",
    ("order_items", "unit_price"): "成交单价",
    ("refunds", "id"): "退款记录 ID",
    ("refunds", "order_item_id"): "订单明细 ID，关联 order_items.id",
    ("refunds", "refund_status"): "退款状态：refunded/pending/rejected",
    ("refunds", "refund_time"): "退款时间",
    ("refunds", "reason"): "退款原因",
}

DEMO_ACCOUNTS = [
    ("admin", "admin123", "admin"),
    ("analyst", "analyst123", "analyst"),
    ("guest", "guest123", "guest"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="初始化 DataPilot 演示数据库")
    parser.add_argument("--host", default=os.getenv("MYSQL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MYSQL_PORT", "3306")))
    parser.add_argument("--user", default=os.getenv("MYSQL_USER", "root"))
    parser.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", ""))
    return parser.parse_args()


def run_sql_file(conn, path: Path) -> None:
    raw = path.read_text(encoding="utf-8")
    lines = [line for line in raw.splitlines() if not line.strip().startswith("--")]
    with conn.cursor() as cur:
        for stmt in "\n".join(lines).split(";"):
            stmt = stmt.strip()
            if stmt:
                cur.execute(stmt)


def seed_business(conn, now: datetime) -> dict:
    random.seed(42)
    counts = {}
    with conn.cursor() as cur:
        cur.execute("USE sqlpilot_business")

        # 用户：注册时间分布在近一年，约 1/17 的用户没有订单（用于验证 LEFT JOIN）
        users = []
        registered_at = []
        for i in range(1, 201):
            registered = now - timedelta(days=random.randint(0, 365))
            registered_at.append(registered)
            users.append(
                (f"用户{i:03d}", random.choice(CITIES), f"138{random.randint(10000000, 99999999)}", registered)
            )
        cur.executemany(
            "INSERT INTO users(name, city, phone, registered_at) VALUES (%s, %s, %s, %s)", users
        )
        counts["users"] = len(users)

        # 商品
        products = []
        for category, names in CATEGORIES.items():
            for name in names:
                products.append((name, category, round(random.uniform(29, 1999), 2)))
        cur.executemany("INSERT INTO products(name, category, price) VALUES (%s, %s, %s)", products)
        cur.execute("SELECT id, price FROM products")
        price_map = {pid: float(price) for pid, price in cur.fetchall()}
        product_ids = list(price_map)
        counts["products"] = len(products)

        # 订单与明细：近 180 天，85% 已支付
        statuses = ["paid"] * 85 + ["cancelled"] * 7 + ["unpaid"] * 5 + ["refunded"] * 3
        orders, items = [], []
        order_id, item_id = 0, 0
        for user_id in range(1, len(users) + 1):
            if user_id % 17 == 0:
                continue
            # 下单时间必须晚于该用户注册时间，同时仍落在近 180 天窗口内
            window_start = max(registered_at[user_id - 1], now - timedelta(days=180))
            span_seconds = max(0, int((now - window_start).total_seconds()))
            for _ in range(random.randint(1, 8)):
                order_id += 1
                created = window_start + timedelta(seconds=random.randint(0, span_seconds))
                status = random.choice(statuses)
                amount = 0.0
                for pid in random.sample(product_ids, k=random.randint(1, 4)):
                    item_id += 1
                    qty = random.randint(1, 3)
                    amount += qty * price_map[pid]
                    items.append((item_id, order_id, pid, qty, price_map[pid]))
                pay_time = None
                if status in ("paid", "refunded"):
                    # 支付发生在下单后 1-120 分钟，但不能超过"现在"
                    pay_time = min(created + timedelta(minutes=random.randint(1, 120)), now)
                orders.append(
                    (order_id, user_id, pay_time, status, round(amount, 2), random.choice(CITIES), created)
                )

        cur.executemany(
            "INSERT INTO orders(id, user_id, pay_time, status, amount, city, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            orders,
        )
        cur.executemany(
            "INSERT INTO order_items(id, order_id, product_id, quantity, unit_price) "
            "VALUES (%s, %s, %s, %s, %s)",
            items,
        )
        counts["orders"], counts["order_items"] = len(orders), len(items)

        # 退款：约 8% 的明细，状态用英文枚举，方便演示“模型写成中文导致查不到”
        refunds = []
        # 订单 → 支付时间（未支付则退化为下单时间）；退款必须晚于这个锚点
        order_anchor = {order[0]: (order[2] or order[6]) for order in orders}
        for item in items:
            if random.random() < 0.08:
                status = random.choices(["refunded", "pending", "rejected"], weights=[70, 20, 10])[0]
                refund_time = None
                if status == "refunded":
                    anchor = order_anchor[item[1]]
                    # 退款落在订单之后 60 天内，且不超过"现在"
                    span_seconds = min(60 * 86400, max(0, int((now - anchor).total_seconds())))
                    refund_time = anchor + timedelta(seconds=random.randint(0, span_seconds))
                reason = random.choice(["七天无理由", "质量问题", "拍错了", "物流太慢"])
                refunds.append((item[0], status, refund_time, reason))
        cur.executemany(
            "INSERT INTO refunds(order_item_id, refund_status, refund_time, reason) "
            "VALUES (%s, %s, %s, %s)",
            refunds,
        )
        counts["refunds"] = len(refunds)
    return counts


def seed_meta(conn, now: datetime) -> dict:
    counts = {}
    with conn.cursor() as cur:
        cur.execute("USE sqlpilot_meta")

        # 演示账号
        accounts = [
            (name, bcrypt.hashpw(pwd.encode(), bcrypt.gensalt()).decode(), role)
            for name, pwd, role in DEMO_ACCOUNTS
        ]
        cur.executemany(
            "INSERT INTO app_users(username, password_hash, role) VALUES (%s, %s, %s)", accounts
        )
        counts["app_users"] = len(accounts)

        # 从 information_schema 抽取表结构，带中文注释和样例值
        cur.execute(
            "SELECT table_name, column_name, data_type "
            "FROM information_schema.columns "
            "WHERE table_schema = 'sqlpilot_business' "
            "ORDER BY table_name, ordinal_position"
        )
        columns = cur.fetchall()

        docs = []
        for table, column, dtype in columns:
            samples = []
            try:
                cur.execute(
                    f"SELECT DISTINCT `{column}` FROM sqlpilot_business.`{table}` "
                    f"WHERE `{column}` IS NOT NULL LIMIT 5"
                )
                samples = [str(row[0])[:40] for row in cur.fetchall()]
            except pymysql.MySQLError:
                samples = []
            docs.append(
                (
                    table,
                    column,
                    dtype,
                    COLUMN_COMMENTS.get((table, column), ""),
                    json.dumps(samples, ensure_ascii=False),
                )
            )
        cur.executemany(
            "INSERT INTO schema_docs(table_name, column_name, dtype, column_comment, samples) "
            "VALUES (%s, %s, %s, %s, %s)",
            docs,
        )
        counts["schema_docs"] = len(docs)
    return counts


def main() -> None:
    args = parse_args()
    print(f"连接 MySQL {args.user}@{args.host}:{args.port}")
    conn = pymysql.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        for name in ("00_databases.sql", "01_business_schema.sql", "02_meta_schema.sql"):
            print(f"执行 {name}")
            run_sql_file(conn, INIT_DIR / name)

        now = datetime.now().replace(microsecond=0)
        business = seed_business(conn, now)
        meta = seed_meta(conn, now)

        print("\n业务库：")
        for key, value in business.items():
            print(f"  {key:12} {value}")
        print("元数据库：")
        for key, value in meta.items():
            print(f"  {key:12} {value}")
        print("\n演示账号：admin/admin123  analyst/analyst123  guest/guest123")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
