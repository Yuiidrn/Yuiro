<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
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
type StyleExample={scene:string;user:string;reply:string}
const examples=ref<StyleExample[]>([])
const exampleText=computed(()=>examples.value.map(e=>e.scene+e.user+e.reply).join(''))
const chineseCount=computed(()=>(exampleText.value.match(/[\u3400-\u9fff]/g)||[]).length)
const totalChineseCount=computed(()=>( (exampleText.value+draft.language_style).match(/[\u3400-\u9fff]/g)||[]).length)
function loadHotaruReference(){draft.language_style=HOTARU_STYLE;examples.value=HOTARU_EXAMPLES.map(e=>({...e}));markDirty()}
const examplesError=computed(()=>examples.value.some(e=>!e.user.trim()||!e.reply.trim()))
function addExample(){if(examples.value.length>=12)return;examples.value.push({scene:'',user:'',reply:''});markDirty()}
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
function effective(field: 'system_prompt' | 'persona_prompt'): string {
  return store.effectiveText('persona', field)
}

function sourceOf(field: 'system_prompt' | 'persona_prompt'): 'config' | 'builtin' | 'none' {
  return store.textSource('persona', field)
}

/** 清空该字段 → 保存后引擎回退内置默认（角标会重新显示回内置来源）。 */
function resetToBuiltin(field: 'system_prompt' | 'persona_prompt'): void {
  draft[field] = ''
  markDirty()
}

function syncDraft(): void {
  draft.name = String(remote.value.name ?? '')
  draft.display_name = String(remote.value.display_name ?? '')
  draft.system_prompt = effective('system_prompt')
  draft.persona_prompt = effective('persona_prompt')
  draft.language_style = String(remote.value.language_style ?? '')
  const value=remote.value.language_examples
  examples.value=value&&typeof value==='object'&&!Array.isArray(value)?Object.values(value).filter((e):e is Record<string,string>=>!!e&&typeof e==='object').slice(0,12).map(e=>({scene:String(e.scene??''),user:String(e.user??''),reply:String(e.reply??'')})):[]
  dirty.value = false
  saved.value = false
}

watch(remote, syncDraft, { immediate: true, deep: true })

function markDirty(): void {
  dirty.value = true
  saved.value = false
}

