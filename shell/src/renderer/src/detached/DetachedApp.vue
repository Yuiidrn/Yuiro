<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref } from 'vue'
import type { DetachedContent, UiKind, DetachedAction } from '../../../shared/detachedUi'
import CharacterMotif from '../components/CharacterMotif.vue'
import ResultCard from '../components/ResultCard.vue'
import type { ResultCardItem } from '../composables/useResultCardPref'
import ReplySurface from '../components/ReplySurface.vue'
import { useUiAppearance } from '../composables/useUiAppearance'
import { safeSongCover } from '../avatar/songArtwork'
const ui=useUiAppearance()
const requestedKind=new URLSearchParams(location.search).get('kind')
const kind:UiKind=requestedKind==='songClips'?'songClips':requestedKind==='sources'?'sources':requestedKind==='results'?'results':'speech'
document.title=kind==='songClips'?'Yuiro 歌曲片段演出':kind==='speech'?'Yuiro 回复':kind==='sources'?'Yuiro 来源':'Yuiro 结果'
const state=ref<DetachedContent|null>(null)
const root=ref<HTMLElement>()
const availableHeight=ref(screen.availHeight>16?screen.availHeight-16:1000)
function updateAvailableHeight():void {if(screen.availHeight>16)availableHeight.value=screen.availHeight-16}
const card=computed(()=>kind==='songClips'?state.value?.songClips:kind==='sources'?state.value?.sources:state.value?.results)
const clips=computed(()=>state.value?.songClips?.items??[])
const content=computed(()=>kind==='speech'?state.value?.speech:card.value)
const items=computed(()=>(card.value?.items??[]) as ResultCardItem[])
const style=computed(()=>{
  const max=Math.min(content.value?.width??224,kind==='speech'||screen.availWidth<=16?1024:screen.availWidth-16)
  const panel=ui.style(kind==='speech'?'speech':card.value?.kind==='source'?'source':'music')
  if(kind==='speech')return {...panel,width:'max-content',maxWidth:max+'px','--reply-limit':max+'px',borderRadius:'0',
    '--reply-available-height':(state.value?.speech.availableHeight??availableHeight.value)+'px'}
  return {...panel,width:max+'px',borderRadius:'var(--panel-radius)',
    '--panel-bg':`rgba(var(--panel-rgb),${card.value?.alpha??.96})`}
})
function openLink(url:string):void {void window.yuiro.openExternal(url)}
function action(index?:number,dismiss=false,action:DetachedAction['action']='pick'):void {
  if(state.value)window.yuiro.detachedAction({kind,key:state.value.key,index,dismiss,action})
}
let off:(()=>void)|undefined
let observer:ResizeObserver|undefined
async function measure():Promise<void> {
  await nextTick()
  if(root.value&&state.value&&(kind!=='speech'||state.value.speech.visible))window.yuiro.detachedSize({width:root.value.offsetWidth,height:root.value.offsetHeight,key:state.value.key})
}
onMounted(()=>{
  window.addEventListener('resize',updateAvailableHeight)
  off=window.yuiro.onDetachedState(s=>{state.value=s;void measure()})
  observer=new ResizeObserver(()=>void measure())
  if(root.value)observer.observe(root.value)
  window.yuiro.detachedReady()
})
onBeforeUnmount(()=>{off?.();observer?.disconnect();window.removeEventListener('resize',updateAvailableHeight)})
</script>
<template>
  <main ref="root" class="surface" :class="{line:kind==='speech'&&ui.settings.value.speech.mode==='line'}" :style="style" :data-kind="kind">
    <button v-if="kind!=='speech'" class="close" aria-label="收起" @click="action(undefined,true)">×</button>
    <ReplySurface :motif="state.speech.motif" v-if="kind==='speech'&&state?.speech.visible" :key="state.speech.id" :id="state.speech.id" :finish="state.speech.finish" :text="state.speech.text" :sources="state?.speech.sources" :alpha="state?.speech.alpha??.92" :tail-side="state?.speech.tailSide" :tip-y="state?.speech.tipY" @link="openLink">
      <button class="close" aria-label="收起" @click="action(undefined,true)">×</button>
    </ReplySurface>
    <section v-if="kind==='songClips' && clips.length" class="clip-surface" aria-label="歌曲片段演出">
      <header><CharacterMotif :motif="state?.speech.motif" :skin="ui.resolvedSkin.value" :style="{width:state?.speech.motif==='heart'?'48px':'18px'}"/>歌曲片段</header>
      <div class="clip-list" :style="{maxHeight:Math.min(360,availableHeight-64)+'px'}">
        <button v-for="(clip,index) in clips" :key="index" class="clip-row" @click="action(index)">
          <span class="clip-cover">
            <img v-if="safeSongCover(clip.cover)" :src="safeSongCover(clip.cover)" alt="">
            <span v-else class="clip-fallback" aria-hidden="true">{{ui.resolvedSkin.value==='lily'?'✿':'♥'}}</span>
          </span>
          <span class="clip-label"><strong>{{clip.title}}</strong><small>{{clip.stage}}</small></span>
          <span class="clip-play" aria-hidden="true">▶</span>
        </button>
      </div>
    </section>
    <ResultCard :motif="state?.speech.motif" v-else-if="kind!=='speech'&&card" detached :rect="null" :title="card.title" :kind="card.kind" :items="items" :playback="card.playback" :busy="card.busy" :music-notice="card.musicNotice" @pick="item=>action(items.indexOf(item))" @official="item=>action(items.indexOf(item),false,'open_official')" @client="item=>action(items.indexOf(item),false,'client_play')" @control="v=>action(undefined,false,v==='pause'?'client_pause':v==='resume'?'client_resume':v==='like'?'client_like':'client_unlike')" @queue="v=>action(undefined,false,v)" @recover="v=>action(undefined,false,v==='connect'?'music_connect':'music_library')"/>
  </main>
