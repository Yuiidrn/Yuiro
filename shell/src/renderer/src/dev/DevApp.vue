<script setup lang="ts">
import {useLocalStorage} from '@vueuse/core'
import {SONG_LIST_X, SONG_LIST_Y} from '../avatar/songArtwork'
import { watchSpeechSettings } from '../utils/speechSettingsSignal'
import AppearanceStudio from './components/AppearanceStudio.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { useConfigStore } from './stores/config'
import { useStatusStore } from './stores/status'
import { useLogStore } from './stores/logs'
import ConsoleOverview from './components/ConsoleOverview.vue'
import ConsoleMark from './components/ConsoleMark.vue'
import SettingsFinder from './components/SettingsFinder.vue'
import type { Destination } from './settingsSearch'
import { roleModelPath } from '../../../shared/roleModels'
import { consoleRole } from './consoleTheme'
import SectionForm from './components/SectionForm.vue'
import ProviderCard from './components/ProviderCard.vue'
import LogViewer from './components/LogViewer.vue'
import VoiceDebug from './components/VoiceDebug.vue'
import PersonaForm from './components/PersonaForm.vue'
import CharacterPicker from './components/CharacterPicker.vue'
import VoicePicker from './components/VoicePicker.vue'
import MemoryManager from './components/MemoryManager.vue'
import MemoryInsights from './components/MemoryInsights.vue'
import VisionPanel from './components/VisionPanel.vue'
import DiaryPanel from './components/DiaryPanel.vue'
import SearchStatus from './components/SearchStatus.vue'
import KnowledgePanel from './components/KnowledgePanel.vue'
import TaskPanel from './components/TaskPanel.vue'
import BaselinePanel from './components/BaselinePanel.vue'
import LiveNumber from './components/LiveNumber.vue'
import UiRange from './components/UiRange.vue'
import DetachedUiSettings from './components/DetachedUiSettings.vue'
import { useUiAppearance } from '../composables/useUiAppearance'
import FadeOnHoverNotice from '../components/FadeOnHoverNotice.vue'
import { useFadeOnHoverPref } from '../composables/useFadeOnHoverPref'
import { useContourPref } from '../composables/useContourPref'
import { useChatDockPref } from '../composables/useChatDockPref'
import { DEV_TABS, TAB_ITEMS, PAGE_LINKS, initialTab, TAB_SECTIONS, type DevTab } from './configCatalog'

const songListX = useLocalStorage(SONG_LIST_X,0)
const songListY = useLocalStorage(SONG_LIST_Y,0)
const configStore = useConfigStore()
const characterUi=useUiAppearance()
watch(()=>configStore.character?.active_id,id=>{if(id)characterUi.setCharacter(id)},{immediate:true})
const contourPref = useContourPref()
const statusStore = useStatusStore()
const logStore = useLogStore()

function onCharacterStorage(event: StorageEvent): void {
  if (event.key === 'yuiro-active-character' && !configStore.switching) void configStore.load()
}
let offSpeechSettings:(()=>void)|null=null
onMounted(() => {
  window.addEventListener('storage', onCharacterStorage)
  offSpeechSettings=watchSpeechSettings(()=>configStore.character?.active_id||'',()=>{
    if(!configStore.hasDraftChanges&&!configStore.saving&&!configStore.switching)void configStore.load()
  })
})
onBeforeUnmount(() => {window.removeEventListener('storage', onCharacterStorage);offSpeechSettings?.()})

const role = computed(() => consoleRole(configStore.character?.active_id))
const edition = computed(() => `${configStore.character?.active_id}:${configStore.character?.revision}`)
const searchStatus = ref<InstanceType<typeof SearchStatus>>()
const content = ref<HTMLElement>()
const nav = ref<HTMLElement>()
const memoryOwner = ref<InstanceType<typeof SectionForm>>()
const forms = ref<InstanceType<typeof SectionForm>[]>([])

/* ---------------------------------------------------------------------------
 * 主题：调试台明暗偏好，按角色保存；旧全局值只用于首次迁移
 * ------------------------------------------------------------------------- */