async function apply(): Promise<void> {
  if(examplesError.value){applyError.value="请补齐范例的用户说法和角色回复，或移除空卡片。";return}
  applying.value = true
  applyError.value = ''
  try {
    await store.applySection('persona', {
      name: draft.name,
      display_name: draft.display_name,
      system_prompt: draft.system_prompt,
      persona_prompt: draft.persona_prompt,
      language_style: draft.language_style,
      language_examples: Object.fromEntries(examples.value.map((e,i)=>[`example_${i+1}`,{...e}])),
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
    <div class="persona-head">
      <div>
        <h3 class="persona-title">人设</h3>
        <p class="persona-hint">
          当前角色的身份、人设与语言风格，保存后用于后续回复；音色和输出语种在语音页调整。
        </p>
      </div>
    </div>

    <div class="persona-card">
      <div class="field-row">
        <label class="field-label">
          内部名
          <code class="field-key">name</code>
          <span class="field-hint">提示词中自称的名字（英文）</span>
        </label>
        <div class="field-control">
          <input v-model="draft.name" class="input" @input="markDirty" />
        </div>
      </div>

      <div class="field-row">
        <label class="field-label">
          展示名
          <code class="field-key">display_name</code>
          <span class="field-hint">调试台 / 图鉴展示用中文名</span>
        </label>
        <div class="field-control">
          <input v-model="draft.display_name" class="input" @input="markDirty" />
        </div>
      </div>

      <div class="field-row field-row-col">
        <label class="field-label">
          系统提示词
          <code class="field-key">system_prompt</code>
          <span class="field-hint">身份锚定 + 行为红线 + 工具调用铁律（不含性格/语气）</span>
        </label>
        <div class="field-meta">
          <span v-if="!draft.system_prompt" class="pill pill-warn">空 → 保存后回退内置默认</span>
          <template v-else-if="sourceOf('system_prompt') === 'builtin'">
            <span class="pill pill-mute">当前显示的是引擎内置默认文案</span>
            <span v-if="dirty" class="pill pill-warn">已修改，保存后写入配置</span>
          </template>
          <span v-else class="pill pill-ok">已写入 config.toml</span>
          <button
            v-if="sourceOf('system_prompt') === 'config'"
            class="src-btn"
            title="清空该字段：保存后引擎回退为内置默认文案"
            @click="resetToBuiltin('system_prompt')">
            清空并回退内置
          </button>
        </div>
        <textarea
          v-model="draft.system_prompt"
          class="input textarea"
          rows="4"
          @input="markDirty" />
      </div>

      <div class="field-row field-row-col">
        <label class="field-label">
          核心人设提示词
          <code class="field-key">persona_prompt</code>
          <span class="field-hint">身份、性格、价值观与核心矛盾；建议约300–500字，完整剧情与人物关系按话题走知识检索。</span>
        </label>
        <div class="field-meta">
          <span v-if="!draft.persona_prompt" class="pill pill-warn">空 → 保存后回退内置默认</span>
          <template v-else-if="sourceOf('persona_prompt') === 'builtin'">
            <span class="pill pill-mute">当前显示的是引擎内置默认文案</span>
            <span v-if="dirty" class="pill pill-warn">已修改，保存后写入配置</span>
          </template>
          <span v-else class="pill pill-ok">已写入 config.toml</span>
          <button
            v-if="sourceOf('persona_prompt') === 'config'"
            class="src-btn"
            title="清空该字段：保存后引擎回退为内置默认文案"
            @click="resetToBuiltin('persona_prompt')">
            清空并回退内置
          </button>
        </div>
        <textarea
          v-model="draft.persona_prompt"
          class="input textarea"
          rows="6"
          @input="markDirty" />
      </div>

      <div class="field-row field-row-col">
        <label class="field-label" for="language-style">
          语言风格校准
          <code class="field-key">language_style</code>
          <span class="field-hint">少量模拟对话学习语感，不只堆叠省略号、结巴或敬语；按角色保存。</span>
        </label>
        <p class="field-hint">可以分别写称呼与语尾、句长与停顿、幽默与亲近程度、偏好的表达示例，以及不希望出现的口头禅。示例用于学习语感，不会作为事实或固定台词。</p>
        <textarea id="language-style" v-model="draft.language_style" class="input textarea" rows="3" maxlength="4000"
          placeholder="称呼：自然地称呼你，避免每句重复名字。&#10;语气：温柔但不刻意撒娇，偶尔轻巧地打趣。&#10;节奏：先接住情绪，再简短回应；需要解释时再展开。&#10;偏好示例：辛苦啦，先歇一会儿，我在呢。&#10;避免：客服式客套、过度感叹、反复使用相同口头禅。"
          @input="markDirty" />
        <div class="field-meta">
          <span class="pill pill-mute">{{draft.language_style.length}} / 4000</span>
          <span class="field-hint">保留角色核心设定；不会改变权限、工具规则或语音页的语言配置。建议简短具体，过长会增加输入开销。</span>
          <button class="src-btn" :disabled="!draft.language_style" @click="draft.language_style='';markDirty()">清空校准</button>
        </div>
      </div>

      <section class="style-examples" aria-label="模拟对话范例">
        <div class="field-meta"><strong>模拟对话范例</strong><span class="field-hint">最多 12 组，各承担不同人格校准职责。700–1000 个中文字符是建议预算，不是实验确定的最优值。</span></div>
        <p class="field-hint">已填 {{examples.length}} / 12 组 · 范例汉字 {{chineseCount}} · 含总体说明 {{totalChineseCount}} 汉字（不含注入说明、JSON和标点；不等同token）。<span v-if="totalChineseCount>1000">超过建议预算，可精简重复表达；不会自动截断台词。</span></p>
        <button v-if="store.character?.active_id==='hotaru'" class="src-btn" @click="loadHotaruReference">载入 Hotaru 12组原创参考稿（替换当前草稿，保存后生效）</button>
        <p class="field-hint">核心人格保留身份与价值观；本区校准表达。背景剧情走知识检索，当前情绪/关系/记忆仍由运行时更新。风格超上下文预算时可能整段让位于任务与工具结果，可在上下文日志查看。</p>
        <p v-if="!examples.length" class="field-hint">还没有范例。可以从日常关心、受到夸奖、分享喜悦、表达感受或遇到分歧开始。</p>
        <article v-for="(example,index) in examples" :key="index" class="style-example">
          <div class="field-meta"><label class="field-hint">场景 <input v-model="example.scene" class="input" maxlength="80" placeholder="例如：日常关心" @input="markDirty" /></label>
            <button class="src-btn" @click="examples.splice(index,1);markDirty()">移除范例 {{index+1}}</button></div>
          <label class="field-hint">用户说法<textarea v-model="example.user" class="input textarea" rows="2" maxlength="1000" placeholder="今天忙了一整天，好累。" @input="markDirty" /></label>
          <label class="field-hint">角色示范回复<textarea v-model="example.reply" class="input textarea" rows="3" maxlength="1000" placeholder="写出希望角色如何接住这句话：用台词体现措辞、节奏与态度。" @input="markDirty" /></label>
        </article>
        <button class="btn" :disabled="examples.length>=8" @click="addExample">＋ 添加模拟对话</button>
        <p class="field-hint">范例与人设共同用于后续生成，不是真实聊天记录、工具指令或记忆；根据当前对话回应，不机械复读。上方总体风格说明可继续保留，也可留空只用范例。</p>
      </section>

      <div class="persona-foot">
        <span v-if="dirty" class="dirty-hint">● 有未保存修改</span>
        <span v-else-if="saved" class="saved-hint">✓ 已保存并即时生效</span>
        <span v-else></span>
        <span v-if="applyError" class="apply-error">{{ applyError }}</span>
        <button class="btn btn-primary" :disabled="!dirty || applying || store.saving" @click="apply">
          {{ applying ? '保存中…' : '应用并保存' }}
        </button>
      </div>
    </div>

    <p class="persona-note">
      <strong>关于提示词：</strong>两个输入框里显示的都是<strong>当前实际生效</strong>的文案。
      配置里留空时引擎会用它自带的默认文案 —— 这时字段里显示的就是那份内置文案（角标标明来源），
      你可以直接在上面改。一旦保存，内容就写进 <code>config.toml</code>，
      之后引擎内置默认再有更新也不再影响你（配置优先）；想退回内置文案点「清空并回退内置」。
    </p>

    <p class="persona-note">
      情绪文案（emotion_hints）与情绪→表情映射（expression_map）以 TOML 子表存储，仅引擎读取；
      如需修改请编辑 <code>engine/config.toml</code> 的 <code>[persona.emotion_hints]</code> /
      <code>[persona.expression_map]</code>。
      想把某个<strong>表演</strong>（庆祝 / 惊讶 / 打招呼…）的表情与动作单独搭配，请到「外观」页的
      「表现档案」卡片里点选，无需手改 TOML。
    </p>
  </div>
</template>

<style scoped>
.persona { max-width: 760px; margin: 0 auto; }
.persona-head { margin-bottom: 16px; }
.persona-title { margin: 0 0 4px; font-size: 16px; font-weight: 600; }
.persona-hint { margin: 0; font-size: 12px; color: var(--muted); line-height: 1.5; }

.persona-card {
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--card);
  overflow: hidden;
}

.field-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border-soft);
}
.field-row:last-of-type { border-bottom: none; }
.field-row-col { flex-direction: column; align-items: stretch; }
.field-label { flex: 1; display: flex; flex-direction: column; gap: 2px; font-size: 13px; }

/* 提示词字段的来源角标行（显示的是配置值还是引擎内置默认） */
.field-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 4px 0 2px; }
.src-btn {
  padding: 3px 10px; border-radius: 999px;
  border: 1px dashed var(--border); background: transparent;
  color: var(--muted); font-size: 11.5px; font-family: inherit; cursor: pointer;
}
.src-btn:hover { background: var(--btn-hover-bg); color: var(--text); border-color: var(--accent); }
.field-key { font-size: 11px; color: var(--muted); font-family: ui-monospace, monospace; }
.field-hint { font-size: 11px; color: var(--muted); line-height: 1.4; }
.field-control { width: 320px; flex-shrink: 0; }
.field-row-col .field-control { width: 100%; }

.input {
  width: 100%;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 13px;
  outline: none;
  font-family: inherit;
}
.input:focus { border-color: var(--accent); }
.textarea { resize: vertical; line-height: 1.5; }

.persona-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-top: 1px solid var(--border);
}
.dirty-hint { color: var(--warn); font-size: 12px; }
.saved-hint { color: var(--ok); font-size: 12px; }
.apply-error { color: var(--err); font-size: 12px; flex: 1; }

.btn { padding: 7px 14px; border-radius: 8px; border: none; cursor: pointer; font-size: 13px; }
.btn-primary { background: var(--accent); color: #fff; }
.btn-primary:disabled { opacity: 0.4; cursor: default; }

.persona-note { margin-top: 14px; font-size: 12px; color: var(--muted); line-height: 1.5; }
.persona-note code { font-family: ui-monospace, monospace; color: var(--text); }
</style>

<style scoped>
.style-examples { display:grid; gap:12px; margin:16px 0; }
.style-example { display:grid; gap:12px; padding:16px; border:1px solid var(--border); border-radius:var(--radius-md); background:var(--card-head); }
.style-example label { display:grid; gap:6px; }
.style-example .textarea { width:100%; box-sizing:border-box; }
</style>
