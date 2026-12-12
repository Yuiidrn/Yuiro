<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import {useLocalStorage} from '@vueuse/core'
import {GestureTrial, gestureReady, type Gesture, type TrialMode, type GestureSample} from '../gestureTrial'

const props = defineProps<{role:string; revision:number; sample?:GestureSample; nod:boolean; wave:boolean}>()
interface Result {gesture:Gesture; mode:TrialMode; detected:number; peakPercent?:number}
const saved = useLocalStorage<Record<string,Result[]>>('yuiro-gesture-trials-v1',{})
const records = computed(()=>saved.value[props.role] ?? [])
const names = {nod:'点头',wave:'挥手'}
const selected = ref<Gesture>('nod')
const trial = ref<GestureTrial>()
const hint = ref('')
watch(()=>[props.role,props.revision],()=>{trial.value=undefined;hint.value=''},{flush:'sync'})
watch(()=>[props.role,props.nod,props.wave],()=>{
  if (!props[selected.value]) selected.value = props.wave ? 'wave' : props.nod ? 'nod' : records.value.at(-1)?.gesture ?? 'nod'
},{immediate:true})
watch(selected,()=>{hint.value=''})
const nodCurve = computed(()=>{
  let path = '', connected = false, peak = -Infinity
  for (const {ms,amplitude} of trial.value?.nodTrace ?? []) {
    if (amplitude == null || !Number.isFinite(amplitude)) {connected=false;continue}
    const y = 16+24*Math.max(-.5,Math.min(1.7,amplitude))
    path += (connected?'L':'M')+(ms*.08).toFixed(1)+' '+y.toFixed(1)
    connected=true
    peak=Math.max(peak,amplitude)
  }
  return {path,percent:Math.round(Math.max(0,peak)*100)}
})
watch(()=>props.sample,frame=>{
  if (!frame) {trial.value=undefined;return}
  if (gestureReady(frame,selected.value) && frame.received-frame.at<=750) hint.value=''
  trial.value?.sample(frame)
},{flush:'sync'})
const summary = computed(()=>{
  const rows = records.value.filter(r=>r.gesture===selected.value)
  const action = rows.filter(r=>r.mode==='action')
  const control = rows.filter(r=>r.mode==='control')
  return {last:rows.at(-1), action:action.length, hit:action.filter(r=>r.detected>0).length,
    extra:action.reduce((n,r)=>n+Math.max(0,r.detected-1),0),
    control:control.length, falseAlarm:control.filter(r=>r.detected>0).length}
})
function start(mode:TrialMode) {
  const frame=props.sample
  if (!frame || !gestureReady(frame,selected.value) || performance.now()-frame.at>750) {
    hint.value='正在等待新的识别帧，请稍后再试。'
    return
  }
  hint.value=''
  trial.value=new GestureTrial(selected.value,mode,performance.now())
}
function keep() {
  const t=trial.value
  if (t?.phase!=='review') return
  const row:Result={gesture:t.gesture,mode:t.mode,detected:t.detected}
  if (t.gesture==='nod' && nodCurve.value.path) row.peakPercent=nodCurve.value.percent
  saved.value={...saved.value,[props.role]:[...records.value.slice(-99),row]}
  trial.value=undefined
}
function clear() {
  const copy={...saved.value}
  delete copy[props.role]
  saved.value=copy
}
</script>

