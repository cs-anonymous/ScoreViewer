<script setup>
defineProps({ language: { type: String, required: true } })
defineEmits(['change'])
</script>

<template>
  <button v-if="language === 'zh'" class="home-language" type="button" lang="en" @click="$emit('change', 'en')">English</button>
  <button v-else class="home-language" type="button" lang="zh-CN" @click="$emit('change', 'zh')">中文</button>
</template>

<style scoped>
.home-language {
  min-height: 32px;
  padding: .25rem .6rem;
  border: 1px solid var(--rule, var(--line));
  border-radius: 6px;
  background: transparent;
  color: var(--soft, var(--muted));
  font-size: .81rem;
  font-weight: 650;
}
.home-language:hover { color: var(--accent); }
</style>