type Theme = 'light' | 'dark'
const classicRoles = useLocalStorage<Record<string,boolean>>('yuiro-console-classic-v1', {})
const classic = computed(() => role.value !== 'neutral' && (classicRoles.value?.[role.value] ?? role.value === 'hiyori') === true)
const paletteLabel = computed(() => {
  const hotaru = role.value === 'hotaru'
  const next = classic.value ? (hotaru ? '纯白' : '粉蓝') : (hotaru ? '墨绿' : '奶黄白')
  return '调试台切换至' + next
})
function togglePalette() {
  if (role.value !== 'neutral') classicRoles.value = {...classicRoles.value, [role.value]: !classic.value}
}
const THEME_KEY = 'yuiro-dev-theme'
function savedTheme(id: string): Theme {
  const saved = localStorage.getItem(THEME_KEY + ':' + id) ?? localStorage.getItem(THEME_KEY)
  return saved === 'dark' ? 'dark' : 'light'
}
const theme = ref<Theme>(savedTheme(role.value))
watch(role, id => { theme.value = savedTheme(id) }, { flush: 'sync' })
watch(theme, t => {
  document.documentElement.dataset.theme = t
  if (role.value !== 'neutral') localStorage.setItem(THEME_KEY + ':' + role.value, t)
}, { immediate: true })
function toggleTheme(): void {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
}

/* ---------------------------------------------------------------------------
 * 分组折叠：低频分组（「系统与调试」）默认折起，保持侧栏轻便
 * ------------------------------------------------------------------------- */
const NAV_STATE_KEY = 'yuiro-dev-nav-collapsed'

/** 分组折叠状态：记住上次的展开/收起，避免每次启动都重新点开。 */
function loadCollapsedGroups(): Record<string, boolean> {
  const base = Object.fromEntries(
    DEV_TABS.map((g) => [g.title, !!g.collapsedByDefault]),
  ) as Record<string, boolean>
  try {
    const saved = JSON.parse(localStorage.getItem(NAV_STATE_KEY) ?? '{}') as Record<string, boolean>
    for (const g of DEV_TABS) {
      if (typeof saved[g.title] === 'boolean') base[g.title] = saved[g.title]
    }
  } catch { /* 脏数据 → 用默认折叠状态 */ }
  return base
}

const collapsedGroups = reactive<Record<string, boolean>>(loadCollapsedGroups())

watch(collapsedGroups, () => {
  try { localStorage.setItem(NAV_STATE_KEY, JSON.stringify(collapsedGroups)) } catch { /* ignore */ }
})

async function toggleGroup(title: string, event: Event) {
  const button = event.currentTarget as HTMLElement
  collapsedGroups[title] = !collapsedGroups[title]
  await nextTick()
  if (!collapsedGroups[title]) button.parentElement?.scrollIntoView({ block:'nearest' })
}

/* ---------------------------------------------------------------------------
 * 页面切换
 * ------------------------------------------------------------------------- */
const active = ref<DevTab>(initialTab(new URLSearchParams(location.search).get('section')))
const activeItem = computed(() => TAB_ITEMS.find(i => i.key === active.value)!)
const links = computed(() => PAGE_LINKS[active.value])
// 记忆资料会异步撑高页面，桌宠预览占据整块画布。这两页分栏显示；
// 常规表单保持连续，允许跨卡比对参数。
const part = ref('')
const grouped = computed(() => active.value === 'memory' || active.value === 'ui')
const selectedPart = computed(() => part.value || Object.keys(links.value ?? {})[0])
const activeSections = computed(() => TAB_SECTIONS[active.value] ?? [])
const engineOnline = computed(() => !statusStore.error && statusStore.status !== null)
const activeGroup = computed(() => DEV_TABS.find(g => g.items.includes(activeItem.value)))

let offVision: (() => void) | undefined
onMounted(() => {
  offVision = window.yuiro?.onOpenVision?.(() => switchTab('vision'))
})
onBeforeUnmount(() => offVision?.())
watch(active, () => {
  part.value = ''
  const title = activeGroup.value?.title
  if (title) collapsedGroups[title] = false
  content.value?.scrollTo(0, 0)
  nextTick(() => nav.value?.querySelector('.active')?.scrollIntoView({ block: 'nearest' }))
}, { immediate: true })

watch(() => configStore.character, (current, previous) => {
  if (!previous || (current?.active_id === previous.active_id && current?.revision === previous.revision)) return
  configStore.hasDraftChanges = false
  statusStore.status = null
  void statusStore.refresh()
})

function discardEdits(): boolean {
  if (configStore.saving || configStore.switching) return false
  if (!configStore.hasDraftChanges) return true
  if (!window.confirm('放弃当前页未保存的编辑？')) return false
  configStore.hasDraftChanges = false
  return true
}
async function refreshAll(): Promise<void> {
  if (!discardEdits()) return
  configStore.saveError = ''
  await Promise.all([statusStore.refresh(), configStore.load()])
  if (active.value === 'logs') await logStore.refresh()
  if (active.value === 'ui') await loadLayout()
  if (active.value === 'search') await searchStatus.value?.refresh()
}

