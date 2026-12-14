<template>
  <a class="brand" href="/" :title="label">
    <img class="brand-icon" src="/inspire.png?v=3" alt="" width="34" height="34" />
    <span>INSPIRE</span>
  </a>
</template>

<script setup>
defineProps({ label: { type: String, default: 'INSPIRE home' } })
</script>
