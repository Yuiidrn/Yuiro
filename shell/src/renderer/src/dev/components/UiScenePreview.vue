<script setup lang="ts">
import { computed,onBeforeUnmount,onMounted,ref,watch } from 'vue'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import ReplySurface from '../../components/ReplySurface.vue'
import ResultCard from '../../components/ResultCard.vue'
import BracketMenu from '../../components/BracketMenu.vue'
import { replyMotif } from '../../../../shared/outfits'
import { useAppearanceModels } from '../appearanceModels'
import { useUiAppearance } from '../../composables/useUiAppearance'
import { useSpeechBubblePref } from '../../composables/useSpeechBubblePref'
import { useResultCardPref } from '../../composables/useResultCardPref'
import { defaultRoleModel } from '../../../../shared/roleModels'
import { replyPointer,replySpace,placeReplyPanel, placeResultPanel } from '../../../../main/detachedLayout'
import { dialogueLine,dialogueSettings } from '../../../../shared/dialogueLine'
import type { DetachedState,UiRect } from '../../../../shared/detachedUi'
const props=defineProps<{text:string;replay?:number;showMusic?:boolean}>()
const ui=useUiAppearance(),bubble=useSpeechBubblePref()
const card=useResultCardPref(),music=ref<HTMLElement>(),musicHeight=ref(180)
const sampleSongs=[
  {name:'Monody',artist:'TheFatRat / Laura Brehm',song_id:'36308916'},
  {name:'Spring',artist:'界面演示',song_id:'2'},
  {name:'A Quiet Morning',artist:'界面演示',song_id:'3'},
]
const guides=ref(false)
const enabled=ref(true),island=ref(false),overview=ref(false),scene=ref<HTMLElement>(),reply=ref<HTMLElement>()
const geometry=ref<{rawAnchor:UiRect;anchor:UiRect;outline:UiRect[];work:UiRect}|null>(null)
const sceneSize=ref({width:400,height:460}),replyHeight=ref(100),replyWidth=ref(120)
const { active, role, current }=useAppearanceModels()
const modelPath=computed(()=> active() ? current.value||defaultRoleModel(role) : '')
watch(reply,(el,_,cleanup)=>{
  if(!el)return
  const observer=new ResizeObserver(()=>{
    replyWidth.value=Math.ceil(el.offsetWidth)
    replyHeight.value=Math.max(40,Math.ceil(el.offsetHeight))
  })
  observer.observe(el)
  cleanup(()=>observer.disconnect())
})
let timer=0,busy=false,disposed=false
async function update():Promise<void>{
  if(scene.value)sceneSize.value={width:scene.value.clientWidth,height:scene.value.clientHeight}
  if(music.value)musicHeight.value=Math.max(40,Math.ceil(music.value.offsetHeight))
  if(busy)return
  busy=true
  try{const value=await window.yuiro.getDetachedGeometry();if(!disposed&&JSON.stringify(value)!==JSON.stringify(geometry.value))geometry.value=value}
  catch{if(!disposed)geometry.value=null}
  finally{busy=false}
}
const options=computed<DetachedState['speech']>(()=>({
  ...dialogueSettings(ui.settings.value,modelPath.value,bubble.maxWidth.value,bubble.alpha.value,bubble.offsetX.value,bubble.offsetY.value),
  text:'',visible:true,
}))
const area=computed(()=>{
  const g=geometry.value
  return g?replySpace(g.anchor,g.rawAnchor,g.work,options.value,ui.settings.value.gap,g.outline):null
})
function place(width:number,height:number){
  const g=geometry.value
  return g?placeReplyPanel(g.anchor,g.rawAnchor,g.work,{width,height},options.value,ui.settings.value.gap,g.outline):null
}
const placement=computed(()=>place(replyWidth.value,replyHeight.value))
const pointer=computed(()=>{
  const g=geometry.value
  return g&&area.value&&placement.value?replyPointer(g.anchor,g.rawAnchor,placement.value,area.value,options.value):undefined
})
const musicWidth=computed(()=>Math.min(card.maxWidth.value,work.value.width-20))
const musicPlacement=computed(()=>{
  const g=geometry.value
  if(!props.showMusic||!g)return null
  return placeResultPanel(g.anchor,g.work,{width:musicWidth.value,height:musicHeight.value},{
    title:'音乐候选', kind:'song', items:sampleSongs, width:musicWidth.value, alpha:card.alpha.value,
    side:card.side.value, offsetX:card.offsetX.value, offsetY:card.offsetY.value,
  },ui.settings.value.gap,g.outline,placement.value?[placement.value]:[])
})
const work=computed(()=>geometry.value?.work??{x:0,y:0,width:1,height:1})
const model=computed(()=>{const a=geometry.value?.rawAnchor??{x:0,y:0,width:1,height:1};return {...a,x:a.x-work.value.x,y:a.y-work.value.y}})
const curve=computed(()=>{
  const l=options.value.line
  return geometry.value&&placement.value&&l?dialogueLine(geometry.value.anchor,placement.value,l.mouthX,l.mouthY,l.fontSize,l.bend):null
})
const framing=computed(()=>{
  const w=work.value,m=model.value,p=place(area.value?.width??190,Math.max(148,replyHeight.value))
  const boxes=[m,...[p,musicPlacement.value].flatMap(r=>r?[{...r,x:r.x-w.x,y:r.y-w.y}]:[])]
  const x=overview.value?0:Math.max(0,Math.min(...boxes.map(r=>r.x))-48),y=overview.value?0:Math.max(0,Math.min(...boxes.map(r=>r.y))-48)
  const right=overview.value?w.width:Math.min(w.width,Math.max(...boxes.map(r=>r.x+r.width))+48),bottom=overview.value?w.height:Math.min(w.height,Math.max(...boxes.map(r=>r.y+r.height))+48)
  const scale=Math.min(sceneSize.value.width/Math.max(1,right-x),sceneSize.value.height/Math.max(1,bottom-y))
  return {scale,x:(sceneSize.value.width-(right-x)*scale)/2-x*scale,y:(sceneSize.value.height-(bottom-y)*scale)/2-y*scale}
})
onMounted(()=>{void update();timer=window.setInterval(()=>void update(),250)})
onBeforeUnmount(()=>{disposed=true;clearInterval(timer)})
</script>
<template>
  <div class="scene-controls"><label><input v-model="enabled" type="checkbox" /> 模型预览</label><label v-if="enabled"><input v-model="island" type="checkbox" /> 悬停菜单</label><label v-if="enabled"><input v-model="overview" type="checkbox" /> 全桌面</label><label v-if="enabled"><input v-model="guides" type="checkbox" /> 参考线</label></div>
  <template v-if="enabled">
    <div ref="scene" class="ui-scene">
      <div v-if="geometry" class="scene-stage" :class="{guides}" :style="{width:work.width+'px',height:work.height+'px',left:framing.x+'px',top:framing.y+'px',transform:`scale(${framing.scale})`}">
        <div class="scene-model" :style="{left:model.x+'px',top:model.y+'px',width:model.width+'px',height:model.height+'px'}"><Live2DCanvas v-if="modelPath" :key="modelPath" preview preview-exact :mouth-open="0" :model-path="modelPath" /></div>
        <svg v-if="curve" class="scene-curve" :style="{left:(curve.x-work.x)+'px',top:(curve.y-work.y)+'px',width:curve.width+'px',height:curve.height+'px'}" :viewBox="`0 0 ${curve.width} ${curve.height}`" aria-hidden="true"><path :d="curve.path" fill="none" :stroke="ui.settings.value.speech.lineColor" :stroke-width="ui.settings.value.speech.lineWidth" stroke-linecap="round" /></svg>
        <div ref="reply" class="scene-reply" :style="{left:((placement?.x??work.x)-work.x)+'px',top:((placement?.y??work.y)-work.y)+'px',width:'max-content',maxWidth:area?.width+'px','--reply-limit':area?.width+'px',visibility:placement?'visible':'hidden','--reply-available-height':area?.height+'px'}"><ReplySurface :motif="replyMotif(role,modelPath)" :key="replay" :text="props.text" :alpha="bubble.alpha.value" :tail-side="pointer?.tailSide??area?.tailSide" :tip-y="pointer?.tipY" /></div>
        <div v-if="showMusic" ref="music" class="scene-reply" inert :style="{left:((musicPlacement?.x??work.x)-work.x)+'px',top:((musicPlacement?.y??work.y)-work.y)+'px',width:musicWidth+'px',visibility:musicPlacement?'visible':'hidden'}"><ResultCard :motif="replyMotif(role,modelPath)" detached :rect="null" title="音乐候选" kind="song" :items="sampleSongs" /></div>
        <BracketMenu :open="island" :viewport="{width:work.width,height:work.height}" :center-x="model.x+model.width/2" :center-y="model.y+model.height*.5" :recording="false" :chat-active="false" theme="light" />
      </div>
      <div v-else class="scene-note">等待桌宠模型几何就绪…</div>
    </div>
    <p class="hint">
      {{options.side==='top'?(area?.tailSide==='bottom'?'头顶':'空间不足，已换侧'):options.edgeAvoidance?'自动避让':'固定位置'}} · {{Math.round(framing.scale*100)}}%
      <template v-if="area?.tailSide==='bottom' && area.height < ui.settings.value.speech.maxHeight"> · 头顶可用高度 {{area.height}} px</template>
    </p>
    <p v-if="guides&&geometry&&placement" class="hint geometry-readout">模型 {{Math.round(model.width)}} × {{Math.round(model.height)}}；气泡 {{Math.round(replyWidth)}} × {{Math.round(replyHeight)}}；相对模型左上角 X={{Math.round(placement.x-geometry.rawAnchor.x)}}，Y={{Math.round(placement.y-geometry.rawAnchor.y)}}（桌面 DIP）。</p>
    <p v-if="showMusic&&geometry" class="hint geometry-readout">{{ musicPlacement ? `音乐候选相对模型 X=${Math.round(musicPlacement.x-geometry.rawAnchor.x)}，Y=${Math.round(musicPlacement.y-geometry.rawAnchor.y)}（DIP）` : '当前工作区没有足够空间放置候选卡。' }}</p>
  </template>
</template>
<style scoped>
.scene-controls{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:14px 0}.ui-scene{position:relative;height:460px;width:100%;overflow:hidden;border:1px solid var(--border);border-radius:20px;background:var(--card-head)}.scene-stage{position:absolute;transform-origin:0 0;overflow:hidden}.scene-model{position:absolute;pointer-events:none}.scene-reply{position:absolute}.scene-note{position:absolute;right:12px;bottom:12px;font-size:12px}.guides .scene-model{outline:2px dashed #518694}.guides .scene-reply{outline:2px dashed #bb8751}.geometry-readout{font-variant-numeric:tabular-nums}
.scene-reply :deep(.reply-frame){max-width:inherit}.scene-curve{position:absolute;pointer-events:none;overflow:visible}
</style>
