<script setup lang="ts">
import { computed } from 'vue'
import { Icon } from '@iconify/vue'
import { useConfigStore } from '../stores/config'
import { consoleRole, portraits } from '../consoleTheme'

const store = useConfigStore()
const role = computed(() => consoleRole(store.character?.active_id))
const label = computed(() => store.character?.items.find(item =>
  item.id === store.character?.active_id)?.label ?? '当前角色')

async function change(event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement
  const selected = select.value
  // 切换失败或被取消时，原生控件与主题都保持引擎已确认的角色。
  select.value = store.character?.active_id ?? ''
  if (selected === select.value || store.switching) return
  if (store.hasDraftChanges && !window.confirm('切换角色会丢弃未保存的编辑并停止旧输出，继续？')) return
  await store.switchCharacter(selected)
}
</script>

<template>
  <label v-if="store.character" class="character-picker" title="切换角色 · 停止当前输出">
    <span class="portrait">
      <img v-if="role !== 'neutral'" :src="portraits[role].art" alt="" />
      <Icon v-else icon="solar:user-heart-linear" />
    </span>
    <strong>{{ store.switching ? '切换中…' : label }}</strong>
    <Icon icon="solar:alt-arrow-down-linear" width="13" />
    <select aria-label="切换角色" :value="store.character.active_id"
      :disabled="store.loading || store.saving || store.switching" @change="change">
      <option v-for="item in store.character.items" :key="item.id" :value="item.id">{{ item.label }}</option>
    </select>
  </label>
</template>

<style scoped>
.character-picker {
  position:relative; display:flex; align-items:center; gap:9px;
  font-size:13px; padding:4px 8px 4px 4px; border-radius:30px; transition:background .2s;
}
.character-picker:hover { background:var(--accent-soft) }
.character-picker:focus-within { outline:2px solid var(--accent) }
.portrait { width:33px; aspect-ratio:1; overflow:hidden; border-radius:50%; background:var(--accent-soft);
  box-shadow:0 0 0 2px var(--card), 0 0 0 3px var(--border); display:grid;place-items:center }
.portrait img { height:100%; width:100%; min-height:0; min-width:0; object-fit:cover; object-position:84% center; transform:scale(1.38) }
[data-role=hiyori] img { object-position:81% center; transform:scale(1.16) }
strong { font-weight:600; max-width:140px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
select { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:pointer }
select:disabled { cursor:wait }
</style>