/* ---------------------------------------------------------------------------
 * 桌宠主题
 *
 * 与 pet 窗口共用同一个 localStorage 键（'yuiro-theme'，pet 窗口的 useTheme 读写它）。
 * 写入后 pet 窗口会收到 storage 事件并即时跟随 —— 该事件只在「别的窗口」触发，
 * 所以两边各监听一次即可双向同步。
 * ------------------------------------------------------------------------- */
const PET_THEME_KEY = 'yuiro-theme'
type PetTheme = 'light' | 'dark'
const petTheme = ref<PetTheme>((localStorage.getItem(PET_THEME_KEY) as PetTheme | null) ?? 'light')

function setPetTheme(t: PetTheme): void {
  petTheme.value = t
  useUiAppearance().petTheme.value=t
  try { localStorage.setItem(PET_THEME_KEY, t) } catch { /* 私隐模式等场景忽略 */ }
}

function onPetThemeStorage(e: StorageEvent): void {
  if (e.key !== PET_THEME_KEY) return
  if (e.newValue === 'light' || e.newValue === 'dark') petTheme.value = e.newValue
}

onMounted(() => {
  void refreshAll()
  window.addEventListener('storage', onPetThemeStorage)
})

onBeforeUnmount(() => {
  window.removeEventListener('storage', onPetThemeStorage)
})

function switchTab(t: DevTab) {
  if (t === active.value) return true
  if (!discardEdits()) return false
  configStore.saveError = ''
  active.value = t
  if (t === 'overview') void statusStore.refresh()
  if (t === 'logs') void logStore.refresh()
  if (t === 'ui') void loadLayout()
  if (TAB_SECTIONS[t] && !configStore.loading) void configStore.load()
  return true
}

async function navigate({ tab, anchor, field }: Destination) {
  if (!switchTab(tab)) return
  const start = edition.value
  await nextTick()
  if (anchor && grouped.value) {
    part.value = anchor === 'persona' ? 'memory' : anchor
    if (tab === 'ui' && anchor === 'layout') void loadLayout()
    content.value?.scrollTo(0, 0)
    await nextTick()
  }
  if (anchor) {
    const form = anchor === 'persona' ? memoryOwner.value : forms.value.find(f => f.$props.section === anchor)
    form?.reveal(field ?? '')
    await nextTick()
  }
  await new Promise(requestAnimationFrame)
  if (active.value !== tab || start !== edition.value) return
  const root = content.value
  const section = anchor ? root?.querySelector<HTMLElement>('#part-' + CSS.escape(anchor)) : root
  const target = field ? section?.querySelector<HTMLElement>('[data-field="' + CSS.escape(field) + '"]') : section
  if (!field && (!anchor || grouped.value)) return
  const el = target ?? section
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
  // 搜索命中时直接对准输入框，浏览器可在异步面板撑开后继续保持焦点锚定。
  el?.scrollIntoView({ behavior: reduced || field ? 'instant' : 'smooth', block: field ? 'center' : 'start' })
  if (field) {
    el?.querySelector<HTMLElement>('input,select,textarea,[role="switch"]')?.focus({preventScroll:true})
    if (!reduced) {
      el?.animate([{ backgroundColor: 'var(--accent-soft)' }, { backgroundColor: 'transparent' }], 1300)
    }
  }
}

/* ---------------------------------------------------------------------------
 * 桌宠窗口几何（「UI」页）
 *
 * 约定：本页所有调整都是**热重载** —— 输入有效值即生效，没有"保存 / 应用"按钮。
 * 窗口几何的真相源在主进程（petLayout 落盘），所以这里提交后要回读一次：
 * 主进程会把越界值夹紧，回读才能让输入框显示真实生效值。
 * ------------------------------------------------------------------------- */
const layout = reactive({ width: 420, height: 560, fillRatio: 0.55, xOffset: 0, yOffset: 0.45 })
const layoutApplied = ref(false)
let layoutFlashTimer = 0

/** 锁定窗口宽高比：拖一边时另一边按比例跟随（比例在"开启锁定"那一刻捕获）。 */
const lockRatio = useLocalStorage('yuiro-layout-lock-ratio',false)
let lockedRatio = 1

function toggleLockRatio(on: boolean): void {
  lockRatio.value = on
  if (on && layout.height > 0) lockedRatio = layout.width / layout.height
}

// 输入值比旧的异步回读优先，避免上次的夹紧结果覆盖下一次输入。
let layoutRevision = 0
let rafId = 0
let saveTimer = 0
const layoutError = ref('')

async function loadLayout(): Promise<void> {
  flushLayout()
  const revision = ++layoutRevision
  try {
    const l = await window.yuiro.getPetLayout()
    if (revision !== layoutRevision) return
    Object.assign(layout, l)
    if (lockRatio.value && l.height > 0) lockedRatio = l.width / l.height
    layoutError.value = ''
  } catch {
    if (revision === layoutRevision) layoutError.value = '读取布局失败'
  }
}

