<script setup lang="ts">
import { useLocalStorage } from '@vueuse/core'
import { computed, onMounted, ref, watch } from 'vue'
import type { Live2DManifest } from '@shared'
import { useAvatarIdlePref } from '../../composables/useAvatarIdlePref'
import { idleCandidates } from '../../avatar/avatarSlots'
import { useAppearanceModels } from '../appearanceModels'
import EmbodiedPerformanceCard from './EmbodiedPerformanceCard.vue'

/**
 * 待机行为（调试台「外观」页）
 *
 * 为什么需要单独一张卡：待机是最常被看到的状态，也是最容易"过"的状态。
 * 以前是全组随机 + 播完立刻续播（Hiyori 会把 8.6s 的全身动作当待机反复播）。
 * 现在只播 idle 语义动作、播完停顿；这里把这些参数交给你调。
 *
 * 改动即时同步到桌宠窗口（localStorage 同源 + storage 事件），无需重启。
 */
const { current: modelPath, active, role } = useAppearanceModels()
const { afterglowEnabled,afterglowMs,glanceEnabled,glanceStrength,breathVariation,replyMotionsEnabled,replyMotionStrength,replyMaxMs,agentReactionsEnabled,agentCooldownMs,agentMaxMs,fixedMotion,gazeHoldMs,gazeEnabled,gazeStrength,gestureCooldownMs,gestureMaxMs,reactiveEnabled, enabled, intervalMinMs, intervalMaxMs, maxDurationMs, reset } = useAvatarIdlePref()

const manifest = ref<Live2DManifest | null>(null)
const error = ref('')
const observed=useLocalStorage('yuiro-avatar-status',{model:'',presence:'idle',expression:'',motion:'',motionIndex:null as number|null,until:0,at:0})
const matches=computed(()=>observed.value.model===modelPath.value)
const decision=useLocalStorage('yuiro-avatar-decision',{model:'',scene:'',slot:'',reason:'',at:0})
const reasonLabels:Record<string,string>={'persistent-expression-owner':'保留持续情绪基线，不先淡没再闪回','slot-missing':'角色未映射此动作槽','no-semantic-motion':'只有表情/姿态，没有对应动作语义','duration-unknown':'素材时长未知','over-scene-budget':'超过当前场景时长预算','higher-priority-owner':'单击或其他高优先级演出占用','mouse-gaze-owner':'鼠标注视接管中','cooldown':'冷却中','disabled':'当前功能已关闭','selected-full-clip':'已选完整动作，等待SDK启动','started':'SDK已确认动作启动','sdk-finished':'SDK已确认完整动作结束','motion-start-failed':'SDK未能启动动作','manifest-not-ready':'模型清单未就绪','model-not-ready':'模型未就绪','preview':'预览不自动演出'}

reasonLabels['deferred-latest-cue']='等待当前完整动作/冷却结束，仅保留最近内容动作'

async function refresh(): Promise<void> {
  const path = modelPath.value
  manifest.value = null
  if (!active() || !path) return
  try {
    const result = await window.yuiro.inspectPetModel(path)
    if (!active() || path !== modelPath.value) return
    manifest.value = result?.path === path ? result : null
    error.value = ''
  } catch (e) {
    if (!active() || path !== modelPath.value) return
    error.value = e instanceof Error ? e.message : String(e)
  }
}

onMounted(refresh)
watch(modelPath, refresh)

const idlePool = computed(() => manifest.value?.index.idle ?? [])
/** 按当前时长上限过滤后的候选（与渲染层 idleCandidates 同规则） */
const usable = computed(() => idleCandidates(manifest.value,maxDurationMs.value,fixedMotion.value))

