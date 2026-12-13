<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { useEventListener } from '@vueuse/core'
import { useConfigStore } from '../stores/config'
import { searchSettings, type Destination } from '../settingsSearch'

const store = useConfigStore()
const emit = defineEmits<{ choose: [destination: Destination] }>()
const dialog = ref<HTMLDialogElement>()
const list = ref<HTMLElement>()
const input = ref<HTMLInputElement>()
const query = ref('')
const index = ref(0)
const shortcut = navigator.platform.includes('Mac') ? '⌘ K' : 'Ctrl K'
const results = computed(() => searchSettings(query.value, store.schema, store.sections))
watch(results, () => { index.value = 0; list.value?.scrollTo(0,0) })
watch(() => store.character?.revision, () => dialog.value?.close())

function open() {
  query.value = ''
  index.value = 0
  dialog.value?.showModal()
  list.value?.scrollTo(0,0)
  input.value?.focus()
}
function choose(item?: Destination) {
  if (!item) return
  dialog.value?.close()
  emit('choose', item)
}
async function move(delta: number) {
  const length = results.value.length
  if (!length) return
  index.value = (index.value + length + delta) % length
  await nextTick()
  list.value?.children[index.value]?.scrollIntoView({ block: 'nearest' })
}
useEventListener(window, 'keydown', e => {
  if (e.isComposing || !(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== 'k') return
  e.preventDefault()
  if (!document.querySelector('dialog:modal') && !store.switching) open()
})
</script>

<template>
  <button class="finder" aria-label="搜索设置" :disabled="store.switching" @click="open">
    <Icon icon="solar:magnifier-linear" width="17" /> <span>搜索设置</span><kbd>{{ shortcut }}</kbd>
  </button>
  <dialog ref="dialog" aria-label="搜索设置" @click.self="dialog?.close()">
    <div class="query">
      <Icon icon="solar:magnifier-linear" width="21" />
      <input ref="input" v-model="query" type="text" placeholder="搜索设置" aria-label="页面或参数"
        role="combobox" aria-autocomplete="list" aria-controls="finder-list" aria-expanded="true"
        :aria-activedescendant="results.length ? 'result-'+index : undefined"
        @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)"
        @keydown.enter="!$event.isComposing && choose(results[index])"/>
      <button @click="dialog?.close()" aria-label="关闭搜索">Esc</button>
    </div>
    <div ref="list" class="list" id="finder-list" role="listbox">
      <button v-for="(item,i) in results" :key="i" role="option" tabindex="-1"
        :id="'result-'+i" :aria-selected="i===index" @pointermove="index=i" @click="choose(item)">
        <Icon :icon="item.icon" width="18" />
        <span>{{ item.title }}</span>
        <small>{{ item.group !== item.title ? item.group : '' }}</small>
        <Icon icon="solar:arrow-right-linear" width="15" />
      </button>
      <p v-if="!results.length">未找到设置</p>
    </div>
  </dialog>
</template>

<style scoped>
.finder, .query, .list button { display:flex; align-items:center; gap:9px; color:var(--muted) }
.finder { width:clamp(160px,18vw,254px); background:var(--card); padding:0 10px 0 14px; height:35px;
  border:1px solid var(--border); border-radius:22px; font-size:12px }
.finder:hover { border-color:var(--accent); color:var(--accent-ink) }
kbd, .query button { font:500 11px system-ui; border:1px solid var(--border); border-radius:5px; background:var(--card-head);
  color:var(--text-soft); padding:2px 6px; margin-left:auto }
dialog { background:var(--card); border:1px solid var(--border); color:var(--text); padding:0; border-radius:var(--radius-lg);
  width:min(510px,80vw); margin:12vh auto auto; box-shadow:0 24px 100px #13133433 }
dialog[open] { animation:page-in .25s var(--ease) }
dialog::backdrop { background:#15143340; backdrop-filter:blur(5px) }
.query { padding:14px 20px; border-bottom:1px solid var(--border) }
.query input { font:inherit; flex:1; padding:6px; outline:0; color:var(--text); background:none; border:none }
.list { padding:8px; max-height:min(56vh,420px); overflow:auto }
.list button { width:100%; padding:11px 14px; border:none; font-size:14px; color:var(--text); border-radius:var(--radius-sm); background:none }
.list button[aria-selected=true] { background:var(--accent-soft); color:var(--accent-ink) }
.list small { color:var(--muted); margin-left:auto }
.list p { text-align:center; color:var(--muted); font-size:14px }
@media(max-width:850px) { .finder {width:34px; padding:0; justify-content:center} .finder span,kbd {display:none} }
</style>
