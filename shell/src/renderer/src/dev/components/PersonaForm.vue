<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { useConfigStore } from '../stores/config'
import type { FieldValue } from '@shared'
import { HOTARU_STYLE, HOTARU_EXAMPLES } from '../personaStylePreset'

const store = useConfigStore()

/** persona 段当前值（标量字段；emotion_hints/expression_map 不在本页编辑）。 */
const remote = computed<Record<string, FieldValue>>(() => store.sections.persona ?? {})

/**
 * 本页只管「她是谁、怎么说话」——
 * 音色(voice) 已移入「声音」页、模型(model_path) 移入「外观」页、
 * 记忆主体(memory_subject) 移入「记忆」页，避免同一段配置散落在不相关的地方。
 */
const draft = reactive({
  name: '',
  display_name: '',
  system_prompt: '',
  persona_prompt: '',
  language_style: '',
})
const prompts = [
  { key: 'persona_prompt', title: '核心人设', rows: 5, hint: '身份、性格与价值观，建议 300–500 字' },
  { key: 'system_prompt', title: '系统提示词', rows: 4, hint: '身份、行为边界与工具规则' },
] as const
type PromptField = typeof prompts[number]['key']
type StyleExample = { scene: string; user: string; reply: string }
const examples = ref<StyleExample[]>([])
const maxExamples = 12
const selected = ref(-1)
const examplesList = ref<HTMLElement>()
const exampleText = computed(() => examples.value.map(e => e.scene + e.user + e.reply).join(''))
const chineseCount = computed(() => (exampleText.value.match(/[\u3400-\u9fff]/g) ?? []).length)
const totalChineseCount = computed(() =>
  chineseCount.value + (draft.language_style.match(/[\u3400-\u9fff]/g) ?? []).length,
)

function loadHotaruReference(): void {
  if (store.character?.active_id !== 'hotaru') return
  draft.language_style = HOTARU_STYLE
  examples.value = HOTARU_EXAMPLES.map(e => ({ ...e }))
  selected.value = 0
  markDirty()
}

async function editExample(index: number, field: 'scene' | 'user' | 'reply'): Promise<void> {
  selected.value = index
  await nextTick()
  examplesList.value?.querySelector<HTMLElement>(`[name="${field}"]`)?.focus()
}

function addExample(): void {
  if (examples.value.length >= maxExamples) return
  examples.value.push({ scene: '', user: '', reply: '' })
  markDirty()
  void editExample(examples.value.length - 1, 'scene')
}

function removeExample(index: number): void {
  examples.value.splice(index, 1)
  if (selected.value === index) selected.value = -1
  else if (selected.value > index) selected.value--
  markDirty()
}

const dirty = ref(false)
const applying = ref(false)
const applyError = ref('')
const saved = ref(false)

/**
 * 提示词的**实际生效内容**：配置里写了就用配置的，留空则回退引擎内置默认
 * （内置文案由引擎通过 /api/config 的 text_defaults 一并回传）。
 *
 * 以前这里直接读配置值：`system_prompt` 在 config.toml 里是空串，于是输入框一片空白，
 * 看起来像"没加载出来"——用户根本没法在"当前实际在用的那份"上调整。
 * 现在字段里显示的就是引擎真正在用的文案，来源另用角标标明。
 */
function effective(field: PromptField): string {
  return store.effectiveText('persona', field)
}

function sourceOf(field: PromptField): 'config' | 'builtin' | 'none' {
  return store.textSource('persona', field)
}

/** 清空该字段 → 保存后引擎回退内置默认（角标会重新显示回内置来源）。 */
function resetToBuiltin(field: PromptField): void {
  draft[field] = ''
  markDirty()
}

// 只编辑姓名或语言风格时，未改动的内置文案继续跟随引擎更新。
function promptValue(field: PromptField): string {
  return sourceOf(field) === 'builtin' && draft[field] === effective(field) ? '' : draft[field]
}

function syncDraft(): void {
  if (dirty.value && store.hasDraftChanges && !applying.value) return
  draft.name = String(remote.value.name ?? '')
  draft.display_name = String(remote.value.display_name ?? '')
  draft.system_prompt = effective('system_prompt')
  draft.persona_prompt = effective('persona_prompt')
  draft.language_style = String(remote.value.language_style ?? '')
  const value = remote.value.language_examples
  examples.value = value && typeof value === 'object' && !Array.isArray(value)
    ? Object.values(value)
        .filter((e): e is Record<string, string> => !!e && typeof e === 'object')
        .slice(0, maxExamples)
        .map(e => ({ scene: String(e.scene ?? ''), user: String(e.user ?? ''), reply: String(e.reply ?? '') }))
    : []
  selected.value = -1
  dirty.value = false
  applyError.value = ''
  saved.value = false
}

