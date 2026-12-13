<script setup lang="ts">
/**
 * S31：人格基线面板（PB0）—— 跑一遍固定场景，得到可对比的人格通过率。
 *
 * 对应引擎 API：GET /api/eval/personality/scenarios、POST /api/eval/personality。
 * 报告带 model + prompt_hash：换模型/改 Prompt 后，两份报告可直接比。
 * 默认离线自检只验证评测流程，勾选「调用模型」会逐场景请求 LLM。
 */
import { onMounted, ref } from 'vue'
import { api, type EvalReport, type EvalScenarios } from '../api'

const meta = ref<EvalScenarios | null>(null)
const report = ref<EvalReport | null>(null)
const loading = ref(false)
const error = ref('')
const live = ref(false)
const reportLive = ref(false)
const limit = ref(0)

async function loadScenarios(): Promise<void> {
  try {
    meta.value = await api.getEvalScenarios()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
}

async function run(): Promise<void> {
  loading.value = true
  error.value = ''
  report.value = null
  reportLive.value = live.value
  try {
    report.value = await api.runEval(limit.value, reportLive.value)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

function pct(v: number): string {
  return `${Math.round(v * 100)}%`
}

onMounted(loadScenarios)
</script>

<template>
  <div class="baseline-panel">
    <div v-if="error" class="alert alert-err" role="alert">{{ error }}</div>

    <div class="bubble bl-head">
      <div class="bl-heading">
        <h3><b>{{ meta?.total ?? '—' }}</b> 个固定场景</h3>
        <div v-if="meta" class="bl-cats">
          <span v-for="(n, cat) in meta.by_category" :key="cat" class="bl-cat">
            {{ cat }} <b>{{ n }}</b>
          </span>
        </div>
      </div>
      <div class="bl-actions">
        <label class="bl-limit">
          数量
          <input v-model.number="limit" type="number" min="0" max="99" class="bl-input" :disabled="loading" />
          <small>0 为全部</small>
        </label>
        <label class="bl-check">
          <input v-model="live" type="checkbox" :disabled="loading" />
          调用模型
        </label>
        <button class="btn btn-primary" :disabled="loading" @click="run">
          {{ loading ? '评测中…' : live ? '开始评测' : '离线自检' }}
        </button>
      </div>
      <p class="hint" :class="{ billable: live }" role="status">
        {{ live ? '逐条调用模型，可能产生费用。' : '离线仅检查流程。' }}默认跳过工具场景。
      </p>
    </div>

    <div v-if="report && report.status === 'warn'" class="alert alert-err" role="alert">{{ report.detail }}</div>

    <template v-if="report && report.status === 'ok'">
      <div class="bubble bl-report">
        <div class="bl-report-head">
          <div>
            <h3>{{ reportLive ? '模型评测' : '流程自检 · 离线回声' }}</h3>
            <span class="bl-rate">{{ pct(report.pass_rate) }}</span>
            <span class="bl-rate-sub">{{ report.passed }}/{{ report.total }} 通过</span>
          </div>
          <div class="bl-meta">
            <span>模型　{{ report.model || '—' }}</span>
            <span>提示词指纹　{{ report.prompt_hash || '—' }}</span>
          </div>
        </div>
        <div class="bl-bycat">
          <div v-for="(s, cat) in report.by_category" :key="cat" class="bl-bycat-row">
            <span class="bl-bycat-name">{{ cat }}</span>
            <span class="bl-bycat-bar">
              <i :style="{ width: pct(s.pass_rate) }"></i>
            </span>
            <span class="bl-bycat-num">{{ s.passed }}/{{ s.total }}</span>
          </div>
        </div>
      </div>

      <div v-if="report.failures.length" class="task-group">
        <h3 class="section-h">未通过（{{ report.failures.length }}）</h3>
        <div v-for="f in report.failures" :key="f.id" class="bubble bl-fail">
          <div class="bl-fail-head">
            <span class="bl-fail-id">{{ f.id }}</span>
            <span class="bl-fail-cat">{{ f.category }}</span>
          </div>
          <p class="bl-fail-input">用户：{{ f.input }}</p>
          <p class="bl-fail-reply">她：{{ f.reply || '（空）' }}</p>
          <ul class="bl-fail-reasons">
            <li v-for="(r, i) in f.reasons" :key="i">{{ r }}</li>
          </ul>
        </div>
      </div>
      <p v-else-if="report.total && report.passed === report.total" class="bl-allpass">全部通过</p>
    </template>
  </div>
</template>

<style scoped>
.baseline-panel {
  container: baseline / inline-size;
  display: grid; gap: 14px; min-width: 0; overflow-wrap: anywhere;
}
.bl-head { display: grid; gap: 12px; }
.bl-heading, .bl-actions { display: flex; align-items: center; gap: 12px 18px; flex-wrap: wrap; }
h3 { font-size: 14px; margin: 0; font-weight: 600; }
.bl-heading h3 b, .bl-rate {
  font: 600 32px/1.2 var(--display, serif);
  color: var(--accent-ink, var(--accent));
  margin-right: 6px; vertical-align: middle;
}
.bl-actions { padding-top: 14px; border-top: 1px solid var(--border-soft); }
.bl-actions .btn { margin-left: auto; }
.bl-head .hint { margin: 0; }
.bl-head .billable { color: var(--warn); }
.bl-limit, .bl-check { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text-soft); }
.bl-check { cursor: pointer; }
.bl-limit small { color: var(--muted); font-size: 12px; }
.bl-input {
  width: 60px; padding: 6px 8px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--input); color: var(--text);
  font-size: 13px; font-family: inherit;
}
.bl-cats { display: flex; flex-wrap: wrap; gap: 6px; }
.bl-cat {
  font-size: 12px; color: var(--text-soft);
  padding: 3px 9px; border-radius: 999px; background: var(--card-head);
}
.bl-cat b { color: var(--accent-ink, var(--accent)); margin-left: 4px; }
.bl-report-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.bl-rate-sub { font-size: 12.5px; color: var(--muted); }
.bl-meta { min-width: 0; max-width: 56%; display: grid; gap: 4px; font-size: 12px; color: var(--muted); text-align: right; }
.bl-bycat { margin-top: 14px; display: flex; flex-direction: column; gap: 7px; }
.bl-bycat-row { display: grid; grid-template-columns: 90px 1fr 52px; align-items: center; gap: 10px; font-size: 12px; }
.bl-bycat-name { color: var(--text-soft); }
.bl-bycat-bar { height: 7px; border-radius: 999px; background: var(--card-head); overflow: hidden; }
.bl-bycat-bar i { display: block; height: 100%; background: var(--accent); transform-origin: left; }
.bl-bycat-num { text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }
.section-h { margin-bottom: 10px; }
.bl-fail { margin-bottom: 12px; display: flex; flex-direction: column; gap: 5px; }
.bl-fail-head { display: flex; align-items: center; gap: 10px; }
.bl-fail-id { font-weight: 600; font-size: 13px; }
.bl-fail-cat { font-size: 11px; color: var(--muted); }
.bl-fail-input { margin: 0; font-size: 12.5px; color: var(--text-soft); }
.bl-fail-reply { margin: 0; font-size: 12.5px; color: var(--text); }
.bl-fail-reasons { margin: 2px 0 0; padding-left: 20px; font-size: 12px; color: var(--warn); line-height: 1.6; }
.bl-allpass { margin: 0; font-size: 13px; color: var(--ok); }
@container baseline (width < 470px) {
  .bl-actions .btn { width: 100%; }
  .bl-report-head { flex-direction: column; align-items: flex-start; }
  .bl-meta { max-width: 100%; text-align: left; }
}
@media (prefers-reduced-motion: no-preference) {
  .bl-bycat-bar i { animation: reveal-score .48s var(--ease, ease-out); }
}
@keyframes reveal-score { from { transform: scaleX(0); } }
</style>