</template>
<style>
*{box-sizing:border-box}html,body,#app{margin:0;background:transparent;overflow:hidden;font-family:'Segoe UI','Microsoft YaHei',sans-serif;color:#29221c}
.surface{position:relative;min-height:40px;max-width:1024px;border-radius:16px;overflow:hidden;--radius-sm:6px;--dur-fast:120ms;--ease-out:ease-out}
.close{position:absolute;right:10px;top:9px;z-index:30;border:0;border-radius:50%;background:transparent;color:var(--panel-accent,#8c775b);font-size:16px;cursor:pointer;width:22px;height:22px}
.search-status{margin:0;padding:14px 30px 10px 14px;background:var(--panel-bg,#fff8ed);font-size:13px;line-height:1.6}
.surface[data-kind=speech] .close{right:calc(7px + var(--tip-inset,0px));top:7px;background:rgb(var(--panel-rgb))}
.close:hover,.surface[data-kind=speech] .close:hover{background:var(--panel-wash);color:var(--panel-accent)}
.surface .close{transition:opacity .18s ease,background .18s ease}
.surface[data-kind=speech] .reply-frame{max-width:inherit}
.surface[data-kind=speech].line .close{top:2px;right:2px}
.surface .close{opacity:0}.surface:hover .close,.surface:focus-within .close{opacity:1}
.surface .decorated:not([data-mark=heart]) .close:not(:hover,:focus-visible){opacity:0}
.surface[data-kind=songClips] .close{opacity:1;top:13px;right:13px}
.clip-surface{background:var(--panel-bg);color:var(--panel-text);border:1px solid color-mix(in srgb,var(--panel-accent) 24%,transparent);border-radius:16px;padding:14px 10px 10px}
.clip-surface header{display:flex;align-items:center;gap:5px;padding:0 30px 12px 6px;font-size:14px;font-weight:650;letter-spacing:.08em}
.clip-list{display:grid;gap:5px;overflow-y:auto;scrollbar-width:thin}
.clip-row{display:grid;grid-template-columns:50px minmax(0,1fr) 22px;align-items:center;gap:10px;width:100%;border:0;border-radius:11px;padding:6px;color:inherit;background:transparent;text-align:left;cursor:pointer}
.clip-row:hover,.clip-row:focus-visible{background:color-mix(in srgb,var(--panel-accent) 15%,transparent)}
.clip-cover{width:50px;height:50px;border-radius:8px;overflow:hidden;background:var(--panel-wash);color:var(--panel-accent)}
.clip-cover img{width:100%;height:100%;object-fit:cover;display:block}
.clip-fallback{display:grid;place-items:center;height:100%;font-size:27px}
.clip-label{display:grid;gap:4px}.clip-label strong,.clip-label small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.clip-label strong{font-size:13px;font-weight:650}.clip-label small{font-size:11px;opacity:.72}
.clip-play{display:grid;place-items:center;width:22px;height:22px;border-radius:50%;color:var(--panel-accent);font-size:10px}
</style>
