<script setup lang="ts">
import { computed,onBeforeUnmount,onMounted,ref,watch } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import { Icon } from '@iconify/vue'
import type { Live2DManifest } from '@shared'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import { resolveExpression,resolveMotion,type AvatarIntentLike } from '../../avatar/avatarSlots'
import { readPreview,writePreview } from '../../avatar/previewCache'
import { resourceCategory,resourceLabel } from '../../avatar/catalog'
import { useAvatarClickPref } from '../../composables/useAvatarClickPref'
import { motionKey } from '../../avatar/clickFeedback'
import { useAppearanceModels } from '../appearanceModels'
import ConsoleMark from './ConsoleMark.vue'
import { api,type PerformanceItem } from '../api'
import PerformanceEditor from './PerformanceEditor.vue'
import AvatarIdleCard from './AvatarIdleCard.vue'
import AvatarClickCard from './AvatarClickCard.vue'
import ModelHealth from './ModelHealth.vue'
import SongClipCard from './SongClipCard.vue'
import type { SongCue } from '../../avatar/songClip'
import { canWearOutfit, HOTARU_OUTFITS } from '../../../../shared/outfits'
import { SONG_LIVE_MODELS } from '../../../../shared/songPerformance'
type PreviewIntent=AvatarIntentLike&{duration_ms?:number;performance?:string}
type Item={id:string;name:string;category:string;detail:string;kind:'motion'|'expression'|'performance';intent:PreviewIntent}
const { role, active, base, current, previewPath } = useAppearanceModels()
const clickPref = useAvatarClickPref()
const wearable=computed(()=>!!base.value && canWearOutfit(role,selected.value,base.value))
const pageSize=ref(12),paused=ref(false)
const models=ref<{path:string;registeredHint:string;name?:string;author?:string}[]>([])
const choice = ref(current.value)
// 所有入口（含歌曲下拉框、切换衣装和历史偏好）共用最终路径检查。
const selected = computed({
  get: () => previewPath(choice.value),
  set: (value: string) => { choice.value = previewPath(value) || current.value },
})
const manifest=ref<Live2DManifest|null>(null),performances=ref<PerformanceItem[]>([])
const stage=ref<InstanceType<typeof Live2DCanvas>>(),tab=ref('motion'),query=ref(''),category=ref('全部'),page=ref(0)
const songMouth=ref(0)
const songPanel=ref<InstanceType<typeof SongClipCard>>()
async function prepareSong(cues:SongCue[]){
 stopStage()
 if(!active()||!selected.value||!stage.value)throw Error('舞台未就绪')
 await stage.value.preloadSong(cues)
}
function songCue(cue:SongCue){if(!active()||!selected.value)return;stage.value?.applyAvatarIntent({motion:cue.motion,motion_index:cue.index,expression:cue.expression,priority:4,source:'song-preview'})}
const busy=ref(false),loading=ref(true),stageFailed=ref(false),generating=ref(false),error=ref(''),status=ref(''),activeItem=ref(''),sendLive=ref(false)
const thumbs=ref<Record<string,string>>({}),modelThumbs=ref<Record<string,string>>({})
const favorites=useLocalStorage<Record<string,string[]>>('yuiro-appearance-favorites-v1',{})
const favKey=computed(()=>`${role}:${selected.value}`)
const favoriteIds=computed(()=>favorites.value?.[favKey.value]??[])
let version=0,work=0,scanVersion=0
const tabs=[['motion','动作'],['expression','表情'],['performance','Agent演出'],['song','歌曲片段'],['click','单击反馈'],['behavior','互动节奏'],['health','资源维护']]
function modelName(m:{path:string;name?:string;registeredHint:string}){return m.name||`${m.registeredHint} · ${m.path.split('/').at(-2)}`}
// 将同角色的多套资源区分开。保留原始名称、作者与路径供检查。
function shortModelName(m: (typeof models.value)[number]): string {
  if (m.path === HOTARU_OUTFITS[0]) return 'Hotaru · 日常'
  if (m.path === HOTARU_OUTFITS[1]) return 'Hotaru · 演出'
  if (m.path === SONG_LIVE_MODELS[0]) return '键盘舞台'
  if (m.path === SONG_LIVE_MODELS[1]) return '键盘舞台 · 轻量'
  if (m.path.startsWith('/live2d/Hotaru Shiomi/016_child_')) return 'Hotaru · 幼年'
  if (m.path === '/live2d/hiyori/Hiyori.model3.json') return 'Hiyori'
  return modelName(m)
}
function modelImage(path:string){
  if(!previewPath(path))return ''
  if(modelThumbs.value[path])return modelThumbs.value[path]
  const file=path==='/live2d/hiyori/Hiyori.model3.json'?'hiyori.png':path==='/live2d/Hotaru Shiomi/016_casual_spring_01/016_casual_spring_01.model3.json'?'hotaru.png':''
  return file?new URL(`./previews/${file}`,window.location.href).href:''
}
async function scan(){
  const ticket=++scanVersion
  models.value=[]
  if (!active()) return
  try {
    const found = await window.yuiro.scanLive2dModels()
    if (ticket !== scanVersion || !active()) return
    models.value = found.filter(m => !!m.path && previewPath(m.path) === m.path)
  } catch (e) {
    if (ticket === scanVersion && active()) error.value = String(e)
  }
}
watch([active,base],scan,{immediate:true})
watch(current,value=>{selected.value=value})
watch([selected,current],async ([path],previous)=>{
  if (path !== previous?.[0]) { loading.value=true; stageFailed.value=false }
  paused.value=false;stage.value?.pausePreview(false)
  const request=++version;work++;manifest.value=null;performances.value=[];activeItem.value='';error.value='';status.value='';sendLive.value=false;page.value=0
  if(!path)return
  const valid=()=>active()&&request===version&&selected.value===path
  try{
    const m=await window.yuiro.inspectPetModel(path)
    if(!valid()||m?.path!==path)return
    manifest.value=m
    if(path===current.value){const response=await api.getPerformances();if(valid())performances.value=response.performances??[]}
  }catch(e){if(valid())error.value=String(e)}
},{immediate:true})
function ready(path:string){if(!active()||path!==selected.value)return;loading.value=false;modelThumbs.value={...modelThumbs.value,[path]:stage.value?.capturePreview()||''}}
function failed(path:string,message:string){if(!active()||path!==selected.value)return;loading.value=false;stageFailed.value=true;error.value=message}
async function applyModel(){
  const path=selected.value
  if(!active()||!path||busy.value||path===current.value||!wearable.value||loading.value||stageFailed.value)return
  busy.value=true;error.value=''
  try{
    const result=await window.yuiro.setPetOutfit(path,role)
    if(!active()||selected.value!==path)return
    if(!result.ok)throw Error('换装未接收')
    status.value='已发送换装请求'
  }catch(e){if(active()&&selected.value===path)error.value=String(e)}finally{busy.value=false}
}
const items=computed<Item[]>(()=>{
  if(tab.value==='motion')return (manifest.value?.motions??[]).map(m=>({id:`m:${motionKey(m)}`,kind:'motion',name:resourceLabel(m.file,m.slot),category:resourceCategory(m.slot),detail:`${m.file.split('/').pop()} · ${m.group} #${m.index} · ${(m.durationMs/1000).toFixed(1)}秒${m.direction?' · '+m.direction:''}`,intent:{expression:'',motion:m.group,motion_index:m.index,duration_ms:m.durationMs||2600}}))
  if(tab.value==='expression')return (manifest.value?.expressions??[]).map(e=>({id:`e:${e.name}`,kind:'expression',name:resourceLabel(e.name,e.slot),category:resourceCategory(e.slot),detail:e.name,intent:{expression:e.name}}))
  if(tab.value==='performance')return performances.value.map(p=>({id:`p:${p.name}`,kind:'performance',name:p.name,category:resourceCategory(p.motion_slot||p.expression_slot||''),detail:p.note||'角色语义演出',intent:{...p,expression:p.expression||(p.expression_slot?undefined:''),performance:p.name}}))
  return []
})
const categories=computed(()=>['全部','收藏',...new Set(items.value.map(x=>x.category))])
const filtered=computed(()=>items.value.filter(x=>(category.value==='全部'||category.value==='收藏'&&favoriteIds.value.includes(x.id)||x.category===category.value)&&`${x.name} ${x.detail}`.toLowerCase().includes(query.value.trim().toLowerCase())))
const visible=computed(()=>pageSize.value?filtered.value.slice(page.value*pageSize.value,page.value*pageSize.value+pageSize.value):filtered.value)
const pages=computed(()=>Math.max(1,Math.ceil(filtered.value.length/(pageSize.value||Math.max(1,filtered.value.length)))))
watch([tab,query,category,pageSize],()=>{work++;page.value=0})
watch(tab,(value,previous)=>{query.value='';category.value='全部';if(value==='song'&&role==='hotaru'&&!SONG_LIVE_MODELS.includes(selected.value))selected.value=SONG_LIVE_MODELS[0];else if(previous==='song')selected.value=current.value})
function favorite(id:string){const list=favoriteIds.value;favorites.value={...favorites.value,[favKey.value]:list.includes(id)?list.filter(x=>x!==id):[...list,id]}}
function cacheKey(item:Item){return `${role}:${item.kind==='expression'?'v3-head':'v2'}:${selected.value}:${item.id}:${JSON.stringify(item.intent)}`}
function canAddClick(item:Item){return !!resolveMotion(manifest.value,item.intent)}
async function previewIntent(intent:PreviewIntent){
  if(!active()||!selected.value)return false
  paused.value=false;stage.value?.pausePreview(false)
  clearTimeout(autoTimer)
  const request=++work,path=selected.value
  let prepared=false
  const valid=()=>request===work&&active()&&path===selected.value
  try{prepared=await stage.value?.preparePreview(intent,valid)||false}
  catch(e){if(valid())error.value=`预览加载失败，可重试：${String(e)}`;return false}
  if(!prepared||!valid())return false
  if(sendLive.value&&selected.value===current.value){
    const motion=resolveMotion(manifest.value,intent),expression=resolveExpression(manifest.value,intent)
    try{await window.yuiro.applyPetIntent({characterId:role,modelPath:current.value,name:intent.performance||'外观预览',expression:expression.name,motion:motion?.group||'',motionIndex:motion?.index,durationMs:intent.duration_ms||motion?.durationMs||1800})}catch(e){if(valid())error.value=String(e)}
  }
  return valid()
}
async function preview(item:Item){
  activeItem.value=item.id;status.value=item.name
  const operation=previewIntent(item.intent),request=work
  if(!await operation)return
  await new Promise(r=>setTimeout(r,450))
  if(request!==work||!active()||!selected.value)return
  const key=cacheKey(item),image=stage.value?.capturePreview(item.kind==='expression')||''
  if(image){thumbs.value[key]=image;void writePreview(key,image)}
}
function stopStage(){activeItem.value='';paused.value=false;stage.value?.pausePreview(false);clearTimeout(autoTimer);work++;songMouth.value=0;stage.value?.cancelPerformance();stage.value?.applyAvatarIntent({expression:''})}
function stopPreview(){songPanel.value?.stop();stopStage();if(sendLive.value&&active()&&current.value)void window.yuiro.stopPetPreview(role,current.value)}

