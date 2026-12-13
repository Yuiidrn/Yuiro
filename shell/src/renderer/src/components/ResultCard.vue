<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import CharacterMotif from './CharacterMotif.vue'
import type { ClientPlayback, MusicNotice, MusicQueueAction, MusicRecovery, NativeQueueMode } from '../../../shared/detachedUi'
import { songCandidates } from '../utils/musicQueue'
import { useUiAppearance } from '../composables/useUiAppearance'
import {
  resultCardCssVars,
  useResultCardPref,
  type ResultCardItem,
  type ResultCardSide,
} from '../composables/useResultCardPref'

/**
 * 桌宠「结果卡」—— 歌单雷达 / 搜索候选 / 歌曲列表的可视化卡片。
 *
 * 这些列表原本只躺在工具返回的 JSON 里，屏幕上什么都不显示，
 * 用户只能听到一句"已经推荐了"，无从知道具体推荐了什么；现在渲染成一张
 * 可点选的卡片（点一下 = 播放这一条）。
 *
 * 定位基准与 SpeechCloud（回复气泡）对称：
 *   回复气泡 —— 模型头部**右侧**（锚点 0.72），从锚点向右铺开；
 *   结果卡   —— 模型头部**左侧**（锚点 0.28 = 0.72 的镜像），从锚点向左铺开。
 * 两者共用同一纵向锚点（0.14 ≈ 眉眼高度），于是分居头部左右、同一高度带，
 * 都贴在模型躯干之外 → 不遮挡模型，且左右留白平衡。
 *
 * 位置与尺寸都可在调试台「UI」页实时调（useResultCardPref，跨窗口共享）。
 */
const props = defineProps<{
  /** 卡片标题（如"歌单雷达"） */
  title: string
  /** 条目列表 */
  items: ResultCardItem[]
  /** 模型在窗口中的包围盒（client 坐标）；卡片据此定位 */
  rect: { left: number; top: number; width: number; height: number } | null
  /** S51：卡片类型 —— `source` 表示联网检索来源（渲染成"标题 + 域名"，点击打开浏览器） */
  kind?: string
  motif?: import('../../../shared/outfits').ReplyMotif
  detached?: boolean
  playback?: ClientPlayback | null
  busy?: boolean
  musicNotice?: MusicNotice | null
}>()

const emit = defineEmits<{ pick: [item: ResultCardItem]; official: [item: ResultCardItem]; client:[item:ResultCardItem]; control:[action:'pause'|'resume'|'like'|'unlike']; queue:[action:MusicQueueAction|NativeQueueMode]; recover:[action:MusicRecovery] }>()

/* ════════════════════════════════════════════════════════════════
 * ① 位置锚点（与 SpeechCloud 刻意保持镜像关系，改一边记得看另一边）
 * ════════════════════════════════════════════════════════════════ */

/** 锚点横向位置：模型宽度的几成处。右侧 0.72 = 回复气泡的锚点。 */
const ANCHOR_X: Record<ResultCardSide, number> = { left: 0.28, right: 0.72 }

/** 锚点纵向位置：与回复气泡同一高度带（0.14 ≈ 眉/眼高度）。 */
const ANCHOR_Y = 0.14

/** 距窗口边缘的最小留白（px） */
const EDGE = 6

/* ════════════════════════════════════════════════════════════════ */

// 外观偏好（左右 / 微调 / 宽度 / 不透明度）来自调试台「UI」页，跨窗口共享
const { side, offsetX, offsetY, maxWidth, alpha } = useResultCardPref()
const ui=useUiAppearance()
const queue = computed(() => props.kind === 'song' ? songCandidates(props.items) : [])
const currentIndex = computed(() => queue.value.findIndex(item => String(item.song_id) === props.playback?.song_id))
const daily = computed(() => props.items.some(item => item.source === 'netease_client_daily'))

const anchorX = computed(() => {
  const r = props.rect
  if (!r) return window.innerWidth / 2
  return r.left + r.width * ANCHOR_X[side.value] + offsetX.value
})

const anchorY = computed(() => {
  const r = props.rect
  if (!r) return window.innerHeight * 0.2
  return r.top + r.height * ANCHOR_Y + offsetY.value
})

const cardRef = ref<HTMLDivElement>()
const boxW = ref(0)
const boxH = ref(0)
/** 量到真实尺寸后才淡入 —— 否则首帧会用 0 尺寸定位，卡片先闪一下再跳位 */
const measured = ref(false)

