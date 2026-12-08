<script setup>
defineProps({
  result: { type: Object, required: true },
})
</script>

<template>
  <section class="result">
    <header class="result-head">
      <span>{{ result.columns.length }} 列 · {{ result.rows.length }} 行</span>
      <span v-if="result.truncated">结果已截断</span>
    </header>

    <p v-if="!result.rows.length" class="result-empty">查询成功，但没有返回任何行</p>

    <div v-else class="result-scroll">
      <table>
        <thead>
          <tr>
            <th v-for="col in result.columns" :key="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, rowIndex) in result.rows" :key="rowIndex">
            <td v-for="(cell, cellIndex) in row" :key="cellIndex">{{ cell }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
