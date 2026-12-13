<script setup lang="ts">
/**
 * 括号功能岛：悬停模型时，功能图标从模型中心由内向外弹出，
 * 左右两列呈 "(" ")" 括号状围绕模型（左列对话类 / 右列系统类）。
 * 图标全部落在窗口两侧的交互余量内，绝不遮挡模型本体。
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { animate } from 'animejs'
import { Icon } from '@iconify/vue'
import {stopObservationLabel, type VisionObservation} from '../../../shared/visionObservation'
import { panelAppearance } from '../../../shared/uiAppearance'
import { useUiAppearance } from '../composables/useUiAppearance'
const ui=useUiAppearance()

interface BracketItem {
  id: string
  icon: string
  title: string
  side: 'left' | 'right'
}

const ITEMS: BracketItem[] = [
  { id: 'chat', icon: 'solar:chat-round-dots-bold', title: '聊天', side: 'left' },
  { id: 'voice', icon: 'solar:microphone-3-bold', title: '语音', side: 'left' },
  { id: 'vision', icon: 'solar:camera-bold', title: '视觉', side: 'left' },
  { id: 'performance', icon: '', title: '歌曲片段演出', side: 'right' },
  { id: 'settings', icon: 'solar:settings-bold', title: '设置', side: 'right' },
  // S51：日记取代原「日志」入口（日志仍在调试台「日志」页 —— 它是排查工具，
  // 不该占功能岛的日常席位；日记是日常功能，放在右列中间最好点）。
  { id: 'diary', icon: 'solar:notebook-bold', title: '日记', side: 'right' },
  { id: 'theme', icon: 'solar:sun-bold', title: '主题', side: 'right' },
  { id: 'netease', icon: 'solar:music-note-bold', title: '打开并连接网易云音乐', side: 'right' },
]

const props = defineProps<{
  open: boolean
  centerX: number // 模型中心（窗口坐标），图标弹出/缩回的原点
  centerY: number
  recording: boolean
  chatActive: boolean
  musicConnecting?: boolean
  visionObservation?:VisionObservation | null
  theme: string
  viewport?:{width:number;height:number}
}>()
const emit = defineEmits<{ (e: 'action', id: string, observationId?: string): void }>()

// 功能岛跟随桌宠本身的日夜切换。预览页与桌宠共用这一套角色色。
const palette = computed(() => panelAppearance(
  { ...ui.settings.value, theme: 'auto' }, 'music', props.theme, ui.resolvedSkin.value,
))

function activate(item: BracketItem, event: MouseEvent) {
  const button = event.currentTarget as HTMLButtonElement
  emit('action', item.id, button.dataset.observation)
}

const render = ref(false)
const rootRef = ref<HTMLElement>()
let anims: Array<{ cancel?: () => void }> = []

const leftItems = ITEMS.filter((i) => i.side === 'left')
const rightItems = ITEMS.filter((i) => i.side === 'right')

function slotTop(index: number, count: number, height: number): number {
  const { size, gap, offsetY } = ui.settings.value.island
  const step = Math.min(Math.max(gap, size + 4), Math.max(0, (height - size - 8) / (count - 1)))
  const columnHeight = size + (count - 1) * step
  const first = Math.max(4, Math.min(height - columnHeight - 4, props.centerY + offsetY - columnHeight / 2))
  return first + index * step
}

function iconOf(item: BracketItem): string {
  if (item.id === 'vision' && props.visionObservation) return 'solar:stop-circle-bold'
  if (item.id === 'theme') return props.theme === 'light' ? 'solar:sun-bold' : 'solar:moon-bold'
  return item.icon
}
function titleOf(item:BracketItem) {
  if (item.id==='vision' && props.visionObservation) return stopObservationLabel(props.visionObservation.kind)
  if (item.id==='netease' && props.musicConnecting) return '正在连接网易云音乐'
  return item.title
}

function styleOf(item: BracketItem): Record<string, string> {
  const list = item.side === 'left' ? leftItems : rightItems
  const p=ui.settings.value.island,size=p.size
  const top = slotTop(list.indexOf(item), list.length, props.viewport?.height ?? innerHeight)
  // 以模型中心为原点，水平偏移 MODEL_GAP 环抱模型（而非钉在窗口边）
  const x = props.centerX + (item.side === 'left' ? -p.distance-size : p.distance)
  return {
    left: `${Math.max(4, Math.min((props.viewport?.width ?? innerWidth) - size - 4, x))}px`,
    top: `${Math.max(4, Math.min((props.viewport?.height ?? innerHeight) - size - 4, top))}px`,
    width: size + 'px',
    height: size + 'px',
    borderRadius: p.radius + '%',
    '--island-alpha': String(p.alpha),
  }
}

function cancelAll(): void {
  for (const a of anims) {
    try { a?.cancel?.() } catch { /* ignore */ }
  }
  anims = []
}