function fmt(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`
}
</script>

<template>
  <EmbodiedPerformanceCard/>
  <p v-if="matches&&observed.at" class="hint" aria-live="polite">模型状态快照：{{observed.presence}} · 表情 {{observed.expression||'默认'}} · 动作 {{observed.motion||'无'}} {{observed.motionIndex??''}} · 更新于 {{new Date(observed.at).toLocaleTimeString()}}</p>
  <label class="idle-row"><input v-model="reactiveEnabled" type="checkbox"/>交互状态反应（思考表情、说话短动作；按角色独立保存）</label>
  <div class="bubble card-narrow idle-card">
    <h3 class="bubble-title">陪伴与情绪演出</h3>
    <p class="hint">以下设置按角色保存并立即生效。正式回复使用独立动作预算；单击和用户输入仍优先，素材保持原速完整播放，不把长动作剪成点头。</p>
    <label class="idle-row"><input v-model="replyMotionsEnabled" type="checkbox"/>回复时播放已映射的情绪动作</label>
    <label class="idle-row">回复头身灵动幅度 {{replyMotionStrength.toFixed(2)}}<input v-model.number="replyMotionStrength" type="range" min="0" max="1.5" step="0.05"/></label>
    <p class="hint">动作间隙保持随情绪变化的头身姿态，幅度0可收敛为安静姿态；完整素材动作优先，不强压手臂回位。繁忙时仅保留最近一个内容动作，过期即丢弃。设置按角色即时生效。</p>
    <label class="idle-row">正式回复动作上限 {{(replyMaxMs/1000).toFixed(1)}}秒<input v-model.number="replyMaxMs" type="range" min="2000" max="15000" step="500"/></label>
    <label class="idle-row"><input v-model="afterglowEnabled" type="checkbox"/>正常回复结束后保留积极情绪余波</label>
    <label class="idle-row">余波渐退 {{(afterglowMs/1000).toFixed(1)}}秒<input v-model.number="afterglowMs" type="range" min="0" max="12000" step="100"/></label>
    <label class="idle-row"><input v-model="glanceEnabled" type="checkbox"/>空闲/说话间隙轻微视线游离（鼠标与素材动作优先）</label>
    <label class="idle-row">游离幅度 {{glanceStrength.toFixed(2)}}<input v-model.number="glanceStrength" type="range" min="0" max="1" step="0.05"/></label>
    <label class="idle-row"><input v-model="breathVariation" type="checkbox"/>轻微变化呼吸节奏（不改物理与音频时钟）</label>
    <p v-if="decision.model===modelPath&&decision.at" class="hint" aria-live="polite">最近动作决策：{{decision.scene}} / {{decision.slot||'无动作语义'}} · {{reasonLabels[decision.reason]||decision.reason}} · {{new Date(decision.at).toLocaleTimeString()}}</p>
    <p class="hint">取消、再次聆听与换角会清理余波；没有判定不会强行切回中性。缺少动作槽位时保留表情和回复姿态。</p>
  </div>
  <div class="bubble card-narrow idle-card">
    <label class="idle-row"><input v-model="agentReactionsEnabled" type="checkbox"/>Agent任务微反应（关注、成功回应、待确认；按角色保存）</label>
    <label class="idle-row">Agent反应冷却 {{(agentCooldownMs/1000).toFixed(0)}}秒<input v-model.number="agentCooldownMs" type="range" min="3000" max="60000" step="1000"/></label>
    <label class="idle-row">Agent动作时长上限 {{(agentMaxMs/1000).toFixed(1)}}秒<input v-model.number="agentMaxMs" type="range" min="500" max="6000" step="100"/></label>
    <label class="idle-row"><input v-model="gazeEnabled" type="checkbox"/>关注附近鼠标（平滑、小幅度，远离后回正）</label>
    <label class="idle-row">鼠标静止 {{(gazeHoldMs/1000).toFixed(1)}}秒后恢复待机<input v-model.number="gazeHoldMs" type="range" min="500" max="10000" step="100"/></label>
    <label class="idle-row">注视幅度 {{gazeStrength.toFixed(2)}}<input v-model.number="gazeStrength" type="range" min="0" max="0.4" step="0.01"/></label>
    <label class="idle-row">说话动作冷却 {{(gestureCooldownMs/1000).toFixed(0)}}秒<input v-model.number="gestureCooldownMs" type="range" min="5000" max="60000" step="1000"/></label>
    <label class="idle-row">聆听/说话微反应上限 {{(gestureMaxMs/1000).toFixed(1)}}秒<input v-model.number="gestureMaxMs" type="range" min="500" max="4000" step="100"/></label>
    <div class="row-between">
      <div>
        <h3 class="bubble-title">待机行为</h3>
        <p class="hint">
          仅使用 <strong>待机动作</strong>，间隔播放。
          表情恢复最近的持续情绪，不再随机跳动。改完即时生效。
        </p>
      </div>
      <div class="idle-actions">
        <button class="btn" :disabled="!enabled" @click="enabled = false">暂停待机</button>
        <button class="btn" @click="reset">恢复默认</button>
      </div>
    </div>

    <label class="idle-row">待机动作
      <select v-model="fixedMotion" aria-label="待机动作选择">
        <option v-if="role==='hotaru'" value="">按原待机池轮换</option>
        <option v-for="m in idlePool" :key="`${m.group}#${m.index}`" :value="`${m.group}#${m.index}`">{{m.group}} #{{m.index}} · {{fmt(m.durationMs)}}</option>
      </select>
    </label>
    <p v-if="fixedMotion&&!usable.length" class="hint">所选动作在当前模型中不可用，待机暂停；请选择一个有效动作。</p>
    <div class="idle-row">
      <div class="idle-text">
        <span class="idle-title">播放待机动作</span>
        <span class="hint">仅暂停待机动作；交互反应和鼠标注视由上方开关控制。</span>
      </div>
      <button
        class="toggle"
        :class="{ on: enabled }"
        :aria-pressed="enabled"
        @click="enabled = !enabled">
        {{ enabled ? '已开启' : '已关闭' }}
      </button>
    </div>

    <div class="idle-row idle-col">
      <label class="idle-label" for="idle-min">
        最短停顿
        <span class="idle-val">{{ (intervalMinMs / 1000).toFixed(0) }}s</span>
      </label>
      <input
        id="idle-min"
        v-model.number="intervalMinMs"
        type="range" min="2000" max="30000" step="500"
        class="slider" :disabled="!enabled" />
    </div>

    <div class="idle-row idle-col">
      <label class="idle-label" for="idle-max">
        最长停顿
        <span class="idle-val">{{ (intervalMaxMs / 1000).toFixed(0) }}s</span>
      </label>
      <input
        id="idle-max"
        v-model.number="intervalMaxMs"
        type="range" min="3000" max="60000" step="500"
        class="slider" :disabled="!enabled" />
    </div>

    <div class="idle-row idle-col">
      <label class="idle-label" for="idle-dur">
        动作时长上限
        <span class="idle-val">{{ (maxDurationMs / 1000).toFixed(1) }}s</span>
      </label>
      <input
        id="idle-dur"
        v-model.number="maxDurationMs"
        type="range" min="1000" max="12000" step="250"
        class="slider" :disabled="!enabled||!!fixedMotion" />
      <span class="hint">
        轮换时跳过超时动作，固定动作不受影响。
      </span>
    </div>

    <p v-if="error" class="idle-err">{{ error }}</p>
    <p v-else-if="manifest" class="hint">
      当前模型 idle 候选：<strong>{{ usable.length }}</strong> 个（共 {{ idlePool.length }} 个）<template v-if="usable.length">
        ·
        {{ usable.map(m => `${m.group}#${m.index} (${fmt(m.durationMs || 0)})`).join('、') }}
      </template>
    </p>
    <p v-if="manifest && !idlePool.length" class="hint">
      该模型没有 idle 类动作 → 待机将保持静止（可在「表现档案」里为它指定动作）。
    </p>
  </div>
</template>

<style scoped>
.idle-card { display: flex; flex-direction: column; gap: 12px; max-width: 760px; }
.idle-actions { display: flex; gap: 8px; flex-shrink: 0; }

.idle-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--card-head);
}
.idle-col { flex-direction: column; align-items: stretch; gap: 6px; }
.idle-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.idle-title { font-size: 13px; font-weight: 600; }
.idle-label { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; }
.idle-val { font-family: ui-monospace, monospace; font-size: 11.5px; color: var(--muted); }
.idle-err { margin: 0; font-size: 12px; color: var(--err); }

.toggle {
  flex-shrink: 0;
  padding: 6px 14px; border-radius: 999px;
  border: 1px solid var(--border); background: transparent;
  color: var(--muted); font-size: 12px; font-family: inherit; cursor: pointer;
}
.toggle.on { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); font-weight: 600; }

.slider { width: 100%; accent-color: var(--accent); }
</style>