async function generate(){
  if(generating.value||loading.value||stageFailed.value||!active()||!selected.value)return
  const request=++work,path=selected.value;generating.value=true
  const valid=()=>request===work&&active()&&path===selected.value
  try{
    // 先整页读缓存，再逐个生成缺项；缓存命中不会播放舞台。
    const batch=visible.value.map(item=>({item,key:cacheKey(item)}))
    await Promise.all(batch.map(async({key})=>{const cached=await readPreview(key);if(valid()&&cached)thumbs.value[key]=cached}))
    for(const {item,key} of batch){
      if(!valid())break
      if(thumbs.value[key])continue
      try{
        const prepared=await stage.value?.preparePreview(item.intent,valid)
        if(!prepared||!valid())break
        await new Promise(r=>setTimeout(r,180))
        if(!valid())break
        const image=stage.value?.capturePreview(item.kind==='expression')||''
        if(image){thumbs.value[key]=image;void writePreview(key,image)}
      }catch(e){if(valid())error.value=`缩略图生成失败，可点击重试：${String(e)}`}
    }
  }finally{generating.value=false}
}
let autoTimer:ReturnType<typeof setTimeout>|undefined
function queueThumbnails(){
  clearTimeout(autoTimer)
  autoTimer=setTimeout(()=>{if(!active())return;if(generating.value){queueThumbnails();return}void generate()},180)
}
watch([visible,loading],()=>{work++;if(!loading.value&&visible.value.length&&pageSize.value>0)queueThumbnails()})
function addClick(item:Item){if(!active()||!selected.value)return;const motion=resolveMotion(manifest.value,item.intent);if(!motion)return;const pool=clickPref.read(selected.value,manifest.value),key=motionKey(motion);if(!pool.motions.includes(key))clickPref.write(selected.value,{...pool,motions:[...pool.motions,key]});status.value='已加入此模型的单击反馈池'}
onMounted(()=>window.addEventListener('yuiro:models-changed',scan))
onBeforeUnmount(()=>{clearTimeout(autoTimer);version++;work++;scanVersion++;window.removeEventListener('yuiro:models-changed',scan)})
</script>
<template>
 <div class="appearance-studio">
  <header class="studio-heading">
   <h3><Icon icon="solar:t-shirt-linear" width="18" /> 衣装与舞台</h3>
   <span v-if="manifest">{{ manifest.motions.length }} 动作 · {{ manifest.expressions.length }} 表情</span>
   <button class="btn" @click="scan"><Icon icon="solar:refresh-linear" width="14" /> 刷新资源</button>
  </header>
  <div class="model-ribbon" aria-label="模型选择">
   <button v-for="m in models" :key="m.path" class="model-tile" :class="{selected:m.path===selected}"
     :aria-pressed="m.path===selected" :title="[modelName(m),m.author,m.path].filter(Boolean).join('\n')"
     :disabled="busy" @click="selected=m.path">
    <img v-if="modelImage(m.path)" :src="modelImage(m.path)" alt=""/>
    <span v-else class="model-placeholder">
     <Icon :icon="SONG_LIVE_MODELS.includes(m.path) ? 'solar:keyboard-linear' : 'solar:t-shirt-linear'" width="22" />
    </span>
    <strong>{{ shortModelName(m) }}</strong>
    <small>{{ m.path===current ? '当前使用' : base && canWearOutfit(role,m.path,base) ? '可换装' : '仅预览' }}</small>
   </button>
  </div>
  <p v-if="error" class="studio-error" role="alert">{{error}}</p>
  <p v-if="active()&&!base" class="hint">当前角色未配置有效的主模型。</p>
  <div v-if="selected" class="studio-workspace">
   <aside class="preview-pane">
    <div class="studio-stage">
     <div v-if="role==='hiyori'||role==='hotaru'" class="stage-motif" aria-hidden="true">
      <ConsoleMark v-for="n in 3" :key="n" :role="role"/>
     </div>
     <Live2DCanvas ref="stage" :mouth-open="songMouth" :model-path="selected" preview @ready="ready" @failed="failed"/>
     <span v-if="loading" class="stage-loading">加载中…</span>
     <span class="stage-badge">{{ selected===current ? '当前模型' : '仅预览' }}</span>
    </div>
    <div class="preview-controls">
     <p v-if="status" class="preview-status" role="status">{{status}}</p>
     <div class="preview-actions">
      <button v-if="tab!=='song'" class="btn" @click="paused=!paused;stage?.pausePreview(paused)">
       <Icon :icon="paused ? 'solar:play-linear' : 'solar:pause-linear'" width="14" />
       {{paused?'继续预览':'暂停预览'}}
      </button>
      <button class="btn" @click="stopPreview"><Icon icon="solar:stop-linear" width="14" />停止 / 复位</button>
      <button v-if="tab!=='song'" class="btn btn-primary" :disabled="busy||loading||stageFailed||selected===current||!wearable"
       title="仅切换当前角色衣装，保留会话与记忆" @click="applyModel">{{busy?'切换中…':'应用衣装'}}</button>
     </div>
     <label class="hint"><input v-model="sendLive" type="checkbox" :disabled="selected!==current||generating||stageFailed"/>同时在桌宠上试演</label>
    </div>
   </aside>
   <main class="resource-pane">
    <nav class="studio-tabs" aria-label="演出设置"><button v-for="[id,label] in tabs" :key="id" :class="{active:tab===id}" :aria-pressed="tab===id" @click="tab=id">{{label}}</button></nav>
    <template v-if="['motion','expression','performance'].includes(tab)">
     <div v-if="tab==='performance'&&selected!==current" class="hint">仅当前模型可编辑演出。</div>
     <div class="resource-toolbar">
      <input v-model="query" type="search" placeholder="搜索演出资源" aria-label="搜索演出资源"/>
      <select v-model.number="pageSize" aria-label="每页资源数">
       <option :value="12">12 项 / 页</option><option :value="24">24 项 / 页</option><option :value="0">全部</option>
      </select>
      <button class="btn" title="清除筛选" aria-label="清除筛选" @click="query='';category='全部'">
       <Icon icon="solar:restart-linear" width="16" />
      </button>
      <button class="btn" :disabled="loading||stageFailed||generating||!visible.length" title="生成本页预览图" @click="generate">
       <Icon icon="solar:gallery-linear" width="15" />
       {{generating?`${visible.filter(item=>thumbs[cacheKey(item)]).length}/${visible.length}`:'生成预览'}}
      </button>
     </div>
     <div class="category-chips"><button v-for="c in categories" :key="c" :class="{active:category===c}" :aria-pressed="category===c" @click="category=c">{{c}}</button></div>
     <div class="resource-grid">
      <article v-for="item in visible" :key="item.id" class="resource-tile" :class="{playing:activeItem===item.id}">
       <button class="resource-play" :title="item.detail" :disabled="loading||stageFailed" @click="preview(item)">
        <img v-if="thumbs[cacheKey(item)]" :src="thumbs[cacheKey(item)]" alt=""/>
        <span v-else class="resource-placeholder"><Icon icon="solar:play-circle-linear" width="26" /></span>
        <strong>{{item.name}}</strong><small>{{item.detail}}</small>
       </button>
       <div class="tile-actions"><button :aria-label="favoriteIds.includes(item.id)?'取消收藏':'收藏'" @click="favorite(item.id)">{{favoriteIds.includes(item.id)?'★':'☆'}}</button><button v-if="canAddClick(item)" @click="addClick(item)">＋ 单击池</button></div>
      </article>
     </div>
     <p v-if="!filtered.length" class="hint empty-state">暂无匹配资源</p>
     <div class="resource-pages"><button class="btn" :disabled="page===0" @click="work++;page--">上一页</button><span>{{page+1}} / {{pages}} · {{filtered.length}} 项</span><button class="btn" :disabled="page+1>=pages" @click="work++;page++">下一页</button></div>
     <details v-if="tab==='performance'&&selected===current"><summary>编辑 Agent 表情、动作搭配与自定义演出</summary><PerformanceEditor local-preview @preview="previewIntent" @catalog="performances=$event"/></details>
    </template>
    <template v-else-if="tab==='song'"><label v-if="role==='hotaru'" class="hint">演出模型（日常形象不变）<select v-model="selected"><option v-for="(path,i) in SONG_LIVE_MODELS" :key="path" :value="path">{{i===0?'Live 键盘舞台':'Live 键盘舞台 · 轻量版'}}</option></select></label><SongClipCard ref="songPanel" :key="`${role}:${selected}`" :role="role" :model="selected" :manifest="manifest" :ready="!loading&&!stageFailed" :prepare="prepareSong" @mouth="songMouth=$event" @cue="songCue" @stop="stopStage"/></template>
    <AvatarClickCard v-else-if="tab==='click'&&selected===current"/>
    <AvatarIdleCard v-else-if="tab==='behavior'&&selected===current"/>
    <ModelHealth v-else-if="tab==='health'&&selected===current"/>
    <p v-else class="hint empty-state">应用此模型后，可编辑它的互动配置；预览不会修改当前角色。</p>
   </main>
  </div>
 </div>
