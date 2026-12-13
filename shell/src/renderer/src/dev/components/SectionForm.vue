<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { useConfigStore } from '../stores/config'
import { api } from '../api'
import FishKeySettings from './FishKeySettings.vue'
import ConsoleMark from './ConsoleMark.vue'
import { consoleRole } from '../consoleTheme'
import type { FieldMeta, FieldValue } from '@shared'
import {
  SECTION_CATALOG,
  essentialSummary,
  resolveVisibleFields,
  summaryOfFields,
} from '../configCatalog'

const props = defineProps<{
  section: string
  /**
   * 只渲染这些字段（顺序即显示顺序）。
   * 用于把某个配置段里的个别字段分发到更贴切的页面，
   * 例如把 persona 的「音色」放到「声音」页、「记忆主体」放到「记忆」页。
   */
  only?: string[]
  /** 覆盖卡片标题 / 说明（不传则用目录里的） */
  title?: string
  subtitle?: string
}>()

const emit = defineEmits<{ 'search-updated': [] }>()
const store = useConfigStore()

const sectionIcons: Record<string, string> = {
  llm: 'cpu-bolt', language: 'translation', tts: 'music-note-slider',
  asr: 'microphone-3', vad: 'soundwave', memory: 'history-3', persona: 'user-heart',
  search: 'global', diary: 'notebook', proactive: 'bell', presence: 'chat-round-dots',
  capability: 'shield-check', systemd: 'server-square', transaction: 'archive-check',
  server: 'lock-keyhole', observability: 'document-text', context: 'tuning-2',
}
// 展示名与协议值分离。引擎新增选项时直接显示原值，仍可选择保存。
const options: Record<string, Record<string, string>> = {
  provider: {
    openai: 'OpenAI', deepseek: 'DeepSeek', qwen: '通义千问', ollama: 'Ollama',
    anthropic: 'Anthropic', fish: 'Fish Audio', 'edge-tts': 'Edge TTS', cosyvoice: 'CosyVoice',
    gptsovits: 'GPT-SoVITS', siliconflow: 'SiliconFlow',
  },
  language: { zh: '中文', ja: '日语', en: '英语', auto: '自动' },
  translate_mode: { sentence: '逐句', full: '整段' },
  approval_mode: { auto: '自动审批', manual: '手动审批' },
  profile: { read_only: '只读 · read_only', privacy: '隐私 · privacy', normal: '普通 · normal', trusted: '信任 · trusted' },
  fish_latency: { normal: '标准', balanced: '均衡', low: '低延迟' },
}
function optionLabel(key: string, value: string): string {
  return options[key.endsWith('_language') ? 'language' : key]?.[value] ?? value
}
const shared = computed(() => store.character?.role_sections?.includes(props.section) === false)
const restart = computed(() => props.section === 'server' || props.only?.includes('memory_subject'))

const meta = computed<Record<string, FieldMeta>>(() => store.schema[props.section] ?? {})
const remote = computed<Record<string, FieldValue>>(() => store.sections[props.section] ?? {})
const allKeys = computed(() => Object.keys(meta.value))

const cat = computed(() => SECTION_CATALOG[props.section])
const cardTitle = computed(() => props.title ?? cat.value?.title ?? props.section)
const cardSubtitle = computed(() => props.subtitle ?? cat.value?.subtitle ?? '')

/** 是否处于「只取个别字段」模式。 */
const partial = computed(() => !!props.only?.length)