// 拖动按帧预览，停止输入后即使没有 change 也会保存。切页、松手、关闭窗口立即提交。
function scheduleLayoutCommit(): void {
  ++layoutRevision
  if (!rafId) rafId = requestAnimationFrame(() => {
    rafId = 0
    void pushLayout(false)
  })
  clearTimeout(saveTimer)
  saveTimer = window.setTimeout(commitLayout, 150)
}

function flushLayout(): void {
  if (saveTimer || rafId) commitLayout()
}

function commitLayout(): void {
  if (rafId) cancelAnimationFrame(rafId)
  clearTimeout(saveTimer)
  saveTimer = rafId = 0
  ++layoutRevision
  void pushLayout(true)
}

async function pushLayout(persist: boolean): Promise<void> {
  const revision = layoutRevision
  try {
    const l = await window.yuiro.setPetLayout({ ...layout }, persist)
    if (!persist || revision !== layoutRevision) return
    Object.assign(layout, l)
    layoutError.value = ''
    layoutApplied.value = true
    clearTimeout(layoutFlashTimer)
    layoutFlashTimer = window.setTimeout(() => { layoutApplied.value = false }, 1500)
  } catch (error) {
    if (revision !== layoutRevision) return
    layoutError.value = persist ? '布局保存失败' : '布局预览失败'
    console.warn('[layout]', layoutError.value, error)
  }
}

watch(selectedPart, flushLayout, { flush:'sync' })
onMounted(() => window.addEventListener('pagehide', flushLayout))
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', flushLayout)
  flushLayout()
  ++layoutRevision
  clearTimeout(layoutFlashTimer)
})

function setHeight(height:number): void {
  layout.height = Math.round(height)
  onHeightInput(true)
}

/** 宽度：锁定比例时联动高度。 */
function onWidthInput(persist: boolean): void {
  if (lockRatio.value && lockedRatio > 0) layout.height = Math.round(layout.width / lockedRatio)
  if (persist) commitLayout()
  else scheduleLayoutCommit()
}

/** 高度：锁定比例时联动宽度。 */
function onHeightInput(persist: boolean): void {
  if (lockRatio.value && lockedRatio > 0) layout.width = Math.round(layout.height * lockedRatio)
  if (persist) commitLayout()
  else scheduleLayoutCommit()
}

/** 其余参数（模型缩放 / 水平·垂直偏移）：不涉及比例，直接提交。 */
function onLayoutInput(persist: boolean): void {
  if (persist) commitLayout()
  else scheduleLayoutCommit()
}

/* ---------------------------------------------------------------------------
 * 聊天坞（脚底输入胶囊）外观：宽度 / 通透度 / 按钮显隐
 * 仍是 localStorage 偏好（跨窗口共享），改完即时生效，无需提交
 * ------------------------------------------------------------------------- */
const {
  width: dockWidth,
  height:dockHeight,
  offsetX:dockX,offsetY:dockY,radius:dockRadius,fontSize:dockFontSize,
  alpha: dockAlpha,
  showMic: dockShowMic,
  showSend: dockShowSend,
  reset: resetDock,
} = useChatDockPref()

/* ---------------------------------------------------------------------------
 * 悬停渐隐偏好（跨窗口共享 localStorage，pet 窗口据其生效）
 * ------------------------------------------------------------------------- */
const {
  fadeEnabled,
  nearRange: fadeNearRange,
  showNotice,
  requestEnable,
  confirmNotice,
  cancelNotice,
} = useFadeOnHoverPref()

onBeforeUnmount(() => {
  cancelAnimationFrame(rafId)
  clearTimeout(layoutFlashTimer)
})
</script>