watch(remote, syncDraft, { immediate: true, deep: true })

function markDirty(): void {
  store.hasDraftChanges = true
  dirty.value = true
  applyError.value = ''
  saved.value = false
}

async function apply(): Promise<void> {
  const missing = examples.value.findIndex(e => !e.user.trim() || !e.reply.trim())
  if (missing !== -1) {
    applyError.value = `请补齐或移除第 ${missing + 1} 组范例。`
    await editExample(missing, examples.value[missing].user.trim() ? 'reply' : 'user')
    return
  }
  applying.value = true
  applyError.value = ''
  try {
    await store.applySection('persona', {
      name: draft.name,
      display_name: draft.display_name,
      system_prompt: promptValue('system_prompt'),
      persona_prompt: promptValue('persona_prompt'),
      language_style: draft.language_style,
      language_examples: Object.fromEntries(examples.value.map((e, i) => [`example_${i + 1}`, { ...e }])),
    })
    saved.value = true
    setTimeout(() => { saved.value = false }, 2000)
  } catch (e) {
    applyError.value = e instanceof Error ? e.message : String(e)
  } finally {
    applying.value = false
  }
}
</script>

<template>
  <div class="persona">
    <div class="persona-card" :inert="applying">
      <h3 class="persona-title"><Icon icon="solar:user-heart-linear" width="20" />角色设定</h3>
      <div class="names">
        <label class="field-row" data-field="name" title="在提示词中使用的英文名">
          内部名
          <input id="persona-name" v-model="draft.name" class="input" @input="markDirty" />
        </label>
        <label class="field-row" data-field="display_name">
          展示名
          <input id="persona-display_name" v-model="draft.display_name" class="input" @input="markDirty" />
        </label>
      </div>
      <div v-for="field in prompts" :key="field.key" class="field-row" :data-field="field.key">
        <div class="field-meta">
          <label :for="`persona-${field.key}`" :title="field.hint">{{ field.title }}</label>
          <span v-if="!draft[field.key].trim() && sourceOf(field.key) === 'config'" class="pill pill-warn">保存后恢复内置</span>
          <span v-else-if="!draft[field.key].trim()" class="pill pill-mute">内置</span>
          <span v-else-if="draft[field.key] !== effective(field.key)" class="pill pill-warn">草稿</span>
          <span v-else-if="sourceOf(field.key) === 'builtin'" class="pill pill-mute">内置</span>
          <span v-else class="pill pill-ok">已自定义</span>
          <button
            v-if="sourceOf(field.key) === 'config' && draft[field.key]"
            class="src-btn"
            title="清空此项，保存后恢复引擎内置文案"
            @click="resetToBuiltin(field.key)">
            <Icon icon="solar:undo-left-round-linear" width="14" />恢复内置
          </button>
        </div>
        <textarea
          :id="`persona-${field.key}`"
          v-model="draft[field.key]"
          class="input textarea"
          :rows="field.rows"
          :placeholder="field.hint"
          @input="markDirty" />
      </div>
    </div>

    <div class="persona-card" :inert="applying">
      <div class="field-row" data-field="language_style">
        <div class="field-meta">
          <h3 class="persona-title">
            <Icon icon="solar:chat-round-dots-linear" width="20" />
            <label for="language-style">语言风格</label>
          </h3>
          <span class="meter">{{ draft.language_style.length }} / 4000</span>
          <button class="src-btn" :disabled="!draft.language_style" @click="draft.language_style = ''; markDirty()">
            清空
          </button>
        </div>
        <textarea
          id="language-style"
          v-model="draft.language_style"
          class="input textarea"
          rows="3"
          maxlength="4000"
          placeholder="称呼、语尾、停顿、幽默感与常用表达"
          @input="markDirty" />
      </div>
      <section ref="examplesList" class="style-examples" aria-label="模拟对话范例" data-field="language_examples">
        <div class="field-meta">
          <strong>模拟对话</strong>
          <span class="meter">{{ examples.length }} / {{ maxExamples }}</span>
          <span class="meter" :title="`范例 ${chineseCount} 个汉字，合计包含语言风格说明`">
            共 {{ totalChineseCount }} 个汉字
          </span>
          <button
            v-if="store.character?.active_id === 'hotaru'"
            class="src-btn"
            title="载入 12 组原创范例，替换语言风格与模拟对话草稿，保存后生效"
            @click="loadHotaruReference">
            <Icon icon="solar:magic-stick-2-linear" width="16" />用 Hotaru 范例替换草稿
          </button>
        </div>
        <p v-if="totalChineseCount > 1000" class="budget">已超出建议的 1000 字，可精简重复表达。</p>
        <article v-for="(example, index) in examples" :key="index" class="style-example">
          <button class="example-head" :aria-expanded="selected === index" @click="selected = selected === index ? -1 : index">
            <span class="index">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="scene">{{ example.scene.replace(/^\d+\s+/, '') || example.user || '新对话' }}</span>
            <span v-if="!example.user.trim() || !example.reply.trim()" class="pill pill-warn">待补全</span>
            <Icon icon="solar:alt-arrow-down-linear" width="16" />
          </button>
          <div v-if="selected === index" class="example-fields">
            <label class="field-row">
              场景
              <input v-model="example.scene" class="input" name="scene" maxlength="80" placeholder="日常关心" @input="markDirty" />
            </label>
            <label class="field-row">
              用户
              <textarea
                v-model="example.user" class="input textarea" name="user" rows="2" maxlength="1000"
                placeholder="今天忙了一整天，好累。" @input="markDirty" />
            </label>
            <label class="field-row">
              角色回复
              <textarea
                v-model="example.reply" class="input textarea" name="reply" rows="3" maxlength="1000"
                placeholder="用一句话示范措辞与节奏" @input="markDirty" />
            </label>
            <button class="src-btn remove" @click="removeExample(index)">
              <Icon icon="solar:trash-bin-minimalistic-linear" width="15" />移除范例
            </button>
          </div>
        </article>
        <button class="btn add" :disabled="examples.length >= maxExamples" @click="addExample">
          <Icon icon="solar:add-circle-linear" width="16" />添加模拟对话
        </button>
      </section>
    </div>

    <div class="persona-foot" :class="{ pending: dirty || saved || applyError }">
      <span v-if="applyError" role="alert" class="apply-error">{{ applyError }}</span>
      <span v-else-if="dirty" class="pill pill-warn">未保存</span>
      <span v-else-if="saved" role="status" class="pill pill-ok">已保存</span>
      <button class="btn btn-primary" :disabled="!dirty || applying || store.saving || store.switching || store.loading" @click="apply">
        {{ applying ? '保存中…' : '保存人设' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.persona { display: grid; gap: 16px; font-size: 13px; }
.persona-card {
  min-width: 0;
  display: grid;
  gap: 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: clamp(14px, 2.1vw, 24px);
  background: var(--card);
  box-shadow: var(--shadow-soft);
}
.persona-title {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  font: 650 16px var(--display);
  letter-spacing: .05em;
}
.persona-title svg { color: var(--accent-ink); }
.names { display: grid; grid-template-columns: repeat(auto-fit, minmax(172px, 1fr)); gap: 14px; }
.field-row { display: grid; gap: 8px; min-width: 0; color: var(--text-soft); }
.field-row:focus-within { color: var(--accent-ink); }
.field-meta { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.meter { color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.src-btn, .add {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
}
.src-btn {
  margin-left: auto;
  padding: 5px 8px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--accent-ink);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}
.src-btn:hover:not(:disabled) { background: var(--accent-soft); }
.src-btn:disabled { opacity: .45; cursor: default; }
.input {
  width: 100%;
  min-width: 0;
  padding: 9px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font: inherit;
  transition: border-color var(--dur-fast), box-shadow var(--dur-fast);
}
.input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.textarea { display: block; resize: vertical; line-height: 1.7; scroll-margin-bottom: 78px; }
.persona-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
}
.persona-foot.pending {
  position: sticky;
  bottom: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--card);
  box-shadow: var(--shadow-lift);
}
.persona-foot .btn { margin-left: auto; }
.apply-error, .remove { color: var(--err); font-size: 12px; overflow-wrap: anywhere; }
.style-examples { display: grid; gap: 10px; min-width: 0; }
.style-example { min-width: 0; background: var(--card-head); border-radius: var(--radius-md); }
.budget { margin: 0; color: var(--warn); font-size: 12px; }
.example-head {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 12px 14px;
  border: none;
  border-radius: inherit;
  text-align: left;
  font: inherit;
  color: var(--text);
  background: transparent;
  cursor: pointer;
  transition: background var(--dur-fast);
}
.example-head:hover { background: var(--accent-soft); }
.index { font: italic 16px var(--display); color: var(--accent-ink); }
.scene { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.example-head svg { transition: transform .22s var(--ease); }
.example-head[aria-expanded=true] svg { transform: rotate(180deg); }
.example-fields { display: grid; gap: 10px; padding: 0 14px 14px; }
@media (prefers-reduced-motion: no-preference) {
  .example-fields { animation: unfold .24s var(--ease); }
}
@keyframes unfold { from { opacity: 0; transform: translateY(-4px); } }
</style>
