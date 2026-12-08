// 演示模式：模拟后端 SSE 事件流，用于后端未就绪时联调页面。
// 接好后端后可直接删除本文件，并去掉 api.js 里的 mock 分支。

import { getCachedUser, setCachedUser } from './auth'

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

const REPAIR_SCRIPT = [
  { event: 'schema_recalled', tables: ['users', 'orders'], columns: 14 },
  {
    event: 'sql_generated',
    attempt: 1,
    sql: `SELECT COUNT(*) AS user_cnt
FROM orders o
JOIN users u ON u.id = o.user_id
WHERE o.created_at >= '2025-11-01'
  AND o.created_at < '2025-12-01'
GROUP BY o.user_id
HAVING COUNT(o.id) > 3`,
  },
  { event: 'sql_validated', attempt: 1, passed: true, limit_applied: false },
  { event: 'sql_failed', attempt: 1, error_raw: "Unknown column 'o.created_at' in 'where clause'" },
  {
    event: 'sql_generated',
    attempt: 2,
    sql: `SELECT o.user_id, COUNT(*) AS order_cnt
FROM orders o
WHERE o.pay_time >= '2025-11-01'
  AND o.pay_time < '2025-12-01'
  AND o.status = 'paid'
GROUP BY o.user_id
HAVING COUNT(*) > 3
ORDER BY order_cnt DESC
LIMIT 200`,
  },
  { event: 'sql_validated', attempt: 2, passed: true, limit_applied: false },
  {
    event: 'sql_executed',
    attempt: 2,
    columns: ['user_id', 'order_cnt'],
    rows: [
      [10023, 4],
      [10088, 5],
      [10102, 4],
    ],
    elapsed_ms: 38,
  },
  {
    event: 'final',
    answer:
      '上个月（2025-11-01 至 2025-11-30）有 3 位用户下单超过 3 次，且在此之后没有新的复购订单。口径：只统计 status = paid 的订单，按 pay_time 归属月份；复购指该用户在统计区间之后仍有支付订单。',
    attempts: 2,
    elapsed_ms: 1640,
  },
]

const EMPTY_SCRIPT = [
  { event: 'schema_recalled', tables: ['products', 'order_items', 'refunds'], columns: 11 },
  {
    event: 'sql_generated',
    attempt: 1,
    sql: `SELECT p.category, ROUND(SUM(CASE WHEN r.id IS NOT NULL THEN 1 ELSE 0 END) / COUNT(*), 4) AS refund_rate
FROM order_items oi
JOIN products p ON p.id = oi.product_id
LEFT JOIN refunds r ON r.order_item_id = oi.id AND r.refund_status = '已退款'
GROUP BY p.category
HAVING refund_rate = 0`,
  },
  { event: 'sql_validated', attempt: 1, passed: true, limit_applied: false },
  {
    event: 'sql_executed',
    attempt: 1,
    columns: ['category', 'refund_rate'],
    rows: [],
    elapsed_ms: 51,
  },
  {
    event: 'empty_attributed',
    cause: 'condition_too_strict',
    detail: "refund_status = '已退款' 命中 0 行，该列实际取值为 refunded / pending / rejected",
    relaxed: true,
  },
  {
    event: 'sql_generated',
    attempt: 2,
    sql: `SELECT p.category, ROUND(SUM(CASE WHEN r.id IS NOT NULL THEN 1 ELSE 0 END) / COUNT(*), 4) AS refund_rate
FROM order_items oi
JOIN products p ON p.id = oi.product_id
LEFT JOIN refunds r ON r.order_item_id = oi.id AND r.refund_status = 'refunded'
GROUP BY p.category
HAVING refund_rate = 0`,
  },
  { event: 'sql_validated', attempt: 2, passed: true, limit_applied: false },
  {
    event: 'sql_executed',
    attempt: 2,
    columns: ['category', 'refund_rate'],
    rows: [
      ['图书', 0],
      ['家居', 0],
    ],
    elapsed_ms: 44,
  },
  {
    event: 'final',
    answer:
      '按原条件（refund_status = 已退款）查不到数据：该字段实际存储的是英文枚举值。改用 refunded 后，最近 30 天内退款率为 0 的品类是「图书」和「家居」。这是放宽/修正口径后的结果，原条件本身无数据。',
    attempts: 2,
    elapsed_ms: 2210,
  },
]

export async function* mockStream({ question }) {
  const script = /退款|为空/.test(question) ? EMPTY_SCRIPT : REPAIR_SCRIPT
  for (const evt of script) {
    await sleep(360 + Math.random() * 420)
    yield evt
  }
}

/** 演示模式下的登录：不请求后端，任何用户名都能进 */
export async function mockLogin(username) {
  await sleep(420)
  const user = { id: 1, username, role: 'analyst' }
  setCachedUser(user)
  return { access_token: 'mock-token', token_type: 'bearer', user }
}

/** 演示模式下的身份恢复：读上次 mockLogin 存下的用户 */
export async function mockMe() {
  await sleep(200)
  const user = getCachedUser()
  if (!user) throw new Error('未登录')
  return user
}

/** 演示模式下的数据源概览 */
export async function mockSchema() {
  const user = getCachedUser()
  return {
    role: user?.role || 'analyst',
    tables: [
      {
        name: 'orders',
        columns: [
          { name: 'id', dtype: 'bigint', comment: '订单 ID' },
          { name: 'user_id', dtype: 'bigint', comment: '下单用户 ID' },
          { name: 'status', dtype: 'varchar', comment: '订单状态' },
          { name: 'amount', dtype: 'decimal', comment: '订单金额' },
          { name: 'pay_time', dtype: 'datetime', comment: '支付时间' },
        ],
      },
      {
        name: 'users',
        columns: [
          { name: 'id', dtype: 'bigint', comment: '用户 ID' },
          { name: 'name', dtype: 'varchar', comment: '用户昵称' },
          { name: 'city', dtype: 'varchar', comment: '所在城市' },
          { name: 'registered_at', dtype: 'datetime', comment: '注册时间' },
        ],
      },
      {
        name: 'products',
        columns: [
          { name: 'id', dtype: 'bigint', comment: '商品 ID' },
          { name: 'name', dtype: 'varchar', comment: '商品名称' },
          { name: 'category', dtype: 'varchar', comment: '商品品类' },
          { name: 'price', dtype: 'decimal', comment: '商品标价' },
        ],
      },
      {
        name: 'refunds',
        columns: [
          { name: 'id', dtype: 'bigint', comment: '退款记录 ID' },
          { name: 'order_item_id', dtype: 'bigint', comment: '订单明细 ID' },
          { name: 'refund_status', dtype: 'varchar', comment: '退款状态' },
          { name: 'reason', dtype: 'varchar', comment: '退款原因' },
        ],
      },
    ],
  }
}
