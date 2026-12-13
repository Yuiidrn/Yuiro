<script setup lang="ts">
import { computed, ref } from 'vue'
import { useNow } from '@vueuse/core'
import { Icon } from '@iconify/vue'
import { portraits, type ConsoleRole } from '../consoleTheme'

const props = defineProps<{ role: ConsoleRole; label?: string }>()
const art = computed(() => props.role === 'neutral' ? null : portraits[props.role])
const now = useNow({ interval: 1000 })
const two = (n: number) => String(n).padStart(2, '0')
const days = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT']
const expanded = ref(false)
const dial = ref<HTMLButtonElement>()
const clock = ref<HTMLDialogElement>()

// 只驱动装饰层。高频指针移动不触发 Vue 页面渲染。
function glide(e: PointerEvent) {
  const el = e.currentTarget as HTMLElement
  const bounds = el.getBoundingClientRect()
  el.style.setProperty('--dx', ((e.clientX - bounds.left) / bounds.width - .5) * 21 + 'px')
  el.style.setProperty('--dy', ((e.clientY - bounds.top) / bounds.height - .5) * 15 + 'px')
}
function center(e: PointerEvent) {
  const el = e.currentTarget as HTMLElement
  el.style.removeProperty('--dx')
  el.style.removeProperty('--dy')
}
function toggle() {
  if (!clock.value) return
  // 常态嵌在总览里，放大后交给浏览器约束焦点，防止键盘操作落到背后的设置。
  clock.value.close()
  expanded.value = !expanded.value
  if (expanded.value) clock.value.showModal()
  else clock.value.show()
  dial.value?.focus({ preventScroll: true })
}
</script>

<template>
  <div class="dial-frame">
    <dialog open ref="clock" class="dial" :class="{ expanded }" aria-label="角色时钟" @pointermove="glide" @pointerleave="center"
      @cancel.prevent="toggle">
      <img v-if="art" class="art" :src="art.art" alt="" draggable="false" />
      <div class="light" aria-hidden="true"></div>
      <div class="glints" aria-hidden="true" v-if="art">
        <i v-for="n in 7" :key="n" :style="{ '--i': n }"></i>
      </div>
      <div class="type">
        <div class="line">
          <span class="credit">{{ art?.credit ?? 'Yuiro' }}</span>
          <span class="rule"></span>{{ art?.part ?? 'CONSOLE' }}
        </div>
        <h1 v-if="role === 'hotaru'">Hotaru <em>Shiomi</em></h1>
        <h1 v-else>{{ art?.name ?? label ?? 'Yuiro' }}</h1>
        <svg v-if="role === 'hotaru'" class="thorn" viewBox="0 0 260 26" aria-hidden="true">
          <path d="M0 11C57 1 100 22 162 11S228 4 257 9M4 12C71 3 77 30 151 14" fill="none" stroke="currentColor" stroke-width=".8"/>
          <path fill="currentColor" d="M46 9l9 -5 -3 6m32 8 10 6 -4 -5m35 -5 9 -5 -3 5m42 -5 9 3 -5 -4m20 -3 8 -5 -4 6m24 -1 7 5 -3 -5M254 9l3 -3 3 3 -3 3z"/>
        </svg>
        <time :datetime="now.toISOString()">
          <span>{{ two(now.getHours()) }}<b>:</b>{{ two(now.getMinutes()) }}</span>
          <small>{{ two(now.getMonth()+1) }}.{{ two(now.getDate()) }} &nbsp; {{ days[now.getDay()] }}</small>
        </time>
        <div v-if="expanded" class="ticks" aria-hidden="true">
          <span v-for="n in 60" :key="n" :class="{ played:n<=now.getSeconds()+1 }"></span>
        </div>
      </div>
      <button ref="dial" class="expand" :title="expanded ? '收起表盘' : '展开表盘'"
        :aria-label="expanded ? '收起表盘' : '展开表盘'" :aria-expanded="expanded"
        @click="toggle">
        <Icon :key="String(expanded)" :icon="expanded ? 'solar:minimize-linear' : 'solar:maximize-linear'" width="17"/>
      </button>
    </dialog>
  </div>