function playIn(resume: boolean): void {
  const els = Array.from(rootRef.value?.querySelectorAll<HTMLElement>('.bm-icon') ?? [])
  anims = els.map((el, i) => {
    // 使用岛内坐标，避免调试台等比缩放或中途反向时将偏移量叠加两次。
    const dx = props.centerX - el.offsetLeft - el.offsetWidth / 2
    const dy = props.centerY - el.offsetTop - el.offsetHeight / 2
    return animate(el, {
      translateX: resume ? 0 : [dx, 0],
      translateY: resume ? 0 : [dy, 0],
      scale: resume ? 1 : [0.2, 1],
      opacity: resume ? 1 : [0, 1],
      duration: ui.settings.value.island.duration,
      ease: 'outBack(1.18)',
      delay: resume ? 0 : i * Math.min(20, ui.settings.value.island.duration * .07),
    })
  })
}

async function playOut(): Promise<void> {
  const els = Array.from(rootRef.value?.querySelectorAll<HTMLElement>('.bm-icon') ?? [])
  if (els.length === 0) return
  const jobs = els.map((el, i) => {
    const dx = props.centerX - el.offsetLeft - el.offsetWidth / 2
    const dy = props.centerY - el.offsetTop - el.offsetHeight / 2
    // 缩回顺序与弹出相反（外侧先回），营造"收回中心"的吸附感
    return animate(el, {
      translateX: dx,
      translateY: dy,
      scale: 0.2,
      opacity: 0,
      duration: ui.settings.value.island.duration*.68,
      ease: 'inQuad',
      delay: (els.length - 1 - i) * Math.min(12, ui.settings.value.island.duration * .04),
    })
  })
  anims = jobs
  await Promise.all(jobs)
}

let animationRevision=0
watch(() => props.open, async (v) => {
  const revision=++animationRevision
  cancelAll()
  if (!ui.settings.value.island.duration || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    rootRef.value?.querySelectorAll<HTMLElement>('.bm-icon').forEach(el => {
      el.style.removeProperty('transform')
      el.style.removeProperty('opacity')
    })
    render.value = v
    return
  }
  if (v) {
    const resume = render.value
    render.value = true
    await nextTick()
    if(revision===animationRevision)playIn(resume)
  } else {
    await playOut()
    if(revision===animationRevision)render.value = false
  }
},{immediate:true})

onBeforeUnmount(() => {
  animationRevision++
  cancelAll()
})
</script>

<template>
  <div v-if="render" ref="rootRef" class="bracket-menu" :style="palette" :data-skin="ui.resolvedSkin.value">
    <button
      v-for="item in ITEMS"
      :key="item.id === 'vision' ? visionObservation?.id ?? item.id : item.id"
      :data-observation="item.id === 'vision' ? visionObservation?.id : undefined"
      class="bm-icon"
      :class="[
        item.side,
        {
          recording: item.id === 'voice' && recording,
          active: (item.id === 'chat' && chatActive) || (item.id==='vision' && !!visionObservation),
        },
      ]"
      :style="styleOf(item)"
      :title="titleOf(item)"
      :aria-label="titleOf(item)"
      :aria-busy="item.id === 'netease' && musicConnecting"
      :disabled="item.id === 'netease' && musicConnecting"
      @click.stop="activate(item, $event)"
    >
      <svg v-if="item.id === 'performance' && ui.resolvedSkin.value === 'cream'"
        viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <path fill="currentColor" d="M2 5h3V3h5v2h4V3h5v2h3v9h-3v3h-3v3h-3v2h-2v-2H8v-3H5v-3H2Z"/>
        <path fill="rgb(var(--panel-rgb))" d="M5 7h4v2H7v2H5Z"/>
      </svg>
      <svg v-else-if="item.id === 'performance'" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <path
          fill="currentColor"
          fill-rule="evenodd"
          d="M9.47 8.52
             C8.2 6.1 9.5 3.25 12 2 14.5 3.25 15.8 6.1 14.53 8.52
             C16.44 6.56 19.55 6.92 21.51 8.91 21.09 11.67 18.79 13.79 16.09 13.33
             C18.54 14.54 19.17 17.61 17.88 20.09 15.12 20.55 12.39 19.01 12 16.3
             C11.61 19.01 8.88 20.55 6.12 20.09 4.83 17.61 5.46 14.54 7.91 13.33
             C5.21 13.79 2.91 11.67 2.49 8.91 4.45 6.92 7.56 6.56 9.47 8.52Z
             M12 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Z"
        />
      </svg>
      <Icon v-else :icon="iconOf(item)" width="20" />
    </button>
  </div>