<template>
  <div class="dev-shell" :data-role="role" :data-classic="classic">
    <aside class="sidebar">
      <button class="brand" aria-label="Yuiro 总览" @click="switchTab('overview')">
        <ConsoleMark :role="role" />Yuiro
      </button>
      <nav class="nav" ref="nav" aria-label="调试台">
        <div v-for="g in DEV_TABS" :key="g.title" class="nav-group">
          <button v-if="g.title" class="nav-group-title" :aria-expanded="!collapsedGroups[g.title]"
            @click="toggleGroup(g.title, $event)">
            {{ g.title }}
            <Icon icon="solar:alt-arrow-down-linear" width="13" />
          </button>
          <div v-if="!g.title || !collapsedGroups[g.title]" class="nav-list">
            <button v-for="item in g.items" :key="item.key" class="nav-item"
              :class="{ active: active === item.key }" :aria-current="active === item.key ? 'page' : undefined"
              :title="item.label" @click="switchTab(item.key)">
              <Icon :icon="item.icon" width="19" />
              <span>{{ item.label }}</span>
              <i v-if="active===item.key" aria-hidden="true"></i>
            </button>
          </div>
        </div>
      </nav>
      <footer class="side-foot">
        <span class="conn" role="status" :class="{ online: engineOnline, pending: statusStore.loading }">
          <i></i>{{ engineOnline ? '引擎在线' : statusStore.loading ? '连接中' : '引擎离线' }}
        </span>
        <Icon icon="solar:pulse-linear" width="24" />
      </footer>
    </aside>
    <main class="main">
      <div v-if="active!=='overview' && role!=='neutral'" class="corner" aria-hidden="true">
        <ConsoleMark :role="role" /><ConsoleMark :role="role" />
      </div>
      <header class="topbar">
        <h2>{{ activeItem.label }} <span>{{ activeItem.en }}</span></h2>
        <div class="topbar-actions">
          <SettingsFinder @choose="navigate" />
          <button class="icon-btn" title="刷新配置与状态" aria-label="刷新配置与状态" :disabled="configStore.loading || configStore.switching"
            @click="refreshAll">
            <Icon icon="solar:refresh-linear" :class="{spin:configStore.loading}" width="19" />
          </button>
          <button v-if="role!=='neutral'" class="icon-btn palette-toggle" :disabled="configStore.switching"
            :title="paletteLabel" :aria-label="paletteLabel" @click="togglePalette">
            <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
              <circle cx="8" cy="8" r="6.5" fill="var(--alternate)"/>
              <circle cx="14" cy="14" r="6.5" fill="var(--accent)" stroke="var(--card)" stroke-width="1.5"/>
            </svg>
          </button>
          <button class="icon-btn" :title="theme === 'light' ? '夜间模式' : '日间模式'"
            :aria-label="theme === 'light' ? '夜间模式' : '日间模式'" @click="toggleTheme">
            <Icon :key="theme" :icon="theme === 'light' ? 'solar:moon-linear' : 'solar:sun-linear'" width="20" />
          </button>
          <CharacterPicker />
        </div>
      </header>
      <div v-if="configStore.saveError" class="alert alert-err" role="alert">{{ configStore.saveError }}</div>
      <nav v-if="links" class="page-links" aria-label="页内跳转" :class="{grouped}">
        <button v-for="(title, id) in links" :key="id" :aria-pressed="grouped ? selectedPart === id : undefined" @click="navigate({tab: active, anchor: String(id)})">{{ title }}</button>
      </nav>

      <div :key="edition" class="content" ref="content" :inert="configStore.switching">
        <ConsoleOverview v-if="active==='overview'" :role="role" @navigate="switchTab" />

        <!-- ═══ 任务 ═══ -->
        <section v-else-if="active === 'task'" :key="'task'" class="page">
          <TaskPanel />
        </section>

        <!-- ═══ 语音联调 ═══ -->
        <section v-else-if="active === 'voiceDebug'" :key="'voiceDebug'" class="page page-voice">
          <VoiceDebug />
        </section>

        <!-- ═══ 日志 ═══ -->
        <section v-else-if="active === 'logs'" :key="'logs'" class="page page-logs">
          <LogViewer />
        </section>

        <!-- ═══ 人格基线 ═══ -->
        <section v-else-if="active === 'baseline'" :key="'baseline'" class="page">
          <BaselinePanel />
        </section>

        <!-- 记忆分栏保留导入清单和编辑草稿。 -->
        <section v-else-if="active === 'memory'" :key="'memory'" class="page page-memory">
          <div v-if="configStore.error" class="alert alert-err">{{ configStore.error }}</div>

          <!-- ① 概览：她记得多少、你们的关系、你让她记住的事 -->
          <MemoryInsights id="part-insights" v-show="selectedPart==='insights'" />

          <!-- ② 你给她的资料（此前后端有、界面没有 → 里面装了什么无人知道） -->
          <KnowledgePanel id="part-knowledge" v-show="selectedPart==='knowledge'" />

          <!-- ③ 具体内容：她记住的你 / 聊过的片段 / 检索观测（说了记不住时来这查） -->
          <MemoryManager id="part-records" v-show="selectedPart==='records'" />

          <!-- ④ 最后才是「怎么记」的参数与归属 -->
          <div class="config-list" v-show="selectedPart==='memory'">
            <SectionForm v-for="s in activeSections" :key="s" ref="forms" :id="'part-'+s" :section="s" />
            <SectionForm
              id="part-persona" ref="memoryOwner" section="persona"
              :only="['memory_subject']"
              title="记忆归属"
              subtitle="更改后需重启引擎" />
          </div>
        </section>

        <!-- 视觉互动 -->
        <section v-else-if="active === 'vision'" key="vision" class="page" @input.stop>
          <VisionPanel :role="configStore.character?.active_id || ''"
            :revision="configStore.character?.revision ?? 0" :switching="configStore.switching"
            :model-path="roleModelPath(configStore.character?.active_id||'',configStore.sections?.persona?.model_path)" />
        </section>

        <section v-else-if="active === 'diary'" :key="'diary'" class="page page-diary">
          <DiaryPanel />
        </section>

        <!-- ═══ 性格 ═══ -->
        <section v-else-if="active === 'persona'" :key="'persona'" class="page">
          <div v-if="configStore.error" class="alert alert-err">{{ configStore.error }}</div>
          <PersonaForm />
        </section>

        <!-- ═══ 联网检索（S51：引擎侧生效状态 + 总开关 + 搜索服务 Key）═══ -->
        <section v-else-if="active === 'search'" :key="'search'" class="page">
          <div v-if="configStore.error" class="alert alert-err">{{ configStore.error }}</div>
          <!-- 状态卡在配置卡**之前**：先看引擎实际状态，再改草稿 ——
               避免"打开开关却没保存，回来一看还是不可用"的困惑 -->
          <SearchStatus ref="searchStatus" />
          <div class="config-list">
            <SectionForm v-for="s in activeSections" :key="s" ref="forms" :id="'part-'+s" :section="s" @search-updated="searchStatus?.refresh()" />
          </div>
        </section>

        <!-- ═══ 外观 ═══ -->
        <section v-else-if="active === 'appearance'" :key="'appearance'" class="page">
          <AppearanceStudio />
        </section>

        <!-- ═══ UI：桌宠的界面表现 ═══ -->
        <section v-else-if="active === 'ui'" :key="'ui'" class="page">
          <DetachedUiSettings id="part-panels" v-if="selectedPart==='panels'" />
          <!-- 桌宠窗口与模型（原「外观」页卡片，2026-09 迁入 UI 页）
               约定：本页所有调整都是热重载 —— 拖滑杆即时生效，没有"应用"按钮。 -->
          <div class="bubble card-narrow" id="part-layout" v-show="selectedPart==='layout'">
            <div class="row-between">
              <h3 class="bubble-title">桌宠窗口与模型</h3>
              <span v-if="layoutError" role="alert">{{ layoutError }}</span>
              <span v-else-if="layoutApplied" class="pill pill-ok">已应用</span>
            </div>
            <p class="hint">
              <label>桌宠主题
                <select :value="petTheme" @change="setPetTheme(($event.target as HTMLSelectElement).value as PetTheme)">
                  <option value="light">日间</option><option value="dark">夜间</option>
                </select>
              </label>
            </p>

            <div class="slider-row">
              <label class="slider-label" for="win-w">
                窗口宽度
                <span class="slider-val">{{ layout.width }} px</span>
              </label>
              <input
                id="win-w"
                v-model.number="layout.width"
                type="range" min="200" max="1400" step="10"
                class="slider"
                @input="onWidthInput(false)" @change="onWidthInput(true)" />
            </div>

            <div class="slider-row">
              <label class="slider-label" for="win-h">
                窗口高度
                <span class="slider-val">{{ layout.height }} px</span>
              </label>
              <input
                id="win-h"
                v-model.number="layout.height"
                type="range" min="200" max="2000" step="10"
                class="slider"
                @input="onHeightInput(false)" @change="onHeightInput(true)" />
              <LiveNumber id="win-h-number" :model-value="layout.height" :min="200" :max="2000" :step="10"
                aria-label="窗口高度数值" class="height-number" @update:model-value="setHeight" />
            </div>

            <div class="row-between">
              <div class="row-text">
                <span class="row-title">锁定窗口比例</span>
                <span class="hint">
                  锁定后拖宽度会带着高度按比例一起变（比例取开启锁定那一刻的宽高比）。
                </span>
              </div>
              <div class="seg">
                <button class="seg-btn" :class="{ on: lockRatio }" @click="toggleLockRatio(true)">锁定</button>
                <button class="seg-btn" :class="{ on: !lockRatio }" @click="toggleLockRatio(false)">自由</button>
              </div>
            </div>

            <div class="slider-row">
              <label class="slider-label" for="model-scale">
                模型缩放
                <span class="slider-val">{{ layout.fillRatio.toFixed(2) }}×</span>
              </label>
              <input
                id="model-scale"
                v-model.number="layout.fillRatio"
                type="range" min="0.1" max="2" step="0.05"
                class="slider"
                @input="onLayoutInput(false)" @change="onLayoutInput(true)" />
            </div>

            <div class="slider-row">
              <label class="slider-label" for="model-x">
                模型水平偏移
                <span class="slider-val">{{ layout.xOffset }} px</span>
              </label>
              <input
                id="model-x"
                v-model.number="layout.xOffset"
                type="range" min="-400" max="400" step="5"
                class="slider"
                @input="onLayoutInput(false)" @change="onLayoutInput(true)" />
            </div>

            <div class="slider-row">
              <label class="slider-label" for="model-y">
                模型垂直偏移
                <span class="slider-val">{{ layout.yOffset.toFixed(2) }}</span>
              </label>
              <input
                id="model-y"
                v-model.number="layout.yOffset"
                type="range" min="0" max="1" step="0.05"
                class="slider"
                @input="onLayoutInput(false)" @change="onLayoutInput(true)" />
            </div>
          </div>
          <!-- 聊天坞：脚底输入胶囊 -->
          <div class="bubble card-narrow" id="part-dock" v-show="selectedPart==='dock'">
            <div class="row-between">
              <h3 class="bubble-title">聊天坞</h3>
              <button class="btn" @click="resetDock">恢复默认</button>
            </div>


            <div class="slider-row">
              <label class="slider-label" for="dock-w">
                最大宽度
                <span class="slider-val">{{ Math.round(dockWidth) }} px</span>
              </label>
              <input
                id="dock-w"
                v-model.number="dockWidth"
                type="range" min="180" max="640" step="10"
                class="slider" />
            </div>

            <div class="slider-row">
              <label class="slider-label" for="dock-h">输入条高度 <span class="slider-val">{{ Math.round(dockHeight) }} px</span></label>
              <input id="dock-h" v-model.number="dockHeight" type="range" min="36" max="80" step="2" class="slider" />
            </div>
            <UiRange v-model="dockX" label="聊天坞左右偏移" :min="-1000" :max="1000" unit=" px" />
            <UiRange v-model="dockY" label="聊天坞离底部偏移（正数上移）" :min="-50" :max="400" unit=" px" />
            <UiRange v-model="dockRadius" label="输入条圆角" :min="0" :max="40" unit=" px" />
            <UiRange v-model="dockFontSize" label="输入文字字号" :min="11" :max="24" unit=" px" />
            <div class="slider-row">
              <label class="slider-label" for="dock-a">
                不透明度
                <span class="slider-val">{{ Math.round(dockAlpha * 100) }}%</span>
              </label>
              <input
                id="dock-a"
                v-model.number="dockAlpha"
                type="range" min="0.3" max="1" step="0.02"
                class="slider" />
            </div>

            <div class="row-between">
              <div class="row-text">
                <span class="row-title">麦克风按钮</span>
              </div>
              <div class="seg">
                <button class="seg-btn" :class="{ on: dockShowMic }" @click="dockShowMic = true">显示</button>
                <button class="seg-btn" :class="{ on: !dockShowMic }" @click="dockShowMic = false">隐藏</button>
              </div>
            </div>

            <div class="row-between">
              <div class="row-text">
                <span class="row-title">发送按钮</span>
              </div>
              <div class="seg">
                <button class="seg-btn" :class="{ on: dockShowSend }" @click="dockShowSend = true">显示</button>
                <button class="seg-btn" :class="{ on: !dockShowSend }" @click="dockShowSend = false">隐藏</button>
              </div>
            </div>
          </div>

          <!-- 免打扰 -->
          <div class="bubble card-narrow" id="part-hover" v-show="selectedPart==='hover'">
            <h3 class="bubble-title">免打扰</h3>
            <div class="row-between">
              <div class="row-text">
                <span class="row-title">悬停渐隐</span>
                <span class="hint">
                  靠近模型时淡出并穿透，离开后恢复。
                </span>
              </div>
              <button
                class="btn"
                :class="fadeEnabled ? 'btn-danger' : 'btn-primary'"
                @click="fadeEnabled ? (fadeEnabled = false) : requestEnable()">
                {{ fadeEnabled ? '关闭' : '开启' }}
              </button>
            </div>

            <div class="slider-row">
              <label class="slider-label" for="fade-range">
                靠近触发范围
                <span class="slider-val">{{ Math.round(fadeNearRange) }} px</span>
              </label>
              <input
                id="fade-range"
                v-model.number="fadeNearRange"
                type="range" min="0" max="300" step="5"
                class="slider" />
            </div>
          </div>

          <details class="bubble card-narrow" v-show="selectedPart==='hover'">
            <summary>轮廓调试</summary>
            <label><input v-model="contourPref.debug.value" type="checkbox" /> 显示 Alpha 遮罩</label>
            <div class="slider-row"><label>Alpha 阈值 {{ contourPref.threshold.value }}</label>
              <input v-model.number="contourPref.threshold.value" type="range" min="1" max="254" /></div>
            <div class="slider-row"><label>命中容差 {{ contourPref.tolerance.value }} px</label>
              <input v-model.number="contourPref.tolerance.value" type="range" min="0" max="16" /></div>

          </details>
          <section class="bubble card-narrow" id="part-song" v-show="selectedPart==='song'">
            <h3 class="bubble-title">歌曲片段演出浮窗</h3>
            <UiRange v-model="songListX" label="横向偏移（负数左移）" :min="-400" :max="160" unit=" px" />
            <UiRange v-model="songListY" label="竖向偏移（正数下移）" :min="-240" :max="240" unit=" px" />
            <button class="btn" @click="songListX=0;songListY=0">还原位置</button>

          </section>

        </section>

        <!-- ═══ 配置类页面：大脑 / 声音 / 主动性 / 能力与安全 / 运行环境 ═══ -->
        <section v-else-if="activeSections.length" :key="active" class="page page-config">
          <div v-if="configStore.error" class="alert alert-err">{{ configStore.error }}</div>
          <!-- 「声音」页：音色属于 persona 段，但归到声音链路更贴切，故单独成卡 -->
          <div v-if="active === 'speech'" id="part-preview" class="config-list">
            <VoicePicker v-if="configStore.sections.tts?.provider === 'edge-tts'" />
            <ProviderCard provider="tts" title="当前角色语音试听" description="使用已保存的音色与配置" />
          </div>
          <div class="config-list">
            <SectionForm v-for="s in activeSections" :key="s" ref="forms" :id="'part-'+s" :section="s" />
          </div>
          <div class="config-foot">
            <button class="btn" @click="discardEdits() && configStore.reload()">从磁盘重载</button>
          </div>
        </section>
      </div>
    </main>

    <!-- 首次开启悬停渐隐的确认层 -->
    <FadeOnHoverNotice
      v-if="showNotice"
      @confirm="confirmNotice"
      @cancel="cancelNotice" />
  </div>
