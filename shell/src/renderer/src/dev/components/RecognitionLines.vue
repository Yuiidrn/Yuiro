<script setup lang="ts">
import {computed} from 'vue'

type Point = [number, number]
interface Geometry {
  face?:Point[]; hand?:Point[]; box?:[number,number,number,number]; nose_ratio?:number
  wave_gate?:[number,number,number]; nod_gate?:number
  pair_boxes?:[number,number,number,number][]; pair_target?:number
  object_center?:Point
  sweeps?:number; direction?:number
}
const props = defineProps<{geometry:Geometry; nod:boolean}>()
const face = computed(()=>props.geometry.face?.length === 5 ? props.geometry.face : undefined)
const hand = computed(()=>props.geometry.hand?.length === 21 ? props.geometry.hand : undefined)
const handLayout = computed(()=>{
  if (!hand.value) return
  const ys = hand.value.map(point=>point[1])
  const top = Math.min(...ys), bottom = Math.max(...ys)
  const above = top>.1 && (ys[0] < (top+bottom)/2 || bottom>.9)
  return {top,bottom,above}
})
const waveGuide = computed(()=>{
  const gate = props.geometry.wave_gate
  if (!gate || !handLayout.value) return
  const {top,bottom,above} = handLayout.value
  const y = above ? Math.min(.975,bottom+.04) : Math.max(.025,top-.04)
  const [left,x,right] = gate
  // 首段任选一侧；已计数后只显示下一次要越过的反向刻线。
  const targets = props.geometry.direction === 1 ? [left] : props.geometry.direction === -1 ? [right] : [left,right]
  return {x,y,targets}
})
function axisPoint(ratio:number | undefined) {
  const f = face.value
  if (!props.nod || !f || ratio == null) return
  const eyes = [(f[0][0]+f[1][0])/2,(f[0][1]+f[1][1])/2]
  const mouth = [(f[3][0]+f[4][0])/2,(f[3][1]+f[4][1])/2]
  return eyes.map((v,i)=>v+(mouth[i]-v)*ratio)
}
const projection = computed(()=>axisPoint(props.geometry.nose_ratio))
const nodGate = computed(()=>{
  const center = axisPoint(props.geometry.nod_gate)
  const f = face.value
  if (!center || !f) return
  const dx = (f[1][0]-f[0][0])*.22, dy = (f[1][1]-f[0][1])*.22
  return [center[0]-dx,center[1]-dy,center[0]+dx,center[1]+dy]
})
const meterAnchor = computed(()=>{
  if (!hand.value || !handLayout.value) return
  const {top,bottom,above} = handLayout.value
  const edge = above ? top : bottom
  return {left:`clamp(2.7rem, ${hand.value[0][0]*100}%, calc(100% - 2.7rem))`,
    top:`clamp(1rem, calc(${edge*100}% + ${above?-16:16}px), calc(100% - 1rem))`}
})
const fingers = [[0,1,2,3,4],[5,6,7,8],[9,10,11,12],[13,14,15,16],[17,18,19,20],[0,5,9,13,17,0]]
function points(values:Point[], indices:number[]) {
  return indices.map(i=>values[i].join(',')).join(' ')
}
</script>