</template>
<style scoped>
.appearance-studio {
  container: studio / inline-size;
  inline-size: 100%; min-width: 0; max-width: 1500px; margin-inline: auto;
  color: var(--text); overflow-wrap: anywhere;
  --ink: var(--accent-ink, var(--accent));
}
.studio-heading, .studio-heading h3, .btn {
  display: flex; align-items: center; gap: 6px; justify-content: center;
}
.studio-heading { justify-content: flex-start; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.studio-heading h3 { font-size: 14px; font-weight: 600; margin: 0; }
.studio-heading h3 svg { color: var(--ink); }
.studio-heading span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.studio-heading button { margin-left: auto; }
.btn { padding: 6px 10px; font-size: 12px; min-height: 30px; }
.model-ribbon {
  display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px;
  max-height: 204px; overflow-y: auto; margin-bottom: 15px; padding: 3px;
}
.model-tile {
  display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 3px 7px;
  border: 1px solid var(--border); border-radius: var(--radius-md);
  background: var(--card); color: inherit; cursor: pointer; text-align: left;
  padding: 7px 8px; min-width: 0; font-family: inherit;
  transition: border-color .2s, background-color .2s;
}
.model-tile:only-child { grid-column: 1 / -1; }
.model-tile.selected, .resource-tile.playing { border-color: var(--accent); background: var(--accent-soft); }
.model-tile img, .model-placeholder {
  grid-row: 1 / 3; width: 34px; height: 44px; align-self: center; object-fit: contain;
}
.model-placeholder { display: grid; place-items: center; color: var(--ink); }
.model-tile strong, .model-tile small, .resource-play small {
  display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.model-tile strong { align-self: end; font-size: 12px; font-weight: 600; }
.model-tile small { font-size: 11px; color: var(--muted); }
.model-tile.selected small { color: var(--ink); }
.studio-error { color: var(--err); font-size: 12px; }
.studio-workspace {
  display: grid; grid-template-columns: minmax(236px, .78fr) minmax(0, 1.4fr);
  gap: 18px; align-items: start;
}
.preview-pane { position: sticky; top: 10px; min-width: 0; }
.studio-stage {
  height: clamp(228px, 49vh, 580px); position: relative; overflow: hidden;
  border: 1px solid var(--border); border-radius: var(--radius-lg);
  background: radial-gradient(ellipse 46% 52% at 50% 46%, var(--card) 48%, transparent 100%),
    linear-gradient(155deg, var(--card), var(--accent-soft)), var(--card);
}
.studio-stage::before {
  content: ''; position: absolute; inset: 14% 19%; border-radius: 50%;
  border: 1px solid var(--accent-soft); transform: rotate(12deg);
  box-shadow: 0 0 0 8px var(--card), 0 0 0 9px var(--accent-soft);
  pointer-events: none;
}
.studio-stage :deep(.live2d-canvas) { position: relative; }
.stage-motif { position:absolute; inset:0; pointer-events:none; color:var(--ink); }
.stage-motif svg { position:absolute; opacity:.4; width:9%; right:10%; top:14%; transform:rotate(15deg); }
.stage-motif svg:nth-child(2) { width:5%; right:20%; top:11%; opacity:.22; }
.stage-motif svg:last-child { width:12%; left:8%; top:76%; opacity:.24; transform:rotate(-12deg); }
[data-role=hiyori] .studio-stage::before {
  inset:9% 8%; border-radius:var(--radius-md); transform:none; box-shadow:none;
  background: radial-gradient(var(--accent-soft) 1.4px, transparent 1.6px) center / 13px 13px;
}
[data-role=hiyori] .stage-motif svg { top:14%; width:6%; opacity:.8; transform:none; }
[data-role=hiyori] .stage-motif svg:nth-child(2) { right:18%; opacity:.52; }
[data-role=hiyori] .stage-motif svg:last-child { left:auto; right:26%; opacity:.24; }
.stage-badge, .stage-loading {
  position: absolute; left: 10px; top: 10px; font-size: 11px; color: var(--text-soft);
  background: var(--card); padding: 5px 8px; border-radius: 20px;
}
.stage-loading { top: auto; bottom: 10px; }
.preview-controls { display: grid; gap: 10px; margin-top: 12px; }
.preview-status { font-size: 12px; line-height: 1.6; color: var(--ink); margin: 0; }
.preview-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.preview-actions .btn { flex: 1 0 auto; }
.preview-controls label { display: flex; align-items: center; gap: 6px; }
.resource-pane { container: resources / inline-size; min-width: 0; }
.studio-tabs, .category-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; margin-bottom: 12px; }
.studio-tabs { padding-bottom: 10px; border-bottom: 1px solid var(--border-soft); }
.studio-tabs button, .category-chips button, .tile-actions button {
  font: inherit; font-size: 12px; border: 0; border-radius: var(--radius-sm);
  padding: 6px 9px; background: transparent; color: var(--text-soft); cursor: pointer;
  transition: background-color .18s, color .18s;
}
.studio-tabs button { padding: 7px 10px; }
.studio-tabs button.active { background: var(--accent); color: var(--on-accent, white); font-weight: 600; }
.category-chips button { font-size: 11px; border-radius: 20px; }
.category-chips button.active { background: var(--accent-soft); color: var(--ink); font-weight: 600; }
.resource-toolbar { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.resource-toolbar input, .resource-pane select {
  min-width: 0; max-width: 100%; background: var(--input); border: 1px solid var(--border);
  border-radius: var(--radius-sm); color: inherit; padding: 6px 8px; font: inherit; font-size: 12px;
}
.resource-toolbar input { flex: 1 0 112px; }
.resource-toolbar .btn { min-width: 32px; }
.resource-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 128px), 1fr)); gap: 10px;
}
.resource-tile {
  display: flex; flex-direction: column; overflow: hidden; min-width: 0;
  border: 1px solid var(--border-soft); border-radius: var(--radius-md); background: var(--card);
  transition: border-color .2s, box-shadow .2s;
}
.resource-play {
  display: flex; flex-direction: column; gap: 6px; flex: 1; width: 100%; border: 0;
  padding: 8px; background: none; color: inherit; cursor: pointer; text-align: left; font: inherit;
}
.resource-play img, .resource-placeholder {
  width: 100%; height: 112px; object-fit: contain; border-radius: var(--radius-sm);
  background: linear-gradient(150deg, var(--accent-soft), transparent);
}
.resource-placeholder { display: grid; place-items: center; color: var(--ink); }
.resource-play strong { font-size: 12px; line-height: 1.4; font-weight: 600; }
.resource-play small { font-size: 10px; color: var(--muted); }
.tile-actions {
  display: flex; flex-wrap: wrap; justify-content: space-between; padding: 2px 4px;
  border-top: 1px solid var(--border-soft);
}
.tile-actions button { font-size: 11px; color: var(--ink); }
.tile-actions button:first-child { font-size: 14px; padding: 3px 9px; }
.resource-play:focus-visible, .tile-actions button:focus-visible { outline-offset: -3px; }
.model-tile:hover, .resource-tile:hover, .resource-tile:focus-within {
  border-color: var(--accent); box-shadow: var(--shadow-soft);
}
.studio-tabs button:not(.active):hover, .category-chips button:hover, .tile-actions button:hover {
  background: var(--accent-soft); color: var(--ink);
}
.resource-pages {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: center;
  gap: 12px; margin-top: 16px; font-size: 12px; color: var(--muted);
}
details { margin-top: 16px; }
summary { cursor: pointer; font-size: 12px; color: var(--text-soft); padding: 10px 0; }
.empty-state { padding: 24px; text-align: center; }
.resource-pane :deep(.song-card :is(fieldset, label, input, select)) { min-width: 0; max-width: 100%; }