async function measure(): Promise<void> {
  await nextTick()
  boxW.value = cardRef.value?.offsetWidth ?? 0
  boxH.value = cardRef.value?.offsetHeight ?? 0
  measured.value = true
}

watch([() => props.items, () => side.value, () => maxWidth.value], measure, { immediate: true })

const style = computed(() => {
  const appearance={...ui.style(props.kind==='source'?'source':'music'),...resultCardCssVars(maxWidth.value,alpha.value),'--rc-bg':`rgba(var(--panel-rgb), ${alpha.value})`}
  if(props.detached)return { ...appearance, position:'relative' as const,left:'0',top:'0',maxWidth:'none',width:'100%',maxHeight:'var(--panel-height)',boxShadow:'none' }
  const w = boxW.value
  const h = boxH.value
  const winW = window.innerWidth
  const winH = window.innerHeight
  if (!measured.value || !w || !h) return { visibility: 'hidden' as const }

  // 横向：默认贴模型左侧、从锚点向左铺开（镜像 SpeechCloud 的「向右铺开」）
  const rawLeft = side.value === 'left'
    ? anchorX.value - w * 0.92
    : anchorX.value - w * 0.08
  const left = Math.min(Math.max(rawLeft, EDGE), Math.max(EDGE, winW - w - EDGE))

  // 纵向：锚点作为卡片垂直中心（与回复气泡同高），只做窗口内夹紧
  const rawTop = anchorY.value - h / 2
  const top = Math.min(Math.max(rawTop, EDGE), Math.max(EDGE, winH - h - EDGE))

  // 内联 CSS 变量覆盖 <style> 里的默认值，从而让调试台调参实时生效
  return {
    ...appearance,
    left: `${left}px`,
    top: `${top}px`,
  }
})

/** 朝向模型那一侧的圆角收小，形成指向模型的"尖端"（左侧卡片 → 右下角） */
const tipRight = computed(() => side.value === 'left')

/**
 * S51：来源卡展示**域名**而非完整 URL —— 用户靠域名判断可信度，
 * 一长串带 query 的链接反而看不清。完整链接在点击时交给系统浏览器。
 */
function hostOf(url?: string): string {
  try {
    return new URL(String(url ?? '')).host
  } catch {
    return String(url ?? '')
  }
}
</script>