<template>
  <details v-if="nod || wave || records.length" class="gesture-trials" @toggle="!($event.target as HTMLDetailsElement).open && (trial=undefined)">
    <summary>手势校准</summary>
    <div class="trial-content">
      <label>测试动作
        <select v-model="selected" :disabled="!!trial">
          <option v-for="(name,key) in names" :key="key" :value="key">{{name}}</option>
        </select>
      </label>
      <template v-if="!trial">
        <div v-if="sample && gestureReady(sample,selected)" class="trial-actions">
          <button class="btn" @click="start('action')">测一次{{names[selected]}}</button>
          <button class="btn" @click="start('control')">做无动作对照</button>
        </div>
        <small v-else>开启{{names[selected]}}观察并正对镜头，识别就绪后即可测试。</small>
        <small v-if="hint" role="status">{{hint}}</small>
      </template>
      <template v-else>
        <strong role="status">{{trial.phase==='prepare' ? (selected==='wave'?'先放下手，等提示':'先正对镜头，等提示') :
          trial.phase==='measure' ? (trial.mode==='action'?'现在'+names[selected]+'一次':'保持自然姿势，避免'+names[selected]) :
          trial.phase==='review' ? '本轮识别到 '+trial.detected+' 次'+names[selected] : '观察中断，本轮已作废'}}</strong>
        <progress v-if="trial.phase==='measure'" :value="4-trial.left" max="4" aria-label="四秒观察进度"></progress>
        <figure v-if="selected==='nod' && nodCurve.path && trial.phase!=='interrupted'" class="nod-trace">
          <svg viewBox="0 0 320 60" preserveAspectRatio="none" role="img" aria-label="四秒点头轨迹，向下为低头，虚线为下探门槛">
            <line x1="0" y1="40" x2="320" y2="40" />
            <path :d="nodCurve.path" />
          </svg>
          <figcaption>最大下探为门槛的 {{nodCurve.percent}}% · 虚线为下探门槛</figcaption>
        </figure>
        <small v-else-if="selected==='nod' && trial.phase==='review'">本轮没有收到可比较的下探幅度。</small>
        <div class="trial-actions">
          <button v-if="trial.phase==='review'" class="btn" @click="keep">{{trial.mode==='action'?'我做了一次，记入结果':'我没有做，记入对照'}}</button>
          <button class="btn" @click="trial=undefined">{{trial.phase==='review'?'舍弃本轮':trial.phase==='interrupted'?'返回':'取消本轮'}}</button>
        </div>
      </template>
      <div v-if="records.length" class="trial-results">
        <strong v-if="summary.last">最近一轮{{summary.last.mode==='control'?'静止对照':names[selected]}} · 识别到 {{summary.last.detected}} 次{{names[selected]}}</strong>
        <span v-if="selected==='nod' && summary.last?.peakPercent!=null">最大下探为门槛的 {{summary.last.peakPercent}}%</span>
        <small>{{names[selected]}}校准共 {{summary.action+summary.control}} 轮</small>
        <span v-if="summary.action">动作命中 {{summary.hit}} / {{summary.action}} 轮 · 额外计数 {{summary.extra}} 次</span>
        <span v-if="summary.control">对照误触 {{summary.falseAlarm}} / {{summary.control}} 轮</span>
        <button v-if="!trial" class="btn" @click="clear">清除本角色校准记录</button>
      </div>
    </div>
  </details>
</template>

<style scoped>
.gesture-trials{border-top:1px solid var(--border);padding-top:.65rem}
.gesture-trials summary{cursor:pointer}
.trial-content,.trial-results{display:grid;gap:.55rem;justify-items:start;margin-top:.6rem}
.trial-actions{display:flex;gap:.5rem;flex-wrap:wrap}
.trial-content progress{width:min(15rem,100%);height:.35rem;accent-color:var(--accent)}
.nod-trace{margin:0;width:100%;max-width:22rem}
.nod-trace svg{display:block;width:100%;height:3.75rem;background:var(--input);border-radius:.5rem}
.nod-trace path,.nod-trace line{fill:none;vector-effect:non-scaling-stroke}
.nod-trace path{stroke:var(--accent);stroke-width:2;stroke-linejoin:round}
.nod-trace line{stroke:var(--muted,var(--text));stroke-dasharray:4 4}
.nod-trace figcaption{margin-top:.25rem;font-size:.85em;color:var(--muted,var(--text))}
.trial-results{font-variant-numeric:tabular-nums}
</style>
