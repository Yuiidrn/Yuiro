<script setup lang="ts">
import { computed,onMounted,onBeforeUnmount,ref } from 'vue'
import { useUiAppearance } from '../composables/useUiAppearance'
import { useReplyReveal } from '../composables/useReplyReveal'
import type { ReplyMotif } from '../../../shared/outfits'
import { mangaBubble } from '../../../shared/mangaBubble'
import CharacterMotif from './CharacterMotif.vue'
const frame=ref<HTMLElement>(),size=ref({width:260,height:140})
let observer:ResizeObserver|undefined
onMounted(()=>{
  function measure(){
    if(frame.value)size.value={width:frame.value.clientWidth,height:frame.value.clientHeight}
  }
  measure()
  observer=new ResizeObserver(measure)
  // 换方向只改变尖角所在的内边距，文字区大小可能完全不变。
  if(frame.value)observer.observe(frame.value,{box:'border-box'})
})
onBeforeUnmount(()=>observer?.disconnect())
const props=defineProps<{text:string;motif?:ReplyMotif;id?:string|number;finish?:boolean;sources?:{title:string;url:string}[];alpha:number;tailSide?:'left'|'right'|'bottom';tipY?:number}>()
const sourceLinks=computed(()=>(props.sources??[]).flatMap(item=>{
  try{
    const url=new URL(item.url)
    if(!['http:','https:'].includes(url.protocol))return []
    return [{url:url.href,title:(item.title||'参考来源').slice(0,28)}]
  }catch{return []}
}).filter((item,index,all)=>all.findIndex(other=>other.url===item.url)===index).slice(0,5))
const emit=defineEmits<{link:[url:string]}>()
const ui=useUiAppearance()
const style=computed(()=>{
  const s=ui.settings.value.speech
  const fonts={system:'"Segoe UI","Microsoft YaHei",sans-serif',serif:'"SimSun",serif',hand:'"KaiTi","STKaiti",serif',mono:'Consolas,"Microsoft YaHei",monospace'}
  return {background:'transparent',borderRadius:s.mode==='line'?'0':'var(--panel-radius)',fontFamily:fonts[s.font],fontWeight:s.weight,letterSpacing:s.tracking+'px',textAlign:s.align,'--paragraph-gap':s.paragraphGap+'em',color:s.mode==='line'||s.customInk?s.ink:undefined,textShadow:s.mode==='line'?`0 0 ${s.shadowSize}px ${s.shadowColor},0 1px ${s.shadowSize}px ${s.shadowColor}`:undefined}
})
const mark=computed(()=>props.motif ?? (ui.resolvedSkin.value==='lily'?'pins':'heart'))
const speech=computed(()=>ui.settings.value.speech)
const below=computed(()=>props.tailSide==='bottom')
const bubble=computed(()=>speech.value.mode==='bubble')
const tail=computed(()=>bubble.value&&speech.value.comic?Math.min(speech.value.tail,below.value?Math.max(0,speech.value.maxHeight-72):120):0)
const shape=computed(()=>mangaBubble(size.value.width,size.value.height,tail.value,speech.value.radius,props.tipY,below.value))
const frameStyle=computed(()=>{
  if(!bubble.value)return ui.style('speech')
  const left=props.tailSide==='left'||!props.tailSide ? tail.value : 0
  const right=props.tailSide==='right'?tail.value:0
  return {...ui.style('speech'),padding:`6px ${right+6}px ${6+(below.value?tail.value:0)}px ${left+6}px`,
    '--tip-inset':right+'px','--side-width':left+right+'px',
    '--corner-gap':(speech.value.ornaments?(mark.value==='heart'?21:16):0)+'px',
    '--mark-alpha':speech.value.ornamentAlpha}
})
const ink=computed(()=>speech.value.bubbleStyle==='ink')
const layered=computed(()=>ui.palette.value==='pearl'&&!ink.value)
const body=ref<HTMLElement>(), viewport=ref<HTMLElement>()
const {typing,finish,trackScroll}=useReplyReveal(body,viewport,props,()=>speech.value)
function click(e:MouseEvent):void {
  const a=(e.target as Element).closest('a')
  if(!a){
    if(typing.value&&!window.getSelection()?.toString())finish()
    return
  }
  e.preventDefault()
  const url=a.getAttribute('href')??''
  if(/^https?:\/\//i.test(url))emit('link',url)
}
</script>
<template>
  <div ref="frame" class="reply-frame" :data-mark="mark" :data-layered="layered" :data-theme="ui.resolvedTheme.value" :data-side="tailSide" :data-typing="typing" :class="{manga:bubble,ink,decorated:bubble&&speech.ornaments}" :style="frameStyle">
    <svg v-if="bubble" class="bubble-outline" :class="{'reply-tail':tail,right:tailSide==='right'}"
      :viewBox="`0 0 ${size.width} ${size.height}`" :style="{opacity:alpha}" aria-hidden="true">
      <!-- 底层只露出下沿，透明度在外层统一合成。 -->
      <path v-if="layered" :d="shape" transform="translate(0 1.65)" fill="var(--lip)"
        stroke="var(--lip-edge)" stroke-width="1.1" stroke-linejoin="round"/>
      <path :d="shape" fill="rgb(var(--panel-rgb))" :stroke="ink?'var(--panel-text)':'var(--panel-border)'"
        :stroke-width="Math.max(ink?2.2:1,speech.border)" stroke-linejoin="round"/>
    </svg>
    <Transition name="adornment">
      <CharacterMotif v-if="bubble&&speech.ornaments&&mark!=='heart'" :key="mark" class="headpiece"
        :motif="mark" :skin="ui.resolvedSkin.value"/>
    </Transition>
    <slot/>
    <div ref="viewport" class="reply-surface" tabindex="0" role="region" aria-label="角色回复"
      :aria-busy="typing" :class="{comic:speech.comic,line:!bubble}" :style="style"
      @wheel.stop @scroll.passive="trackScroll" @click="click"
      @keydown.enter.self.prevent="typing && finish()" @keydown.space.self="typing && ($event.preventDefault(),finish())">
      <div ref="body" class="reply-copy" />
      <ul v-if="!typing&&sourceLinks.length" class="reply-sources" aria-label="参考来源">
        <li v-for="item in sourceLinks" :key="item.url"><a :href="item.url">{{item.title}}</a></li>
      </ul>
    </div>
    <div v-if="bubble&&speech.ornaments" class="reply-footer" aria-hidden="true">
      <Transition name="adornment">
        <img v-if="mark==='jasmine'" class="thorns" src="../styles/hotaru-thorns.svg" alt="" draggable="false"/>
      </Transition>
      <template v-if="mark==='heart'">
        <i v-if="typing" class="pulse"><b/><b/><b/></i>
        <CharacterMotif class="reply-mark" :motif="mark" :skin="ui.resolvedSkin.value" />
      </template>
    </div>
  </div>
</template>
<style scoped>
.reply-frame {
  position:relative; box-sizing:border-box; width:max-content; max-width:100%; min-width:min(var(--reply-limit,100%),calc(112px + var(--side-width,0px)));
  isolation:isolate; display:flex; flex-direction:column; max-height:min(var(--panel-height),var(--reply-available-height,100000px));
  transform-origin:center bottom; animation:speak-in .22s cubic-bezier(.22,.7,.2,1) both;
}
.reply-frame[data-side=left]{transform-origin:left center}
.reply-frame[data-side=right]{transform-origin:right center}
@keyframes speak-in{from{opacity:.3;transform:scale(.92)}to{opacity:1;transform:none}}
.bubble-outline{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:-1;overflow:visible;filter:drop-shadow(0 1px 1.5px #192b2921)}
.bubble-outline.right{transform:scaleX(-1)}
.reply-frame[data-layered=true]{--lip:#f4f5f7;--lip-edge:#bdc1cb}
.reply-frame[data-layered=true][data-theme=dark]{--lip:#444951;--lip-edge:#636976}
[data-layered=true] .bubble-outline{filter:drop-shadow(0 1px 1.3px #26303c35)}
.headpiece,.thorns,.reply-mark{opacity:var(--mark-alpha)}
.headpiece,.thorns{position:absolute;z-index:2;pointer-events:none;
  filter:drop-shadow(0 1px 1px #22283842);transition:opacity .18s ease}
.headpiece{top:7px;right:calc(2px + var(--tip-inset));width:21px;height:24px}
.headpiece[data-motif=jasmine]{top:1px;right:calc(1px + var(--tip-inset));width:29px;height:34px}
.thorns{left:-5px;bottom:-4px;width:min(46%,76px);height:22px;object-fit:contain;object-position:left bottom}
.reply-frame:has(> .close:is(:hover,:focus-visible)) .headpiece{opacity:0}
.adornment-enter-active,.adornment-leave-active {transition:opacity .26s,transform .32s cubic-bezier(.2,.72,.28,1)}
.adornment-enter-from,.adornment-leave-to {opacity:0;transform:translateY(-2px) scale(.95)}
.reply-footer{position:relative; height:var(--corner-gap);flex:none;pointer-events:none}
.reply-mark{position:absolute;right:10px;bottom:3px;width:60px;height:19px;animation:mark-in 280ms cubic-bezier(.2,.75,.25,1)}
.pulse{display:flex;align-items:center;gap:3px;position:absolute;left:14px;bottom:11px}
.pulse b{width:4px;height:4px;background:var(--panel-accent);border-radius:50%;animation:rise .78s ease-in-out infinite}
.pulse b:nth-child(2){animation-delay:.12s}.pulse b:nth-child(3){animation-delay:.24s}
[data-skin=cream] .pulse b{border-radius:0}
@keyframes mark-in{from{opacity:0;transform:translateY(2px) rotate(4deg)}}
@keyframes rise{0%,80%,100%{opacity:.25}40%{opacity:1;transform:translateY(-3px)}}
@media(prefers-reduced-motion:reduce){.reply-frame,.reply-mark,.pulse b{animation:none}.headpiece,.thorns{transition:none}}
.reply-surface{position:relative;z-index:1;flex:0 1 auto;min-height:0;min-width:0;overflow-anchor:none;
  box-sizing:border-box;padding:min(var(--panel-padding),max(4px,calc((var(--panel-height) - 68px)/2))) min(var(--panel-padding),20%);
  font-size:var(--panel-font);line-height:var(--panel-line);color:var(--panel-text);overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;overflow-wrap:anywhere;scrollbar-width:none;}
.manga .reply-surface{padding-right:clamp(20px,var(--panel-padding),max(20px,calc((var(--reply-limit,320px) - var(--side-width,0px) - 50px)/2)));padding-left:clamp(12px,var(--panel-padding),max(12px,calc((var(--reply-limit,320px) - var(--side-width,0px) - 50px)/2)))}
.decorated .reply-surface{padding-bottom:2px}
/* 换装保持相同的文字宽度，发饰叠化时不触发换行和窗口跳动。 */
.decorated:not([data-mark=heart]) .reply-surface{
  padding-right:clamp(24px,var(--panel-padding),max(24px,calc((var(--reply-limit,320px) - var(--side-width,0px) - 50px)/2)));
  padding-left:clamp(12px,calc(var(--panel-padding) - 2px),max(12px,calc((var(--reply-limit,320px) - var(--side-width,0px) - 50px)/2)));
}
.reply-surface:focus-visible{outline:2px solid var(--panel-highlight);outline-offset:-3px;border-radius:var(--panel-radius)}
.reply-frame[data-typing=false] .reply-copy :deep(p){text-wrap:pretty}
.reply-copy :deep(> :first-child){margin-top:0}
.reply-copy :deep(> :last-child){margin-bottom:0}
.reply-surface::-webkit-scrollbar{display:none}
.reply-surface .reply-sources{list-style:none;padding:8px 0 0;margin:10px 0 0;border-top:1px solid var(--panel-border);font-size:.72em;line-height:1.5}.reply-sources li{margin:3px 0}.reply-sources a{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.reply-surface :deep(> :first-child){margin-top:0}.reply-surface :deep(> :last-child){margin-bottom:0}
.reply-surface.line{border-radius:0;box-shadow:none;outline:none;padding:8px 24px 8px 8px}.reply-surface.line :deep(*){background:transparent;border:0;box-shadow:none;color:inherit}
.reply-surface :deep(p){margin:var(--paragraph-gap,.55em) 0}.reply-surface :deep(h1),.reply-surface :deep(h2),.reply-surface :deep(h3){font-size:1.12em;margin:.7em 0 .3em}
.reply-surface :deep(ul),.reply-surface :deep(ol){padding-left:1.4em;margin:.5em 0}
.reply-surface :deep(pre){white-space:pre-wrap;background:#8882;padding:.6em;border-radius:8px}
.reply-surface :deep(code){font-size:.88em;background:#8882;border-radius:4px;padding:0 .15em}
.reply-surface :deep(blockquote){border-left:3px solid var(--panel-accent);margin:.5em 0;padding-left:.7em;opacity:.85}
.reply-surface :deep(a){color:var(--panel-accent);text-decoration:underline;cursor:pointer}
.reply-surface :deep(table){border-collapse:collapse;font-size:.9em;display:block;max-width:100%;overflow-x:auto}.reply-surface :deep(td),.reply-surface :deep(th){border:1px solid var(--panel-border);padding:.3em}
</style>
<style>
.result-card,.preview-board,.scene-reply{scrollbar-width:thin;scrollbar-color:transparent transparent}
.result-card:hover,.result-card:focus-within,.preview-board:hover,.scene-reply:hover{scrollbar-color:#b3977366 transparent}
.result-card::-webkit-scrollbar{width:6px;height:6px}
.result-card::-webkit-scrollbar-thumb{background:transparent;border-radius:9px}
.result-card:hover::-webkit-scrollbar-thumb{background:#b3977366}
</style>