<template>
  <div
    ref="cardRef"
    class="result-card"
    :class="{ 'tip-right': tipRight, 'rc-music': kind === 'song', detached }"
    :style="style">
    <div class="rc-head" :title="title">
      <CharacterMotif :motif="motif" class="rc-mark" :skin="ui.resolvedSkin.value" />
      <span>{{ title }}</span>
    </div>
    <div v-if="playback" class="rc-playback">
      <span v-if="playback.status === 'playing'" class="rc-level" aria-hidden="true"><i/><i/><i/></span>
      <div class="rc-track"><span class="rc-name" :title="playback.name">{{ playback.name }}</span><small class="rc-name" :title="playback.playlist_name || undefined">{{ playback.status==='playing'?'播放中':'已暂停' }}{{ playback.playlist_name ? ` · ${playback.playlist_name}` : '' }}</small></div>
      <button class="rc-icon rc-control" :disabled="busy" :title="playback.status==='playing'?'暂停':'继续'" :aria-label="playback.status==='playing'?'暂停':'继续'" @click="emit('control',playback.status==='playing'?'pause':'resume')"><Icon :icon="playback.status==='playing'?'solar:pause-bold':'solar:play-bold'" width="16" /></button>
      <button v-if="typeof playback.liked==='boolean'" class="rc-icon rc-favorite" :disabled="busy" :title="playback.liked?'取消喜欢':'喜欢'" :aria-label="playback.liked?'取消喜欢':'喜欢'" :aria-pressed="playback.liked" @click="emit('control',playback.liked?'unlike':'like')"><Icon :icon="playback.liked?'solar:heart-bold':'solar:heart-linear'" width="16" /></button>
    </div>
    <div v-if="musicNotice" class="rc-notice" role="status">
      <span>{{ musicNotice.text }}</span>
      <button v-if="musicNotice.recovery" class="rc-official" :disabled="busy" @click="emit('recover', musicNotice.recovery)">{{ musicNotice.recovery==='connect'?'打开并连接网易云':'同步账号歌单' }}</button>
    </div>
    <div v-if="playback?.playlist_id" class="rc-toolbar">
      <span class="rc-meta">{{ busy ? '正在确认…' : playback.mode==='playRandom' ? '随机续播' : playback.mode==='playCycle' ? '列表循环' : '选择续播模式' }}</span>
      <button class="rc-icon" title="列表循环" aria-label="列表循环" :aria-pressed="playback.mode==='playCycle'" :disabled="busy" @click="emit('queue','queue_loop')"><Icon icon="solar:repeat-bold" width="16" /></button>
      <button class="rc-icon" title="随机循环" aria-label="随机循环" :aria-pressed="playback.mode==='playRandom'" :disabled="busy" @click="emit('queue','shuffle_loop')"><Icon icon="solar:shuffle-bold" width="16" /></button>
    </div>
    <div v-if="queue.length" class="rc-toolbar">
      <span class="rc-meta" role="status">{{ busy ? '正在确认…' : `${queue.length} 首${daily ? ' · 日推' : ''}` }}</span>
      <button class="rc-icon" title="上一首" aria-label="上一首" :disabled="busy || currentIndex<=0" @click="emit('queue','previous')"><Icon icon="solar:skip-previous-bold" width="16" /></button>
      <button class="rc-icon" title="下一首" aria-label="下一首" :disabled="busy || currentIndex>=queue.length-1" @click="emit('queue','next')"><Icon icon="solar:skip-next-bold" width="16" /></button>
      <button class="rc-icon rc-random" title="从列表随机播放" aria-label="从列表随机播放" :disabled="busy || queue.length<2" @click="emit('queue','shuffle')"><Icon icon="solar:shuffle-bold" width="16" /></button>
      <button class="rc-icon" title="保存为本地歌单" aria-label="保存为本地歌单" :disabled="busy" @click="emit('queue','save_queue')"><Icon icon="solar:bookmark-bold" width="16" /></button>
    </div>
    <ul class="rc-list">
      <template v-if="kind==='song'">
        <li v-for="(it,i) in queue" :key="String(it.song_id)" class="rc-song-row" :class="{current:i===currentIndex}">
          <button class="rc-song-main rc-client" :disabled="busy" :title="`播放 ${it.name}`" @click="emit('client',it)">
            <span class="rc-index">{{ String(i+1).padStart(2,'0') }}</span>
            <span class="rc-track"><span class="rc-name">{{ it.name }}</span><span class="rc-sub">{{ it.artist }}</span></span>
            <Icon icon="solar:play-bold" width="13" />
          </button>
          <button v-if="ui.settings.value.results.showOfficialPage" class="rc-icon" title="打开官方歌曲页" aria-label="打开官方歌曲页" @click="emit('official',it)"><Icon icon="solar:link-bold" width="15" /></button>
        </li>
      </template>
      <template v-else-if="kind==='playlist'">
        <li v-for="it in items" :key="it.playlist_id" class="rc-song-row">
          <button class="rc-song-main" :disabled="busy" :title="`播放歌单 ${it.name}`" @click="emit('pick',it)">
            <Icon icon="solar:music-notes-bold" width="16" />
            <span class="rc-name rc-track">{{ it.name }}</span>
            <Icon icon="solar:play-bold" width="14" />
          </button>
        </li>
      </template>
      <template v-else>
      <!-- 条目可点 —— 点一下等于说"播放这个"，省掉用户复述名字 -->
      <li
        v-for="(it, i) in items"
        :key="i"
        class="rc-item"
        :class="{ 'rc-source': kind === 'source' }"
        :role="kind === 'source' ? 'link' : 'button'"
        tabindex="0"
        @keydown.enter="emit('pick', it)"
        @click="emit('pick', it)">
        <!-- S51：来源卡 —— 标题 + 域名（点开由父组件交给系统浏览器） -->
        <template v-if="kind === 'source'">
          <span class="rc-name">{{ it.title || it.url }}</span>
          <span class="rc-sub" :title="hostOf(it.url)">{{ hostOf(it.url) }}</span>
          <span v-if="it.snippet" class="rc-snippet">{{ it.snippet }}</span>
          <time v-if="ui.settings.value.source.showDate" class="rc-date" :datetime="it.published_at || undefined">{{ it.published_at ? it.published_at.slice(0, 10) : '发布时间未知' }}</time>
        </template>
        <template v-else>
          <div class="rc-song">
            <span class="rc-name">{{ it.name }}</span>
            <span class="rc-sub">{{ it.artist || (it.track_count ? it.track_count + ' 首' : '') }}</span>
            <span v-if="it.song_id&&ui.settings.value.results.showAvailableNote" class="rc-rights">由网易云客户端按当前账号权益播放</span>
            <div v-if="it.song_id && kind!=='playlist'" class="rc-players" :class="{stacked:ui.settings.value.results.stackPlayers}">
              <button class="rc-official rc-client" :disabled="busy" @click.stop="emit('client',it)" @keydown.enter.stop>网易云播放</button>
            </div>
            <button v-if="it.song_id&&ui.settings.value.results.showOfficialPage" class="rc-official" @click.stop="emit('official', it)" @keydown.enter.stop.prevent="emit('official', it)">打开官方歌曲页</button>
          </div>
        </template>
      </li>
      </template>
    </ul>
    <p v-if="queue.length && ui.settings.value.results.showAvailableNote" class="rc-meta rc-foot">按网易云账号权益播放</p>
  </div>
