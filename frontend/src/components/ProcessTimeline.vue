<script setup>
defineProps({
  steps: { type: Array, required: true },
})
</script>

<template>
  <ol class="steps">
    <li v-for="(step, index) in steps" :key="index" class="step" :class="[step.status, { warn: step.warn }]">
      <span class="dot" aria-hidden="true"></span>
      <div class="step-body">
        <div class="step-line">
          <span class="step-label">{{ step.label }}</span>
          <span v-if="step.status === 'running'" class="tag running">进行中</span>
          <span v-else-if="step.status === 'error'" class="tag bad">失败</span>
          <span v-else-if="step.warn" class="tag warn">已放宽口径</span>
        </div>
        <p v-if="step.detail" class="step-detail">{{ step.detail }}</p>
        <pre v-if="step.sql" class="step-sql">{{ step.sql }}</pre>
      </div>
    </li>
  </ol>
</template>
