<script setup lang="ts">
/**
 * 联网检索的**引擎侧生效状态**（S51）。
 *
 * 为什么必须有它：下面的配置卡显示的是**草稿**（改了没保存就是"未保存"），
 * 而聊天坞的联网按钮判断的是**引擎的真实状态**。两者不一致时，用户看到的是
 * "我明明把开关打开了，点按钮还说已关闭"（实测原话）。
 *
 * 这里把引擎的答案直接摆出来：总开关是否**真的**为 true、key 是否**真的**
 * 配上了、当前到底可不可用。一眼就能区分"没保存"与"真坏了"。
 */
import { onMounted, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { api, type SearchStatusView } from '../api'

const st = ref<SearchStatusView | null>(null)
const error = ref('')
const loading = ref(false)
let version = 0
const query = ref('DeepSeek 官方 API 文档')
const testing = ref(false)
const result = ref<Awaited<ReturnType<typeof api.testSearch>> | null>(null)
async function test(): Promise<void> {
  if (testing.value || !query.value.trim() || !st.value?.available) return
  testing.value = true
  result.value = null
  error.value = ''
  try { result.value = await api.testSearch(query.value) }
  catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { testing.value = false }
}
function openSource(url: string): void { void window.yuiro?.openExternal(url) }

async function refresh(): Promise<void> {
  const request = ++version
  loading.value = true
  error.value = ''
  try {
    const response = await api.getSearchStatus()
    if (request === version) st.value = response
  } catch (e) {
    if (request !== version) return
    st.value = null
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    if (request === version) loading.value = false
  }
}

onMounted(refresh)
defineExpose({ refresh })
</script>

<template>
  <section class="ss-card bubble" :class="{ ok: st?.available }">
    <div class="ss-head">
      <Icon icon="solar:global-linear" width="20" />
      <h3 class="ss-title">引擎状态</h3>
      <span v-if="st" role="status" class="pill" :class="st.available ? 'pill-ok' : 'pill-warn'">
        {{ st.available ? '联网可用' : '未生效' }}
      </span>
      <button class="btn ss-refresh" :disabled="loading" :aria-busy="loading" @click="refresh">
        <Icon icon="solar:refresh-linear" width="15" />刷新
      </button>
    </div>
    <div v-if="st" class="ss-rows">
      <span class="ss-row">总开关 <b>{{ st.enabled ? '已开启' : '已关闭' }}</b></span>
      <span class="ss-row">服务 <b>{{ st.provider }}</b></span>
      <span class="ss-row">web_search <b>{{ st.available ? '已注入' : '未注入' }}</b></span>
    </div>
    <p v-if="error" role="alert" class="ss-err">{{ error }}</p>
    <p v-else-if="st && !st.available" class="ss-hint">{{ st.hint || '请检查开关与搜索密钥。' }}</p>
    <div class="ss-test">
      <div class="ss-field">
        <input
          v-model="query"
          maxlength="128"
          :disabled="testing"
          aria-label="搜索测试关键词"
          aria-describedby="ss-privacy"
          @input.stop
          @keydown.enter="!$event.isComposing && test()" />
        <button class="btn" :disabled="testing || !st?.available || !query.trim()" @click="test">
          <Icon icon="solar:magnifier-linear" width="15" />{{ testing ? '搜索中…' : '测试搜索' }}
        </button>
      </div>
      <p id="ss-privacy" class="ss-hint">测试使用已保存的配置，查询词会发送给 DeepSeek。</p>
      <p v-if="result" role="status">{{ result.note || `返回 ${result.count ?? 0} 条来源` }}
        <span v-if="result.latency_ms != null" class="ss-hint"> · {{ result.latency_ms }} ms</span>
      </p>
      <article v-for="item in result?.results" :key="item.url">
        <button class="ss-source" :title="item.url" @click="openSource(item.url)">
          {{ item.title || item.url }} <Icon icon="solar:arrow-right-up-linear" width="14" />
        </button>
        <p class="ss-hint">{{ item.published_at }} {{ item.snippet }}</p>
      </article>
    </div>
  </section>
</template>

<style scoped>
.ss-card { display: grid; gap: 14px; font-size: 13px; }
.ss-head, .ss-field, .ss-row, .btn { display: flex; align-items: center; gap: 8px; }
.ss-head, .ss-field { flex-wrap: wrap; }
.ss-head > svg { color: var(--accent-ink); }
.ss-title { font: 650 16px var(--display); letter-spacing: .05em; margin: 0; }
.ss-refresh { margin-left: auto; }
.ss-rows {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 12px;
  background: var(--card-head);
  padding: 12px 16px;
  border-radius: var(--radius-md);
}
.ss-row { flex-wrap: wrap; gap: 6px; color: var(--muted); font-size: 12px; }
.ss-row b { font-weight: 550; color: var(--text); font-size: 13px; }
.ss-test { display: grid; gap: 8px; min-width: 0; }
.ss-field input {
  flex: 1;
  min-width: 0;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text);
  background: var(--input);
  font: inherit;
}
.ss-field input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
p { margin: 0; overflow-wrap: anywhere; }
.ss-hint { color: var(--text-soft); font-size: 12px; line-height: 1.6; }
.ss-err { color: var(--err); }
article { padding-top: 10px; border-top: 1px solid var(--border-soft); }
.ss-source {
  background: none;
  border: none;
  padding: 5px 0;
  font: inherit;
  color: var(--accent-ink);
  cursor: pointer;
  text-align: left;
  overflow-wrap: anywhere;
}
.ss-source:hover { text-decoration: underline; text-underline-offset: 3px; }
@media (prefers-reduced-motion: no-preference) {
  .ss-refresh[aria-busy=true] svg { animation: spin .8s linear infinite; }
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