</template>

<style scoped>
.dial-frame { position:relative; width:100%; aspect-ratio:3.25; min-height:175px; max-height:min(360px, 40vh); flex:none }
.dial {
  padding:0; border:none; max-width:none; max-height:none; width:100%; height:100%; margin:0; position:absolute; inset:0; isolation:isolate; container-type:inline-size; background:var(--card-head);
  border-radius:var(--radius-lg); overflow:hidden; box-shadow:var(--shadow-soft); color:#363652;
  transition:box-shadow .35s var(--ease); user-select:none;
}
.dial:hover { box-shadow:var(--shadow-lift) }
.art,.light,.glints { position:absolute; inset:0; height:100%; width:100%; pointer-events:none }
.art { object-fit:cover; object-position:65% 42% }
.light { background:linear-gradient(90deg,#ffffff70,transparent 57%); box-shadow:inset 0 0 0 1px #ffffff91; border-radius:inherit }
.glints { transform:translate3d(var(--dx,0),var(--dy,0),0); transition:transform .9s var(--ease) }
i { position:absolute; height:clamp(8px,1.5cqw,22px); aspect-ratio:.76; background:white;
  clip-path:polygon(50% 0,60% 37%,100% 50%,60% 60%,50% 100%,39% 60%,0 50%,39% 37%);
  animation:shine 5s calc(var(--i) * -1.6s) infinite ease-in-out }
i:nth-child(1) { left:47%; top:20% }
i:nth-child(2) { left:55%; top:68%; scale:.65 }
i:nth-child(3) { left:40%; top:77%; scale:.6 }
i:nth-child(4) { left:88%; top:47% }
i:nth-child(5) { left:86%; top:53%; scale:.55 }
i:nth-child(6) { left:5%; top:12%; scale:.55 }
i:nth-child(7) { left:42%; top:25%; scale:.7 }
@keyframes shine { 0%,100% {opacity:.15; transform:translateY(5px) scale(.6)} 46% {opacity:1;transform:translateY(-6px)} }
.type { position:absolute; top:50%; left:5.7%; transform:translateY(-50%); max-width:52% }
.line, time { display:flex; align-items:center; gap:1.4cqw }
.line { font:600 max(9px,1.13cqw)/1 system-ui; letter-spacing:.23em; color:#605f83 }
.credit { font:600 2.55cqw/.95 var(--display); letter-spacing:-.025em }
.rule { width:4.4cqw; height:1px; background:currentColor; position:relative; opacity:.58 }
.rule::after { content:''; position:absolute; right:0; top:-1.5px; width:4px; height:4px; transform:rotate(45deg); background:currentColor }
h1 { font:600 7.55cqw/1.02 var(--display); letter-spacing:-.052em; margin:1cqw 0 0 -.3cqw }
em { font-weight:500; letter-spacing:-.055em }
.thorn { display:block; width:33cqw; color:#68658c; opacity:.72; margin:0 0 .6cqw -.35cqw }
time { color:#45435f; font:500 max(18px,2.8cqw)/1.2 'Avenir Next','Segoe UI',sans-serif; font-variant-numeric:tabular-nums }
time b { font-weight:400; margin:0 .045em }
time small { letter-spacing:.15em; font:600 max(10px,1.28cqw)/1.2 system-ui; border-left:1px solid #74769970; padding-left:1.4cqw }
.expand { position:absolute; right:14px; bottom:14px; display:grid; place-items:center; width:32px; height:32px;
  border-radius:50%; background:#ffffffa6; color:#363652; border:1px solid #fffc; backdrop-filter:blur(12px) }
.expand:hover { background:white; transform:scale(1.09) }
.expand svg { animation:open .38s var(--ease) }
@keyframes open { from { transform:scale(.65) } }
.expanded { position:fixed; z-index:10; inset:0; border-radius:0; background:#eef1ff; animation:open-dial .5s var(--ease) }
@keyframes open-dial { from {opacity:0; clip-path:inset(6% round 30px)} to {opacity:1;clip-path:inset(0 round 0)} }
.expanded .art { object-position:72% center }
[data-role=hiyori] .expanded .art { object-position:67% center }
.ticks { margin-top:3.5cqw; display:flex; width:28cqw; height:1.9cqw; gap:.23cqw; align-items:center }
.ticks span { flex:1; background:currentColor; opacity:.16; height:46%; border-radius:2px; transition:opacity .4s,scale .3s }
.ticks span:nth-child(5n+1) { height:100% }
.ticks .played { opacity:.76 }
.ticks span.played:has(+ span:not(.played)) { scale:1.6; opacity:1 }
[data-role=hiyori] .ticks span { height:.28cqw; border-radius:0 }
[data-role=hiyori] .ticks span:nth-child(5n+1) { height:.7cqw }
.expanded .light { background:linear-gradient(90deg,#f7f7fff0 0%,#f7f7ff75 38%,transparent 66%) }
.expanded time { display:grid; font-size:10cqw; font-weight:400 }
.expanded time small { border:none; font-size:2cqw; padding:0 }
.expanded h1 { font-size:5cqw }
.expanded .thorn { width:24cqw }
[data-role=hiyori] .dial { color:#71344c }
[data-role=hiyori] h1 { font-size:8cqw; margin:.8cqw 0 2.5cqw; text-shadow:0 .33cqw #fff }
[data-role=hiyori] .line,[data-role=hiyori] time { color:#90405c }
[data-role=hiyori] .expanded .light { background:linear-gradient(90deg,#fff3f8ed,#fff3f87a 40%,transparent 66%) }
[data-role=hiyori] i { background:#fff; clip-path:polygon(0 15%,15% 15%,15% 0,40% 0,40% 15%,60% 15%,60% 0,85% 0,85% 15%,100% 15%,100% 48%,50% 100%,0 48%); aspect-ratio:1 }
[data-role=neutral] .dial { color:var(--text) }
[data-role=neutral] :is(time,.line) { color:var(--text-soft) }
[data-role=neutral] .light { display:none }
[data-role=neutral] h1 { margin-bottom:1.5cqw }
[data-role=hotaru][data-classic=false] .dial {color:var(--text)}
[data-role=hotaru][data-classic=false] .dial :is(.line,time,.thorn){color:var(--text-soft)}
[data-classic=true] .dial { color:var(--accent-ink) }
[data-classic=true] .dial :is(.line,time,.thorn) { color:var(--accent) }
[data-classic=true] .dial time small { border-color:color-mix(in srgb,currentColor 36%,transparent) }
:root[data-theme=dark] .dial .art { filter:brightness(.90) saturate(.95) }
:root[data-theme=dark] .dial .light { background:linear-gradient(90deg,var(--card) 0%, color-mix(in srgb,var(--card) 85%,transparent) 27%, transparent 65%); box-shadow:inset 0 0 0 1px #fff2 }
:root[data-theme=dark] .dial :is(h1,.line,time,.thorn) { color:var(--text); text-shadow:none }
@media(max-aspect-ratio: 11/10) {
  .expanded .art { height:62%; object-position:76% center }
  .expanded .type { left:12%; top:77%; max-width:76% }
  .expanded .light, [data-role=hiyori] .expanded .light { background:linear-gradient(transparent 35%,var(--card) 61%) }
  .expanded { background:var(--card) }
  :root[data-theme=dark] .dial.expanded .light { background:linear-gradient(transparent 35%,var(--card) 61%) }
}
</style>