</template>

<style scoped>
/* ══════════════ 配置页 ══════════════ */
.config-list { display: flex; flex-direction: column; gap: 14px; }
.config-foot { display: flex; justify-content: flex-end; }

/* ══════════════ 通用行 / 分段控件 ══════════════ */
.row-between {
  display: flex; align-items: center; justify-content: space-between;
  /* 同样：空间不足让控件换行，而不是挤压说明文字 */
  flex-wrap: wrap;
  gap: 12px 18px;
}
.row-text { display: flex; flex-direction: column; gap: 4px; flex: 1 1 220px; min-width: 220px; }
.row-title { font-size: 13px; font-weight: 600; }

/* ── UI 页：分段控件 ── */
.seg {
  display: inline-flex; flex-shrink: 0;
  padding: 3px; gap: 3px;
  border: 1px solid var(--border); border-radius: 999px;
  background: var(--input);
}
.seg-btn {
  padding: 5px 14px; border: none; border-radius: 999px;
  background: transparent; color: var(--text-soft);
  font-family: inherit; font-size: 12px; cursor: pointer;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease;
}
.seg-btn:hover { color: var(--text); }
.seg-btn.on { background: var(--accent); color: var(--on-accent); font-weight: 600; }

/* ── UI 页：滑块 ── */
.slider-row { margin-top: 14px; }
.slider-label {
  display: flex; align-items: baseline; justify-content: space-between;
  font-size: 12.5px; color: var(--text-soft); margin-bottom: 7px;
}
.slider-val { font-family: ui-monospace, monospace; font-size: 11.5px; color: var(--muted); }
.slider {
  width: 100%; height: 4px; margin: 0;
  border-radius: 999px; background: var(--border);
  appearance: none; -webkit-appearance: none; outline: none; cursor: pointer;
}
.slider::-webkit-slider-thumb {
  -webkit-appearance: none; appearance: none;
  width: 15px; height: 15px; border-radius: 50%;
  background: var(--accent); border: 2px solid var(--card);
  box-shadow: var(--shadow-soft); cursor: pointer;
}

.hint { font-size: 12px; color: var(--muted); line-height: 1.6; margin: 0; }

.height-number, select { padding:6px 8px;margin-top:6px;border:1px solid var(--border);border-radius:8px;background:var(--input);color:var(--text) }
.height-number { width:100px }
.card-narrow { width:100%; max-width:900px; margin:0 auto; animation:page-in .3s var(--ease) }
summary { cursor:pointer; font-weight:600 }
details[open] summary { margin-bottom:16px }
.bubble-title { margin:0 0 12px; font-size:16px }
.card-narrow .row-between { margin-top:12px }
</style>
