<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { api } from '../api'

const key = ref('')
const configured = ref(false)
const busy = ref(false)
const error = ref('')
async function run(action: 'load' | 'save' | 'clear'): Promise<void> {
  if (busy.value || (action === 'save' && !key.value.trim())) return
  busy.value = true
  error.value = ''
  try {
    const result = action === 'save' ? await api.setFishKey(key.value.trim())
      : action === 'clear' ? await api.clearFishKey() : await api.getFishKey()
    configured.value = result.status === 'set'
    key.value = ''
  } catch {
    error.value = '操作失败，请检查引擎连接、鉴权或本机凭据库。'
  } finally {
    busy.value = false
  }
}
onMounted(() => void run('load'))
</script>

<template>
  <section class="fish-key-settings" data-field="fish_key">
    <div class="fish-key-head">
      <Icon icon="solar:key-square-linear" width="17" />
      <label for="tts-fish_key">Fish API Key</label>
      <span class="key-scope">本机凭据库 · 角色共用</span>
      <span v-if="!error" role="status" class="pill" :class="busy ? 'pill-mute' : configured ? 'pill-ok' : 'pill-warn'">
        {{ busy ? '处理中…' : configured ? '已设置' : '未设置' }}
      </span>
    </div>
    <div class="fish-key-form">
      <input
        id="tts-fish_key" v-model="key" type="password" autocomplete="off"
        :placeholder="configured ? '输入新密钥以更换' : '输入密钥'" :disabled="busy"
        @keydown.enter="!$event.isComposing && run('save')" />
      <button class="btn" :disabled="busy || !key.trim()" @click="run('save')">保存密钥</button>
      <button class="btn clear" :disabled="busy || !configured" @click="run('clear')">清除密钥</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.fish-key-settings {
  display: grid;
  gap: 10px;
  padding: 16px var(--gutter, 18px);
  border-top: 1px solid var(--border-soft);
  background: var(--card-head);
}
.fish-key-head, .fish-key-form { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.fish-key-head { font-size: 13px; font-weight: 600; }
.fish-key-head svg { color: var(--accent-ink); }
.key-scope { font-size: 11px; font-weight: 400; color: var(--muted); }
.pill { margin-left: auto; }
p { margin: 0; color: var(--err); font-size: 12px; }
input {
  flex: 1;
  min-width: 145px;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--input);
  color: var(--text);
  font: inherit;
  font-size: 13px;
}
input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.clear:not(:disabled) { color: var(--err); }
</style>