/** LLM 提供商预设：切换 provider 时自动填充默认 base_url/model，省去手填。 */
const LLM_PRESETS: Record<string, { base_url: string; model: string }> = {
  openai: { base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
  deepseek: { base_url: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
  ollama: { base_url: 'http://localhost:11434/v1', model: 'qwen2.5:7b' },
  qwen: { base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
}

const draft = reactive<Record<string, FieldValue>>({})
const dirty = ref(false)
const applying = ref(false)
const applyError = ref('')
const saved = ref(false)
// 默认展开：因为只显示 2~3 个关键字段，展开反而更「开箱即用」
const collapsed = ref(false)
const showAdvanced = ref(false)

function syncDraft(): void {
  for (const k of Object.keys(draft)) delete draft[k]
  for (const [k, v] of Object.entries(remote.value)) {
    const m = meta.value[k]
    draft[k] = m?.type === 'string_list' && Array.isArray(v) ? v.join(' ') : v
  }
  dirty.value = false
  saved.value = false
}

// 保存任意一张卡会替换整份 sections。同步检查 saving，保留其它卡尚未提交的编辑。
watch([remote, meta], () => {
  if (dirty.value && !applying.value && (store.saving || store.hasDraftChanges)) return
  syncDraft()
}, { immediate: true, deep: true, flush: 'sync' })
watch(() => store.saving, (saving) => {
  if (!saving && dirty.value) store.hasDraftChanges = true
})

/** 当前应显示的字段（关键项 + 命中的条件项，高级项按需展开）。 */
const visibleKeys = computed(() => {
  if (props.only?.length) {
    // 只取指定字段：按 only 的顺序，忽略目录分级与「高级」开关
    const known = new Set(allKeys.value)
    return props.only.filter((k) => known.has(k))
  }
  return resolveVisibleFields(props.section, allKeys.value, draft, showAdvanced.value)
})
// 只算当前服务商实际可以展开的高级字段，避免把其它服务商的参数算进去。
const hiddenCount = computed(() => partial.value ? 0 :
  resolveVisibleFields(props.section, allKeys.value, draft, true).length
    - resolveVisibleFields(props.section, allKeys.value, draft, false).length,
)
const openHint = ref('')

/** 设置搜索可展开当前卡片的高级项，不改变服务商和本地草稿。 */
function reveal(key: string): void {
  collapsed.value = false
  if (key && key !== 'api_key' && key !== 'fish_key' && !visibleKeys.value.includes(key)) {
    showAdvanced.value = true
  }
}
defineExpose({ reveal })

/** 收起时在标题右侧露出的关键值摘要，不展开也能确认配置。 */
const summary = computed(() =>
  partial.value
    ? summaryOfFields(props.only ?? [], meta.value, draft)
    : essentialSummary(props.section, meta.value, draft),
)

/** API Key 块只属于完整的 LLM 卡片，别跟着字段级拆分跑到别处 */
const isLlm = computed(() => props.section === 'llm' && !partial.value)

const isSearchKey = computed(() => props.section === 'search' && !partial.value)

// 切换 LLM 提供商时，若 base_url/model 为空或仍是 openai 默认值则自动填充预设
watch(
  () => (isLlm.value ? String(draft.provider ?? '') : ''),
  (provider, prev) => {
    if (!provider || provider === prev) return
    const preset = LLM_PRESETS[provider]
    if (!preset) return
    const openaiDefault = LLM_PRESETS.openai
    let changed = false
    const fill = (k: 'base_url' | 'model') => {
      const v = draft[k]
      if (typeof v !== 'string') return
      if (v !== '' && v !== openaiDefault[k]) return
      if (v === preset[k]) return
      draft[k] = preset[k]
      changed = true
    }
    fill('base_url')
    fill('model')
    if (changed) markDirty()
  },
)

// ── S54：文件路径字段 → 系统选择框 ─────────────────────────────────────────
/** 正在选择文件的字段 key（避免重复点、也给按钮一个 busy 态）。 */
const picking = ref('')
onBeforeUnmount(() => { picking.value = '' })

/**
 * 为「文件路径」字段调起系统文件框（TTS 参考音频 / 参考转写）。
 *
 * 这些字段此前是纯文本框，用户得手敲绝对路径（还得记斜杠方向），实测极易填错；
 * 现在点一下就能选，路径天然正确。手填仍然可用（选择失败不影响已有值）。
 */
async function pickFile(key: string): Promise<void> {
  const field = meta.value[key]
  const kind = field?.file ?? 'audio'
  picking.value = key
  try {
    const res = await window.yuiro?.pickFiles({
      kind,
      multiple: false,
      title: `选择${field?.label ?? '文件'}`,
    })
    if (picking.value === key && res && !res.canceled && res.paths.length) {
      draft[key] = res.paths[0]
      markDirty()
    }
  } catch {
    // 系统对话框异常（极少见）：保留原值，让用户继续手填
  } finally {
    picking.value = ''
  }
}

function markDirty(): void {
  dirty.value = true
  store.hasDraftChanges = true
  saved.value = false
}

function buildPatch(): Record<string, unknown> {
  const patch: Record<string, unknown> = {}
  for (const [k, m] of Object.entries(meta.value)) {
    if (partial.value && !props.only?.includes(k)) continue
    const v = draft[k]
    if (m.type === 'int') patch[k] = Math.round(Number(v) || 0)
    else if (m.type === 'float') patch[k] = Number(v) || 0
    else if (m.type === 'bool') patch[k] = Boolean(v)
    else if (m.type === 'string_list') patch[k] = String(v ?? '').split(/\s+/).filter(Boolean)
    else patch[k] = String(v ?? '')
  }
  return patch
}

async function apply(): Promise<void> {
  applying.value = true
  applyError.value = ''
  try {
    await store.applySection(props.section, buildPatch())
    if (isSearchKey.value) emit('search-updated')
    saved.value = true
    setTimeout(() => { saved.value = false }, 2000)
  } catch (e) {
    applyError.value = e instanceof Error ? e.message : String(e)
  } finally {
    applying.value = false
  }
}

// —— LLM API key 设置（只写，绝不显示已保存的明文）——
const keyInput = ref('')
const keyStatus = ref<'set' | 'unset' | 'failed' | null>(null)
const keySaving = ref(false)
const keyError = ref('')

async function refreshKeyStatus(): Promise<void> {
  if (!isLlm.value && !isSearchKey.value) return
  try {
    keyStatus.value = isLlm.value
      ? (await api.getLlmKey()).status
      : (await api.getSearchKey()).status
    keyError.value = ''
  } catch (e) {
    keyError.value = e instanceof Error ? e.message : String(e)
    // S54：失败也要给出**结论**。此前只写 keyError，徽标停在「读取中…」——
    // 用户看到的是"一直在读"而不是"读取失败"，无从判断是引擎没连上还是鉴权被拒。
    keyStatus.value = 'failed'
  }
}

async function saveKey(): Promise<void> {
  const key = keyInput.value.trim()
  if (!key || keySaving.value || store.switching) return
  keySaving.value = true
  keyError.value = ''
  try {
    const result = isLlm.value ? await api.setLlmKey(key) : await api.setSearchKey(key)
    keyStatus.value = result.status
    if ('persisted' in result && result.persisted === false) {
      keyError.value = '系统凭据库不可用，密钥仅本次运行有效。'
    }
    if (isSearchKey.value) emit('search-updated')
    keyInput.value = ''
  } catch (e) {
    keyError.value = e instanceof Error ? e.message : String(e)
  } finally {
    keySaving.value = false
  }
}

onMounted(refreshKeyStatus)

/**
 * hint 来自引擎 FIELD_META，这里是**纯文本插值**（本组件不解析 markdown）。
 * 若文案里带了 `**加粗**` 或反引号，页面上会直接露出星号（很突兀）。
 * 引擎侧已统一改成纯文本，这里再兜一层：剥掉强调标记，
 * 这样连着没重启的旧引擎 / 以后误写 markdown 也不会变丑。
 */
function plainHint(text: string): string {
  return text.replace(/\*\*|`/g, '')
}
</script>

<template>
  <section class="sf-card" :data-section="section">
    <h3 class="sf-title">
      <button
        class="sf-head"
        type="button"
        :disabled="dirty"
        :aria-expanded="!collapsed"
        :title="cardSubtitle"
        @click="collapsed = !collapsed">
        <Icon class="sf-icon" :icon="`solar:${sectionIcons[section] ?? 'tuning-2'}-linear`" width="20" />
        <span class="sf-heading">{{ cardTitle }}</span>
        <span v-if="shared" class="sf-scope" title="此项由所有角色共用">共享</span>
        <span v-if="restart" class="pill pill-warn">重启引擎生效</span>
        <span v-if="dirty" class="pill pill-warn">未保存</span>
        <span v-else-if="saved" class="pill pill-ok" role="status">已保存</span>
        <span v-else-if="collapsed && summary" class="sf-summary" :title="summary">{{ summary }}</span>
        <Icon class="sf-chevron" :class="{ open: !collapsed }" icon="solar:alt-arrow-right-linear" width="16" />
      </button>
    </h3>

    <div v-if="!collapsed" class="sf-panel" :inert="applying">
      <div v-if="visibleKeys.length" class="sf-body">
        <div v-for="key in visibleKeys" :key="key" class="sf-row" :data-field="key">
          <div class="sf-label">
            <label :for="`${section}-${key}`" :title="key">
              {{ key === 'memory_subject' && partial ? '归属名称' : meta[key].label }}
            </label>
            <button
              v-if="meta[key].hint && section !== 'capability'"
              class="sf-info"
              type="button"
              :title="plainHint(meta[key].hint)"
              :aria-label="`${meta[key].label}说明`"
              :aria-expanded="openHint === key"
              @click="openHint = openHint === key ? '' : key">
              <Icon icon="solar:question-circle-linear" width="15" />
            </button>
          </div>

          <div class="sf-control">
            <!-- bool -->
            <button
              v-if="meta[key].type === 'bool'"
              type="button"
              :id="`${section}-${key}`"
              class="sf-switch"
              role="switch"
              :aria-checked="Boolean(draft[key])"
              :class="{ on: Boolean(draft[key]) }"
              @click="draft[key] = !draft[key]; markDirty()">
              <span class="sf-switch-thumb">
                <ConsoleMark :role="consoleRole(store.character?.active_id)" />
              </span>
            </button>

            <!-- select -->
            <select
              v-else-if="meta[key].type === 'select'"
              :id="`${section}-${key}`"
              v-model="draft[key]"
              class="sf-input"
              @change="markDirty">
              <option v-for="opt in meta[key].options" :key="opt" :value="opt" :title="opt">
                {{ optionLabel(key, opt) }}
              </option>
            </select>

            <!-- number -->
            <input
              v-else-if="meta[key].type === 'int' || meta[key].type === 'float'"
              :id="`${section}-${key}`"
              v-model.number="draft[key]"
              type="number"
              class="sf-input sf-input-num"
              :min="meta[key].min"
              :max="meta[key].max"
              :step="meta[key].step ?? (meta[key].type === 'int' ? 1 : 0.05)"
              @input="markDirty" />

            <!-- S54：文件路径（TTS 参考音频 / 参考转写）→ 输入框 + 系统选择框 -->
            <div v-else-if="meta[key].file" class="sf-pick">
              <input
                :id="`${section}-${key}`"
                v-model="draft[key]"
                type="text"
                class="sf-input"
                placeholder="文件路径"
                @input="markDirty" />
              <button
                type="button"
                class="btn sf-pick-btn"
                :disabled="!!picking"
                @click="pickFile(key)">
                <Icon icon="solar:folder-open-bold" width="12" />
                {{ picking === key ? '选择中…' : '选择文件' }}
              </button>
            </div>

            <!-- text / password / string_list -->
            <input
              v-else
              :id="`${section}-${key}`"
              v-model="draft[key]"
              :type="meta[key].secret ? 'password' : 'text'"
              class="sf-input"
              :placeholder="meta[key].type === 'string_list' ? '以空格分隔' : ''"
              @input="markDirty" />
          </div>
          <p v-if="openHint === key && meta[key].hint" class="sf-hint">{{ plainHint(meta[key].hint) }}</p>
          <p v-else-if="section === 'capability' && key === 'profile' && meta[key].hint" class="sf-hint">
            {{ plainHint(meta[key].hint) }}
          </p>
          <p v-else-if="section === 'systemd' && key === 'approval_mode' && draft[key] === 'auto'" class="sf-hint warning">
            自动审批不会弹窗确认。
          </p>
          <p v-else-if="section === 'transaction' && key === 'keep'" class="sf-hint">
            超出数量的旧记录和备份会自动清除。
          </p>
          <p v-else-if="key === 'siliconflow_key'" class="sf-hint">
            留空可从本机凭据库读取密钥。
          </p>
          <p v-if="key === 'siliconflow_reference_wav'" class="sf-hint">
            克隆时参考音频和转写将发送给 SiliconFlow。
          </p>
        </div>
      </div>

      <div v-if="visibleKeys.length || hiddenCount" class="sf-foot">
        <button
          v-if="hiddenCount"
          class="sf-advanced-toggle"
          :aria-expanded="showAdvanced"
          @click="showAdvanced = !showAdvanced">
          <Icon icon="solar:alt-arrow-down-linear" width="14" />
          {{ showAdvanced ? '收起高级项' : `高级选项 · ${hiddenCount}` }}
        </button>
        <span v-if="applyError" class="sf-error" role="alert">{{ applyError }}</span>
        <button
          v-if="visibleKeys.length"
          class="btn btn-primary"
          :disabled="!dirty || applying || store.saving || store.switching || store.loading || !!picking"
          @click="apply">
          {{ applying ? '保存中…' : '保存设置' }}
        </button>
      </div>

      <FishKeySettings v-if="section === 'tts' && draft.provider === 'fish'" />

      <!-- 凭证与角色参数独立保存，密钥只写不回显。 -->
      <div v-if="isLlm || isSearchKey" class="sf-key" data-field="api_key">
        <div class="sf-key-head">
          <Icon icon="solar:key-square-linear" width="17" />
          <label :for="`${section}-api_key`">{{ isSearchKey ? 'DeepSeek Search API Key' : 'API Key' }}</label>
          <span class="sf-scope">本机凭据库 · 角色共用</span>
          <span
            role="status"
            class="pill"
            :class="keyStatus === 'set' ? 'pill-ok' : keyStatus === 'failed' ? 'pill-err' : 'pill-warn'">
            {{ keyStatus === 'set' ? '已设置' : keyStatus === 'unset' ? '未设置' : keyStatus === 'failed' ? '读取失败' : '读取中…' }}
          </span>
        </div>
        <div class="sf-key-form">
          <input
            :id="`${section}-api_key`"
            v-model="keyInput"
            type="password"
            autocomplete="off"
            class="sf-input"
            :disabled="keySaving"
            :placeholder="keyStatus === 'set' ? '输入新密钥以更换' : '输入密钥'"
            @keydown.enter="!$event.isComposing && saveKey()" />
          <button class="btn" :disabled="keySaving || !keyInput.trim() || store.switching" @click="saveKey">
            {{ keySaving ? '保存中…' : '保存密钥' }}
          </button>
        </div>
        <p v-if="keyError" class="sf-error" role="alert">{{ keyError }}</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.sf-card {
  --gutter: clamp(14px, 2.1vw, 24px);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--card);
  box-shadow: var(--shadow-soft);
  overflow: hidden;
}
.sf-title { margin: 0; font-size: 16px; }
.sf-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 16px var(--gutter);
  width: 100%;
  border: none;
  background: transparent;
  color: var(--text);
  font: inherit;
  cursor: pointer;
  transition: background var(--dur-fast) var(--ease);
}
.sf-head:not(:disabled):hover { background: var(--card-head); }
.sf-head:disabled { opacity: 1; cursor: default; }
.sf-head:focus-visible { outline-offset: -4px; }
.sf-icon, .sf-key-head svg { color: var(--accent-ink); }
.sf-heading { font-family: var(--display); font-weight: 650; letter-spacing: .05em; }
.sf-scope { font-size: 11px; color: var(--muted); font-weight: 400; }
.sf-chevron { margin-left: auto; color: var(--muted); transition: transform .24s var(--ease); }
.sf-chevron.open { transform: rotate(90deg); }
.sf-summary {
  margin-left: auto;
  max-width: 40%;
  font: 12px ui-monospace, monospace;
  color: var(--text-soft);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sf-summary + .sf-chevron { margin-left: 0; }
.sf-body { padding-inline: var(--gutter); }
.sf-row {
  display: grid;
  grid-template-columns: minmax(130px, 1fr) minmax(0, 58%);
  gap: 6px 16px;
  align-items: center;
  padding: 10px 0;
  border-top: 1px solid var(--border-soft);
}
.sf-label { display: flex; gap: 4px; align-items: center; font-size: 13px; color: var(--text-soft); }
.sf-label label { overflow-wrap: anywhere; }
.sf-row:focus-within .sf-label { color: var(--accent-ink); }
.sf-info, .sf-advanced-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  color: var(--muted);
  background: transparent;
  font: inherit;
  cursor: pointer;
  transition: color var(--dur-fast), background var(--dur-fast);
}
.sf-info { flex-shrink: 0; width: 24px; height: 24px; padding: 0; border-radius: 50%; }
.sf-info[aria-expanded=true], .sf-info:hover { background: var(--accent-soft); color: var(--accent-ink); }
.sf-hint, .sf-error {
  grid-column: 1 / -1;
  overflow-wrap: anywhere;
  font-size: 12px;
  color: var(--text-soft);
  line-height: 1.6;
  margin: 0;
}
.sf-error { color: var(--err); }
.warning { color: var(--warn); }
.sf-control { display: flex; justify-content: flex-end; min-width: 0; }
.sf-input {
  width: 100%;
  min-width: 0;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font: inherit;
  font-size: 13px;
  transition: border-color var(--dur-fast), box-shadow var(--dur-fast);
}
.sf-input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.sf-input-num { max-width: 110px; text-align: right; font-variant-numeric: tabular-nums; }
.sf-pick, .sf-key-form { display: flex; align-items: center; gap: 8px; width: 100%; }
.sf-pick .sf-input, .sf-key-form .sf-input { flex: 1; }
.sf-pick-btn { display: inline-flex; align-items: center; gap: 5px; padding: 7px 10px; font-size: 12px; }
.sf-switch {
  position: relative;
  width: 42px;
  height: 24px;
  border-radius: 999px;
  border: none;
  background: color-mix(in srgb, var(--muted) 42%, var(--card));
  cursor: pointer;
  transition: background .22s var(--ease);
}
.sf-switch.on { background: var(--accent); }
.sf-switch-thumb {
  position: absolute;
  display: grid;
  place-items: center;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--on-accent);
  box-shadow: 0 1px 3px color-mix(in srgb, var(--text) 12%, transparent);
  transition: transform .24s var(--ease), width .14s var(--ease);
}
.sf-switch-thumb svg {
  width: 14px;
  height: 14px;
  color: var(--accent);
  opacity: 0;
  transform: rotate(-30deg) scale(.4);
  transition: transform .24s var(--ease), opacity .2s;
}
.sf-switch.on .sf-switch-thumb svg { opacity: 1; transform: none; }
.sf-switch.on .sf-switch-thumb { transform: translateX(18px); }
.sf-switch:active .sf-switch-thumb { width: 22px; }
.sf-switch:active.on .sf-switch-thumb { transform: translateX(14px); }
.sf-foot, .sf-key-head { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.sf-foot { padding: 10px var(--gutter) 14px; border-top: 1px solid var(--border-soft); }
.sf-foot .btn { margin-left: auto; }
.sf-advanced-toggle { gap: 6px; font-size: 12px; color: var(--text-soft); padding: 8px 0; }
.sf-advanced-toggle:hover { color: var(--accent-ink); }
.sf-advanced-toggle svg { transition: transform .25s var(--ease); }
.sf-advanced-toggle[aria-expanded=true] svg { transform: rotate(-180deg); }
.sf-key { display: grid; gap: 10px; padding: 16px var(--gutter); border-top: 1px solid var(--border-soft); background: var(--card-head); }
.sf-key-head { font-size: 13px; font-weight: 600; gap: 7px; }
.sf-key-head .pill { margin-left: auto; }
@media (prefers-reduced-motion: no-preference) {
  .sf-row, .sf-hint, .sf-key { animation: sf-enter .24s var(--ease); }
}
@keyframes sf-enter { from { opacity: .55; transform: translateY(-3px); } }
</style>