<template>
  <svg class="recognition-lines" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
    <g v-if="geometry.pair_boxes" class="pair-lines">
      <rect v-for="(box,i) in geometry.pair_boxes" :key="i" class="face-box"
        :class="{selected:i===geometry.pair_target}" :x="box[0]" :y="box[1]" :width="box[2]" :height="box[3]" />
    </g>
    <g v-if="geometry.object_center" class="object-center">
      <line v-for="size in [14,9,3]" :key="size" :style="{strokeWidth:size}"
        :stroke="size===9?'#254479':'#ffe58c'"
        :x1="geometry.object_center[0]" :x2="geometry.object_center[0]"
        :y1="geometry.object_center[1]" :y2="geometry.object_center[1]" />
    </g>
    <g v-if="face" class="face-lines">
      <rect v-if="geometry.box" class="face-box" :x="geometry.box[0]" :y="geometry.box[1]"
        :width="geometry.box[2]" :height="geometry.box[3]" />
      <polyline :points="points(face,[0,1])" />
      <polyline :points="points(face,[3,4])" />
      <line v-if="nod" class="nod-axis" :x1="(face[0][0]+face[1][0])/2" :y1="(face[0][1]+face[1][1])/2"
        :x2="(face[3][0]+face[4][0])/2" :y2="(face[3][1]+face[4][1])/2" />
      <line v-for="([x,y],i) in face" :key="i" class="point" :x1="x" :y1="y" :x2="x" :y2="y" />
      <line v-if="projection" class="nose-projection" :x1="face[2][0]" :y1="face[2][1]" :x2="projection[0]" :y2="projection[1]" />
      <line v-if="nodGate" class="nod-gate" :x1="nodGate[0]" :y1="nodGate[1]" :x2="nodGate[2]" :y2="nodGate[3]" />
      <line v-if="projection" class="projection-point" :x1="projection[0]" :y1="projection[1]" :x2="projection[0]" :y2="projection[1]" />
    </g>
    <g v-if="hand" class="hand-lines">
      <polyline v-for="(finger,i) in fingers" :key="i" :points="points(hand,finger)" />
      <line v-for="([x,y],i) in hand" :key="'p'+i" class="point" :x1="x" :y1="y" :x2="x" :y2="y" />
    </g>
    <g v-if="waveGuide" class="wave-guide">
      <template v-for="(edge,i) in waveGuide.targets" :key="i">
        <line class="distance" :x1="waveGuide.x" :x2="edge" :y1="waveGuide.y" :y2="waveGuide.y" />
        <line class="gate" :x1="edge" :x2="edge" :y1="waveGuide.y-.012" :y2="waveGuide.y+.012" />
      </template>
      <line class="cursor" :x1="waveGuide.x" :x2="waveGuide.x" :y1="waveGuide.y" :y2="waveGuide.y" />
    </g>
  </svg>
  <div v-if="hand && geometry.sweeps != null" class="wave-meter"
    :class="{complete:geometry.sweeps===3}"
    :style="meterAnchor" aria-hidden="true">
    <span>{{geometry.sweeps===3 ? '已挥手' : '挥手'}}</span>
    <i v-for="i in 3" :key="i" :class="{filled:i<=geometry.sweeps}" />
    <span v-if="geometry.sweeps<3" class="sweep-arrow">{{geometry.direction===1?'←':geometry.direction===-1?'→':'↔'}}</span>
  </div>
</template>

<style scoped>
.recognition-lines{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:hidden}
.recognition-lines g{fill:none;stroke-linecap:round;stroke-linejoin:round;filter:drop-shadow(0 0 1px #172520)}
.pair-lines .selected{opacity:1;stroke:#ffdc81;stroke-width:2.5px}
.pair-lines,.face-lines{stroke:#96ffe3}.hand-lines{stroke:#ffdc81}
line,polyline{vector-effect:non-scaling-stroke;stroke-width:1.8px}
.face-box{vector-effect:non-scaling-stroke;stroke-width:1px;opacity:.8}
.nose-projection,.projection-point{stroke:white}.projection-point{stroke-width:5px}
.nod-gate{stroke:#ffdc81;stroke-width:2.4px}
.wave-guide{stroke:#ffdc81}.wave-guide .distance{stroke-dasharray:2 3}
.wave-guide .cursor{stroke:white;stroke-width:5px}
.nod-axis{stroke-dasharray:3 4}.point{stroke-width:4px}
.wave-meter{position:absolute;display:flex;align-items:center;gap:2px;pointer-events:none;
  transform:translate(-50%,-50%);padding:3px 7px;border-radius:10px;background:#20282ce6;color:white;
  font:500 11px/1.3 system-ui,sans-serif;white-space:nowrap}
.wave-meter span{margin-right:3px}
.wave-meter .sweep-arrow{margin:0 0 0 2px}
.wave-meter i{width:6px;height:4px;border-radius:3px;background:#ffffff45}
.wave-meter .filled{background:#ffdc81}.wave-meter.complete .filled{background:#96ffe3}
</style>