</template>

<style scoped>
.bracket-menu {
  position: absolute;
  inset: 0;
  z-index: 45;
  pointer-events: none;
}
.bm-icon {
  position: absolute;
  width: 44px;
  height: 44px;
  border-radius: var(--radius-full);
  --island-tint: var(--panel-highlight);
  --island-mix: color-mix(in srgb, var(--island-tint) calc(24% * var(--island-alpha)), transparent);
  box-sizing: border-box;
  padding: 0;
  background-color: rgba(var(--panel-rgb), var(--island-alpha));
  backdrop-filter: blur(14px) saturate(1.2);
  border: 1px solid var(--panel-border);
  color: color-mix(in srgb, var(--panel-text) 75%, var(--panel-accent));
  cursor: pointer;
  display: grid;
  place-items: center;
  pointer-events: auto;
  box-shadow: inset 0 1px 1px #ffffff45, 0 2px 6px #1f143a20;
  transition: background-color 190ms, color 170ms, box-shadow 200ms, border-color 200ms;
  -webkit-app-region: no-drag;
}
.bm-icon svg {
  width: 49%;
  height: 49%;
  transition: transform 270ms cubic-bezier(.2, .8, .25, 1.4);
}
.bm-icon:not(.active, .recording):hover:enabled, .bm-icon:not(.active, .recording):focus-visible {
  color: var(--panel-accent);
  background-color: rgb(var(--panel-rgb));
  border-color: var(--panel-accent);
  box-shadow: 0 3px 11px var(--island-mix);
}
.bm-icon:focus-visible { outline: 2px solid var(--panel-accent); outline-offset: 1px; }
.bm-icon:hover:enabled svg { transform: translateY(-1px) scale(1.1); }
.bm-icon:active:enabled svg { transform: scale(.88); }
.bm-icon.active, .bm-icon.recording {
  color: rgb(var(--panel-rgb));
  background-color: var(--panel-accent);
  border-color: rgb(var(--panel-rgb));
}
.bm-icon.active::after, .bm-icon.recording::after {
  content: "";
  position: absolute;
  pointer-events: none;
  right: 5%;
  top: 3%;
  width: 16%;
  height: 16%;
  background: var(--island-tint);
  box-shadow: 0 0 0 1px rgb(var(--panel-rgb));
  border-radius: 50%;
}
.bracket-menu[data-skin='cream'] .bm-icon.active::after { border-radius: 1px; }
.bm-icon:disabled { cursor: wait; }
.bm-icon.recording {
  --island-tint: var(--rec-color, #ef4444);
  background-color: var(--island-tint);
}
@media (prefers-reduced-motion: no-preference) {
  .bm-icon.recording { animation: bm-pulse-rec 1.5s ease-in-out infinite; }
}
@media (prefers-reduced-motion: reduce) {
  .bm-icon, .bm-icon svg { transition: none; }
  .bm-icon:hover:enabled svg { transform: none; }
}
@keyframes bm-pulse-rec {
  0%, 100% { box-shadow: 0 0 0 0 var(--island-mix); }
  50% { box-shadow: 0 0 0 5px transparent; }
}
</style>
