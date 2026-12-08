<script setup>
import { ref } from 'vue'

defineProps({
  role: { type: String, default: '' },
  tables: { type: Array, default: () => [] },
  error: { type: String, default: '' },
})

const emit = defineEmits(['ask'])

const expanded = ref({})

const EXAMPLES = [
  {
    group: '订单与销售',
    items: ['上个月各品类销售额是多少', '本月客单价最高的 5 个城市', '最近 30 天各品类退款率是多少'],
  },
  {
    group: '用户',
    items: ['近半年新增用户的首单转化率', '上个月下单超过 3 次但没有复购的用户有多少', '各城市注册用户数排名'],
  },
  {
    group: '商品',
    items: ['销量最高的 10 个商品', '各品类平均单价是多少'],
  },
  {
    group: '退款',
    items: ['退款原因分布', '退款率最高的品类'],
  },
]

function toggle(name) {
  expanded.value[name] = !expanded.value[name]
}
</script>

<template>
  <aside class="side-panel schema-panel">
    <div class="side-head">
      <span class="side-title">数据源</span>
      <span v-if="role" class="role-badge">{{ role }}</span>
    </div>

    <p v-if="error" class="side-error">{{ error }}</p>
    <p v-else-if="!tables.length" class="side-empty">暂无可见的表</p>

    <div v-else class="schema-tables">
      <div v-for="table in tables" :key="table.name" class="schema-table">
        <button class="schema-table-head" @click="toggle(table.name)">
          <span class="schema-table-name">{{ table.name }}</span>
          <span class="schema-table-count">{{ table.columns.length }} 字段</span>
        </button>
        <div v-if="expanded[table.name]" class="schema-cols">
          <div v-for="col in table.columns" :key="col.name" class="schema-col">
            <span class="schema-col-name">{{ col.name }}</span>
            <span class="schema-col-meta">{{ col.comment || col.dtype }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="example-groups">
      <section v-for="group in EXAMPLES" :key="group.group" class="example-group">
        <h4>{{ group.group }}</h4>
        <button
          v-for="item in group.items"
          :key="item"
          class="example-item"
          @click="emit('ask', item)"
        >
          {{ item }}
        </button>
      </section>
    </div>
  </aside>
</template>
