<script setup lang="ts">
import { computed,onBeforeUnmount,onMounted,ref } from 'vue'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import ReplySurface from '../../components/ReplySurface.vue'
import ResultCard from '../../components/ResultCard.vue'
import BracketMenu from '../../components/BracketMenu.vue'
import { useConfigStore } from '../stores/config'
import { useUiAppearance } from '../../composables/useUiAppearance'
import { useSpeechBubblePref } from '../../composables/useSpeechBubblePref'
import { useResultCardPref } from '../../composables/useResultCardPref'
import { placeReplyPanel, placeResultPanel } from '../../../../main/detachedLayout'
import { dialogueLine,dialogueAnchor } from '../../../../shared/dialogueLine'
import type { DetachedState,UiRect } from '../../../../shared/detachedUi'
const props=defineProps<{text:string;showMusic?:boolean}>()
const store=useConfigStore(),ui=useUiAppearance(),bubble=useSpeechBubblePref()
const card=useResultCardPref(),music=ref<HTMLElement>(),musicHeight=ref(180)
const sampleSongs=[
  {name:'Monody',artist:'TheFatRat / Laura Brehm',song_id:'36308916'},
  {name:'Odd Dice',artist:'millsage',song_id:'2'},
  {name:'A Quiet Morning',artist:'界面演示',song_id:'3'},
]
const guides=ref(false)
const enabled=ref(true),island=ref(false),overview=ref(false),scene=ref<HTMLElement>(),reply=ref<HTMLElement>()
const geometry=ref<{rawAnchor:UiRect;anchor:UiRect;outline:UiRect[];work:UiRect}|null>(null)
const sceneSize=ref({width:400,height:460}),replyHeight=ref(180)
let timer=0,busy=false,disposed=false
async function update():Promise<void>{
  if(scene.value)sceneSize.value={width:scene.value.clientWidth,height:scene.value.clientHeight}
  if(reply.value)replyHeight.value=Math.max(40,Math.ceil(reply.value.offsetHeight))
  if(music.value)musicHeight.value=Math.max(40,Math.ceil(music.value.offsetHeight))
  if(busy)return
  busy=true
  try{const value=await window.yuiro.getDetachedGeometry();if(!disposed&&JSON.stringify(value)!==JSON.stringify(geometry.value))geometry.value=value}
  catch{if(!disposed)geometry.value=null}
  finally{busy=false}
}
const width=computed(()=>bubble.maxWidth.value+(ui.settings.value.speech.mode==='bubble'&&ui.settings.value.speech.comic?ui.settings.value.speech.tail:0))
const mouth=computed(()=>dialogueAnchor(ui.settings.value.speech,String(store.sections.persona?.model_path??'')))
const options=computed(()=>{
  const s=ui.settings.value.speech
  return {edgeAvoidance:s.edgeAvoidance,text:'',visible:true,width:width.value,alpha:bubble.alpha.value,
    offsetX:bubble.offsetX.value,offsetY:bubble.offsetY.value,side:ui.settings.value.speechSide,anchorY:s.anchorY,
    headY:s.headAnchored?mouth.value.mouthY:undefined,
    line:s.mode==='line'?{...mouth.value,fontSize:s.fontSize,color:s.lineColor,stroke:s.lineWidth,rise:s.lineRise,bend:s.lineBend}:undefined} satisfies DetachedState['speech']
})
const placement=computed(()=>{const g=geometry.value;return g?placeReplyPanel(g.anchor,g.rawAnchor,g.work,{width:width.value,height:replyHeight.value},options.value,ui.settings.value.gap,g.outline):null})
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
const side=computed(()=>placement.value&&geometry.value&&placement.value.x+placement.value.width/2<geometry.value.anchor.x+geometry.value.anchor.width/2?'right':'left')
const tipY=computed(()=>placement.value&&geometry.value&&options.value.headY!==undefined?Math.max(20,Math.min(replyHeight.value-16,geometry.value.anchor.y+geometry.value.anchor.height*options.value.headY-placement.value.y)):undefined)
const curve=computed(()=>geometry.value&&placement.value&&options.value.line?dialogueLine(geometry.value.anchor,placement.value,mouth.value.mouthX,mouth.value.mouthY,ui.settings.value.speech.fontSize,ui.settings.value.speech.lineBend):null)
const framing=computed(()=>{
  const w=work.value,m=model.value,p=placement.value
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
  <div class="scene-controls"><label><input v-model="enabled" type="checkbox" /> 当前模型与气泡位置预览</label><label v-if="enabled"><input v-model="island" type="checkbox" /> 展示功能岛</label><label v-if="enabled"><input v-model="overview" type="checkbox" /> 整个桌面工作区</label><label v-if="enabled"><input v-model="guides" type="checkbox" /> 定位参考线</label></div>
  <template v-if="enabled">
    <div ref="scene" class="ui-scene">
      <div v-if="geometry" class="scene-stage" :class="{guides}" :style="{width:work.width+'px',height:work.height+'px',left:framing.x+'px',top:framing.y+'px',transform:`scale(${framing.scale})`}">
        <div class="scene-model" :style="{left:model.x+'px',top:model.y+'px',width:model.width+'px',height:model.height+'px'}"><Live2DCanvas preview preview-exact :mouth-open="0" :model-path="String(store.sections.persona?.model_path??'')" /></div>
        <svg v-if="curve" class="scene-curve" :style="{left:(curve.x-work.x)+'px',top:(curve.y-work.y)+'px',width:curve.width+'px',height:curve.height+'px'}" :viewBox="`0 0 ${curve.width} ${curve.height}`" aria-hidden="true"><path :d="curve.path" fill="none" :stroke="ui.settings.value.speech.lineColor" :stroke-width="ui.settings.value.speech.lineWidth" stroke-linecap="round" /></svg>
        <div ref="reply" class="scene-reply" :style="{left:((placement?.x??work.x)-work.x)+'px',top:((placement?.y??work.y)-work.y)+'px',width:width+'px',visibility:placement?'visible':'hidden','--reply-available-height':(work.height-16)+'px'}"><ReplySurface :text="props.text" :alpha="bubble.alpha.value" :tail-side="side" :tip-y="tipY" /></div>
        <div v-if="showMusic" ref="music" class="scene-reply" inert :style="{left:((musicPlacement?.x??work.x)-work.x)+'px',top:((musicPlacement?.y??work.y)-work.y)+'px',width:musicWidth+'px',visibility:musicPlacement?'visible':'hidden'}"><ResultCard detached :rect="null" title="音乐候选" kind="song" :items="sampleSongs" /></div>
        <BracketMenu :open="island" :viewport="{width:work.width,height:work.height}" :center-x="model.x+model.width/2" :center-y="model.y+model.height*.5" :recording="false" :chat-active="false" theme="light" />
      </div>
      <div v-else class="scene-note">等待桌宠模型几何就绪…</div>
    </div>
    <p class="hint">读取实际模型大小和桌面工作区，共用正式定位算法。当前为{{ui.settings.value.speech.edgeAvoidance?'自动避让':'固定定位（允许边缘裁切）'}}，等比预览 {{Math.round(framing.scale*100)}}%。拖动桌宠后同步；预览文字不同会影响气泡高度。无播放或联网。</p>
    <p v-if="geometry&&placement" class="hint geometry-readout">模型 {{Math.round(model.width)}} × {{Math.round(model.height)}}；气泡 {{Math.round(width)}} × {{Math.round(replyHeight)}}；相对模型左上角 X={{Math.round(placement.x-geometry.rawAnchor.x)}}，Y={{Math.round(placement.y-geometry.rawAnchor.y)}}（桌面 DIP）。</p>
    <p v-if="showMusic&&geometry" class="hint geometry-readout">{{ musicPlacement ? `音乐候选相对模型 X=${Math.round(musicPlacement.x-geometry.rawAnchor.x)}，Y=${Math.round(musicPlacement.y-geometry.rawAnchor.y)}（DIP）` : '当前工作区没有足够空间放置候选卡。' }}</p>
  </template>
</template>
<style scoped>
.scene-controls{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:14px 0}.ui-scene{position:relative;height:460px;width:100%;overflow:hidden;border:1px solid var(--border);border-radius:20px;background:radial-gradient(ellipse at 40% 20%,#c3b3d633,transparent 65%),var(--card-head)}.scene-stage{position:absolute;transform-origin:0 0;overflow:hidden}.scene-model{position:absolute;pointer-events:none}.scene-reply{position:absolute}.scene-note{position:absolute;right:12px;bottom:12px;font-size:12px}.guides .scene-model{outline:2px dashed #518694}.guides .scene-reply{outline:2px dashed #bb8751}.geometry-readout{font-variant-numeric:tabular-nums}
.scene-curve{position:absolute;pointer-events:none;overflow:visible}
</style>