@container studio (width < 735px) {
  .model-ribbon { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@container studio (width < 650px) {
  .studio-workspace { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .preview-pane {
    position: static; display: grid; grid-template-columns: 46% minmax(0,1fr); gap: 14px; align-items: center;
  }
  .studio-stage { height: clamp(176px, 39vh, 246px); }
  .preview-controls { margin-top: 0; }
  .model-tile { grid-template-columns: 26px minmax(0, 1fr); padding: 6px; gap: 2px 5px; }
  .model-tile img, .model-placeholder { width: 26px; height: 38px; }
}
@container studio (width < 442px) {
  .model-ribbon { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .preview-actions .btn { width: 100%; }
}
@container resources (width < 620px) {
  .resource-pane :deep(.pe-row) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .resource-pane :deep(.pe-emotions) { grid-template-columns: 1fr; }
  .resource-pane :deep(:is(.pe-select, .pe-input)) { min-width: 0; }
  .resource-pane :deep(:is(.pe-profile, .pe-actions, .mh-actions)) { flex-wrap: wrap; }
}
@container resources (width < 376px) {
  .resource-toolbar input { flex-basis: 100%; }
}
@media (prefers-reduced-motion: no-preference) {
  .stage-motif svg { transition: translate .6s var(--ease, ease), opacity .6s; }
  .studio-stage:hover .stage-motif svg { translate:0 -4px; opacity:.78; }
  .studio-stage:hover .stage-motif svg:nth-child(2) { transition-delay:80ms; }
  .studio-stage:hover .stage-motif svg:last-child { transition-delay:160ms; }
  .model-tile img, .model-placeholder, .resource-placeholder svg {
    transition: transform .3s var(--ease, ease);
  }
  .model-tile:hover img, .model-tile:hover .model-placeholder, .resource-play:hover svg {
    transform: translateY(-2px) scale(1.06);
  }
  .resource-play img { animation: thumbnail-in .28s var(--ease, ease-out); }
}
@keyframes thumbnail-in { from { opacity: 0; transform: translateY(3px); } }
</style>