</template>

<style scoped>
.rc-players { display:flex;flex-wrap:wrap;gap:4px; }
.rc-players.stacked{flex-direction:column}.rc-players.stacked button{align-self:stretch;text-align:left}
.rc-playback,.rc-toolbar { display:flex;align-items:center;gap:3px;min-width:0; }
.rc-playback {
  padding: 6px 5px;
  gap: 4px;
  border-radius: 12px;
  background: var(--row-wash);
  border: 1px solid var(--row-line);
}
.rc-level { display: flex; align-items: center; gap: 2px; flex: none; margin: 0 3px; }
.rc-level i {
  width: 2px;
  height: 13px;
  border-radius: 2px;
  background: var(--panel-accent);
  animation: rc-play .72s ease-in-out infinite alternate;
}
.rc-level i:nth-child(2) { height: 19px; animation-delay: -.52s; background: var(--panel-highlight); }
.rc-level i:nth-child(3) { height: 10px; animation-delay: -.3s; }
@keyframes rc-play { to { transform: scaleY(.35); } }
.rc-notice { display:grid;gap:4px;padding:6px 4px;overflow-wrap:anywhere;font-size:.92em }
.rc-toolbar { min-height: 32px; flex-wrap: wrap; row-gap: 2px; }
.rc-toolbar + .rc-toolbar { border-top: 1px solid var(--row-line); }
.rc-toolbar > .rc-meta { flex: 1 0 4em; }
.rc-track { display:grid;grid-template-columns:minmax(0,1fr);flex:1;min-width:0;line-height:1.35;text-align:left }
.rc-track small,.rc-meta,.rc-index { opacity:.72;font-size:.82em }
.rc-meta { flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap }
.rc-head { display:flex;align-items:center;gap:6px;padding-right:22px }
.rc-head span { overflow:hidden;text-overflow:ellipsis;white-space:nowrap }
.rc-head .rc-mark { width: min(24%, 49px); }
.rc-head .rc-mark:not([data-motif=heart]) { width:17px }
.rc-song-row { display: flex; align-items: center; border-radius: 9px; transition: background-color 170ms; }
.rc-song-row + .rc-song-row, .rc-source + .rc-source { margin-top: 2px; }
.rc-song-row.current { background: var(--row-wash); box-shadow: inset 2px 0 var(--panel-accent); }
.rc-song-row.current :is(.rc-index, .rc-name) { color: var(--panel-accent); font-weight: 650; opacity: 1; }
.rc-song-main,.rc-icon { font:inherit;color:inherit;border:0;background:transparent;cursor:pointer }
.rc-song-main { display:flex;align-items:center;flex:1;min-width:0;gap:6px;padding:var(--panel-row,6px) 4px;border-radius:9px }
.rc-song-main > svg { flex:none;color:var(--panel-accent) }
.rc-icon { display:grid;place-items:center;flex:none;width:24px;height:26px;border-radius:6px;padding:0;color:var(--panel-accent) }
.rc-icon, .rc-official {
  transition: transform 180ms ease-out, background-color 180ms, color 180ms;
}
.rc-icon[aria-pressed="true"] { color: rgb(var(--panel-rgb)); background: var(--panel-accent); }
.rc-icon.rc-favorite[aria-pressed="true"] { color: var(--panel-accent); background: var(--row-pressed); }
.rc-icon.rc-control { border-radius: 50%; color: rgb(var(--panel-rgb)); background: var(--panel-accent); }
.rc-icon:hover:enabled, .rc-official:hover:enabled { transform: translateY(-1px); box-shadow: 0 0 0 1px var(--panel-border); }
.rc-icon:active:enabled, .rc-official:active:enabled { transform: scale(.91); }
.rc-song-row:has(.rc-song-main:hover:enabled) { background: var(--row-pressed); }
.result-card :is(button, [tabindex]):focus-visible { outline: 2px solid var(--panel-accent); outline-offset: -2px; }
.rc-icon:disabled,.rc-song-main:disabled { opacity:.43;cursor:default }
.rc-index { font-variant-numeric:tabular-nums }
.rc-foot { margin:6px 0 0 }
.rc-music.detached { container: music / inline-size; }
.rc-official:disabled { opacity:.5;cursor:wait; }
.rc-item.rc-source {
  flex-direction: column;
  align-items: stretch;
  overflow-wrap: anywhere;
  gap: 4px;
  padding: calc(var(--panel-row, 6px) + 2px) 6px;
  border-top: 1px solid var(--row-line);
}
.rc-source .rc-name { white-space: normal; font-weight: 600; }
.rc-snippet { font-size: 1em; line-height: inherit; display: -webkit-box; -webkit-line-clamp: var(--source-lines,3); -webkit-box-orient: vertical; overflow: hidden; }
.rc-date { font-size: .86em; opacity: .78; font-variant-numeric: tabular-nums; }
.rc-source .rc-sub { color: var(--panel-accent); opacity: 1; }
.rc-song { display:flex;flex-direction:column;gap:4px;min-width:0;width:100%; }
.rc-song .rc-name { white-space:normal; }
.rc-rights { font-size:.92em;line-height:1.4;opacity:.75; }
.rc-official { align-self:flex-start;border:1px solid var(--panel-border);border-radius:8px;background:transparent;color:var(--panel-accent);cursor:pointer;font:inherit;padding:3px 6px; }
/* 字号、行距、透明度和圆角均继承调试台面板偏好。 */
.result-card {
  --rc-bg: rgba(var(--panel-rgb), 0.92);
  --rc-max-w: 224px;

  position: absolute;
  z-index: 20;
  /* 平时不挡模型、不吃鼠标事件；自身可点选，故这里是 auto */
  pointer-events: auto;
  max-width: min(46vw, var(--rc-max-w));
  max-height: 46vh;
  overflow-y: auto;
  box-sizing:border-box;
  padding: var(--panel-padding,12px);
  border-radius: var(--panel-radius,16px);
  background: var(--rc-bg);
  -webkit-backdrop-filter: blur(10px) saturate(1.1);
  backdrop-filter: blur(10px) saturate(1.1);
  border: 1px solid var(--panel-border);
  --row-wash: color-mix(in srgb, var(--panel-accent) 10%, transparent);
  --row-line: color-mix(in srgb, var(--panel-border) 56%, transparent);
  --row-pressed: color-mix(in srgb, var(--panel-accent) 20%, transparent);
  box-shadow: 0 4px 14px #21163a20;
  scrollbar-width: thin;
  scrollbar-color: var(--panel-border) transparent;
  color: var(--panel-text);
  font-size: var(--panel-font,12px);
  line-height: var(--panel-line,1.5);
  animation: rc-in 230ms var(--ease-out, ease-out);
}

.result-card.tip-right { transform-origin: center right; }

@keyframes rc-in {
  from { opacity: 0; transform: scale(0.94); }
  to { opacity: 1; transform: scale(1); }
}

.rc-head {
  margin: 1px 0 7px;
  font-weight: 650;
  font-size: 1.06em;
  letter-spacing: .04em;
  color: var(--panel-accent);
}

.rc-list { margin: 0; padding: 0; list-style: none; }

.rc-item {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  padding: var(--panel-row,6px) 6px;
  border-radius: 10px;
  cursor: pointer;
  transition: background-color 160ms;
}
.rc-item:hover { background: var(--row-wash); }
.rc-item:active { background: var(--row-pressed); }

.rc-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rc-sub {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
  font-size: .92em;
  opacity: .75;
}
@container music (max-width: 176px) {
  .rc-level { display: none; }
  .rc-playback { gap: 1px; padding-inline: 3px; }
  .rc-song-main { gap: 4px; }
  .rc-toolbar .rc-icon { width: 22px; }
  .rc-toolbar:has(.rc-random) .rc-meta { flex-basis: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  .result-card, .rc-level i { animation: none; }
  .rc-icon, .rc-official, .rc-song-row, .rc-item { transition: none; }
}
</style>
