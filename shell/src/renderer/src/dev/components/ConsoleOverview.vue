<script setup lang="ts">
import { computed } from 'vue'
import { Icon } from '@iconify/vue'
import { useStatusStore } from '../stores/status'
import { useConfigStore } from '../stores/config'
import type { DevTab } from '../configCatalog'
import { type ConsoleRole } from '../consoleTheme'
import CharacterDial from './CharacterDial.vue'
import ProviderCard from './ProviderCard.vue'

defineProps<{ role: ConsoleRole }>()
defineEmits<{ navigate: [tab: DevTab] }>()
const config = useConfigStore()
const runtime = useStatusStore()
const stats = computed(() => {
  const status = runtime.error ? null : runtime.status
  return [
    { title: '引擎版本', icon: 'server-2', value: status?.engine.version, to: 'env' },
    { title: '聊天后端', icon: 'chat-round-dots', value: status ? (config.backend || status.engine.chat_backend) : undefined, to: 'brain' },
    { title: '执行通道', icon: 'routing-2', value: status?.systemd.transport, to: 'safety' },
    { title: '可用工具', icon: 'box', value: status?.systemd.tool_count, to: 'safety' },
  ] as const
})
const tests = [
  { key: 'llm', title: '大语言模型', icon: 'cpu', description: '发送一条测试消息' },
  { key: 'asr', title: '语音识别', icon: 'microphone', description: '检查识别模型缓存' },
  { key: 'tts', title: '语音合成', icon: 'soundwave', description: '合成一段试听语音' },
  { key: 'systemd', title: '系统操作', icon: 'code-square', description: '检查执行后端与工具' },
]
</script>

<template>
  <section class="page overview">
    <CharacterDial :role="role" :label="config.sections.persona?.display_name?.toString()" />
    <div v-if="runtime.error || config.error" role="alert" class="alert alert-err">
      {{ runtime.error || config.error }}
    </div>
    <div class="section-title">
      <h3>运行状态</h3>
      <button @click="$emit('navigate','logs')">运行日志 <Icon icon="solar:arrow-right-linear" width="15"/></button>
    </div>
    <div class="stat-grid">
      <button v-for="(s, j) in stats" :key="s.title" class="stat" @click="$emit('navigate', s.to)"
        :title="s.title + ' · ' + (s.value ?? '—')">
        <span class="stat-label"><Icon :icon="'solar:'+s.icon+'-linear'" width="19" />{{ s.title }}</span>
        <strong :class="{ long: String(s.value).length > 11 }">{{ s.value ?? '—' }}</strong>
        <svg viewBox="0 0 140 38" aria-hidden="true" preserveAspectRatio="none">
          <path v-for="i in 7" :key="i" :d="`M0 39 Q${36+j*11+i*4} ${29-i*(5+j)},${75+j*12} ${24-i*2+j*3} T155 ${6-i*3}`" />
        </svg>
      </button>
    </div>
    <div class="section-title">
      <h3>组件自检</h3>
      <button @click="$emit('navigate','voiceDebug')">语音联调 <Icon icon="solar:arrow-right-linear" width="15"/></button>
    </div>
    <div class="provider-grid">
      <ProviderCard v-for="t in tests" :key="t.key" :icon="t.icon" :title="t.title" :description="t.description" :provider="t.key" />
    </div>
  </section>
</template>

<style scoped>
.overview { container-type:inline-size; --gap:clamp(10px,1.2vw,20px); gap:var(--gap) }
.section-title { display:flex; align-items:center; justify-content:space-between; margin-top:clamp(6px,1.3cqw,16px) }
h3 { margin:0; font-weight:600; font-size:clamp(15px,1.9cqw,19px); letter-spacing:.045em; display:flex; align-items:center; gap:10px }
h3::before { content:''; width:5px; height:16px; background:var(--accent); border-radius:4px; transform:skew(-15deg) }
[data-role=hiyori] h3::before { transform:none; width:14px; height:12px; clip-path:polygon(0 15%,15% 15%,15% 0,40% 0,40% 15%,60% 15%,60% 0,85% 0,85% 15%,100% 15%,100% 48%,50% 100%,0 48%) }
.section-title button { display:flex;align-items:center;gap:6px;background:none;border:0; font-size:12px; color:var(--text-soft); padding:4px 0 4px 8px }
.section-title button:hover { color:var(--accent-ink) }
.section-title button svg { transition:transform .3s var(--ease) }
.section-title button:hover svg { transform:translateX(3px) }
.stat-grid, .provider-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:var(--gap) }
.provider-grid { grid-template-columns:repeat(2,minmax(0,1fr)) }
.stat {
  --tone:var(--accent); display:flex; position:relative; flex-direction:column; gap:10px; align-items:flex-start;
  padding:clamp(14px,2.05cqw,22px); overflow:hidden; text-align:left; color:var(--text);
  background:var(--card);
  border-radius:var(--radius-lg); border:1px solid var(--border-soft); box-shadow:var(--shadow-soft);
}
.stat:nth-child(2) { --tone:var(--violet) }
.stat:nth-child(3) { --tone:var(--teal) }
.stat:nth-child(4) { --tone:var(--peach) }
.stat-label { display:flex; align-items:center; gap:8px; color:var(--text-soft); font-size:13px }
.stat-label svg { color:var(--tone) }
.stat strong { display:block; font:600 clamp(20px,2.9cqw,30px)/1.25 'Avenir Next','Segoe UI',sans-serif; max-width:100%;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; letter-spacing:-.03em; z-index:1 }
.stat strong.long { font-size:clamp(13px,1.92cqw,21px); letter-spacing:-.02em; margin:auto 0 }
.stat > svg { position:absolute; pointer-events:none; bottom:-1px; right:-5px; width:72%; height:44%; stroke:var(--tone);
  stroke-width:.9; fill:none; opacity:.21; transition:transform .55s var(--ease) }
[data-role=hiyori] .stat > svg { stroke-dasharray:4 4; stroke-width:2 }
.stat:hover { transform:translateY(-3px); box-shadow:var(--shadow-lift); border-color:color-mix(in srgb,var(--tone) 35%,var(--border)) }
.stat:hover > svg { transform:scale(1.26) rotate(-4deg) }
@container(max-width:640px){
  .stat { padding:12px 10px }
  .stat-label { font-size:12px;gap:5px }
  .provider-grid { grid-template-columns:1fr }
}
</style>
