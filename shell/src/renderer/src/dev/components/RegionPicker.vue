<script setup lang="ts">
import {computed, ref} from 'vue'
import type {ChangeRegion} from '../windowChanges'

const props = defineProps<{region:ChangeRegion; width:number; height:number}>()
const emit = defineEmits<{'update:region':[region:ChangeRegion]}>()
const surface = ref<HTMLDivElement>()
const draft = ref<ChangeRegion>()
const visible = computed(()=>draft.value ?? props.region)
let drag: {id:number; x:number; y:number} | undefined
const clamp = (n:number, min=0, max=1)=>Math.max(min,Math.min(max,n))

function point(e:PointerEvent) {
  const rect = surface.value!.getBoundingClientRect()
  return {x:clamp((e.clientX-rect.left)/rect.width), y:clamp((e.clientY-rect.top)/rect.height)}
}
function begin(e:PointerEvent) {
  if (e.button!==0 || drag) return
  drag = {id:e.pointerId,...point(e)}
  surface.value!.focus({preventScroll:true})
  surface.value!.setPointerCapture(e.pointerId)
}
function move(e:PointerEvent) {
  if (!drag || e.pointerId!==drag.id) return
  const {x,y} = point(e)
  draft.value = {x:Math.min(x,drag.x),y:Math.min(y,drag.y),width:Math.abs(x-drag.x),height:Math.abs(y-drag.y)}
}
function finish(e:PointerEvent) {
  if (drag?.id!==e.pointerId) return
  if (e.type==='pointerup') {
    move(e)
    const area = draft.value
    if (area && area.width*props.width>=4 && area.height*props.height>=4) emit('update:region', area)
  }
  drag=undefined
  draft.value=undefined
}
function adjust(e:KeyboardEvent) {
  if (drag || !['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)) return
  e.preventDefault()
  const dx = e.key==='ArrowRight' ? .01 : e.key==='ArrowLeft' ? -.01 : 0
  const dy = e.key==='ArrowDown' ? .01 : e.key==='ArrowUp' ? -.01 : 0
  const r=props.region
  emit('update:region', e.shiftKey ? {...r,width:clamp(r.width+dx,1/props.width,1-r.x),
    height:clamp(r.height+dy,1/props.height,1-r.y)} :
    {...r,x:clamp(r.x+dx,0,1-r.width),y:clamp(r.y+dy,0,1-r.height)})
}
</script>

<template>
    <div ref="surface" class="crop-surface" tabindex="0" role="group" aria-label="拖动重新框选，方向键移动，Shift 加方向键调整大小"
      @keydown="adjust" @pointerdown="begin" @pointermove="move" @pointerup="finish" @pointercancel="finish" @lostpointercapture="finish">
      <div class="crop-outline" :style="{left:visible.x*100+'%',top:visible.y*100+'%',width:visible.width*100+'%',height:visible.height*100+'%'}"></div>
    </div>
</template>

<style scoped>
.crop-surface{position:absolute;inset:0;overflow:hidden;border-radius:10px;cursor:crosshair;touch-action:none;user-select:none}
.crop-surface:focus-visible{outline:2px solid var(--accent);outline-offset:3px}

.crop-outline{position:absolute;box-sizing:border-box;border:2px solid white;box-shadow:0 0 0 1px #24393d99,0 0 0 150vmax #121f245c;pointer-events:none}
</style>
