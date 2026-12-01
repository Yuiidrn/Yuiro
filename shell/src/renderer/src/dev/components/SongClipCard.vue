<script setup lang="ts">
import { computed,nextTick,onBeforeUnmount,ref,watch } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import type { Live2DManifest } from '@shared'
import { clipBounds,cuesAtStart,parseSongCues,type SongClip,type SongCue } from '../../avatar/songClip'
import { songAudioKey,saveSongAudio,readSongAudio,deleteSongAudio } from '../../avatar/songAudioStore'
import { SONG_LIVE_MODELS } from '../../../../shared/songPerformance'
import {encodeSongCover, safeSongCover, SONG_ALBUM_COVERS} from '../../avatar/songArtwork'
const props=defineProps<{role:string;model:string;manifest:Live2DManifest|null;ready:boolean;prepare:(cues:SongCue[])=>Promise<void>;desktopHost?:boolean}>()
const emit=defineEmits<{mouth:[value:number];cue:[value:SongCue];stop:[];ended:[];subtitle:[value:string]}>()
const library=useLocalStorage<Record<string,SongClip[]>>('yuiro-song-clips-v1',{})
const albumCovers=useLocalStorage<Record<string,string>>(SONG_ALBUM_COVERS,{})
const key=computed(()=>`${props.role}:${props.model}`),selected=ref('')
const slots=computed(()=>library.value[key.value]||[])
const clip=computed(()=>slots.value.find(x=>x.id===selected.value))
async function changeCover(event: Event, album: boolean) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  if (!file) return
  const owner = key.value, id = selected.value
  try {
    const cover = await encodeSongCover(file)
    if (owner !== key.value) return
    if (album) albumCovers.value = {...albumCovers.value,[owner]:cover}
    else if (id === selected.value) update('cover',cover)
    error.value = ''
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取封面'
  }
}
function removeAlbumCover() {
  const next = {...albumCovers.value}
  delete next[key.value]
  albumCovers.value = next
}
const playing=ref(false),preparing=ref(false),error=ref(''),filename=ref(''),vocalName=ref(''),position=ref(0),lyric=ref(''),translation=ref('')
const cueTime=ref(0),cueText=ref(''),cueTranslation=ref(''),cueMotion=ref(''),cueExpression=ref('')
const desktopStatus=ref(''),desktopRequest=ref(''),saving=ref(false)
const canDesktop=computed(()=>props.role==='hotaru'&&SONG_LIVE_MODELS.includes(props.model))
const offStatus=window.yuiro?.on?.(event=>{
 if(event.type==='song:status'&&event.status.requestId===desktopRequest.value){
  desktopStatus.value=event.status.message
  if(['finished','cancelled','error'].includes(event.status.state))desktopRequest.value=''
 }
})
async function desktopPlay(){
 stop()
 if(!clip.value||!canDesktop.value||saving.value)return
 const requestId=crypto.randomUUID();desktopRequest.value=requestId;desktopStatus.value='正在请求桌面演出…'
 try{const result=await window.yuiro.startSongClip({requestId,characterId:props.role,modelPath:props.model,clipId:clip.value.id})
 if(!result.ok)throw Error(result.message||'桌宠未接收演出')
 }catch(e){desktopStatus.value=String(e);desktopRequest.value=''}
}
function stopDesktop(){if(desktopRequest.value)void window.yuiro.stopSongClip(desktopRequest.value)}
function appendCue(){
 try{if(!clip.value||!props.manifest)return;const rows=parseSongCues(clip.value.cues,props.manifest)
 const motion=props.manifest.motions.find(m=>`${m.group}#${m.index}`===cueMotion.value)
 rows.push({at:cueTime.value,text:cueText.value||undefined,translation:cueTranslation.value||undefined,motion:motion?.group,index:motion?.index,expression:cueExpression.value||undefined})
 const value=JSON.stringify(rows.sort((a,b)=>a.at-b.at),null,2);parseSongCues(value,props.manifest);update('cues',value);error.value=''
 }catch(e){error.value=String(e)}
}
let context:AudioContext|null=null,source:AudioBufferSourceNode|null=null,vocal:AudioBufferSourceNode|null=null,analyser:AnalyserNode|null=null
let gain:GainNode|null=null,mute:GainNode|null=null,raf=0,epoch=0,clock=0,next=0
let buffer:AudioBuffer|null=null,voice:AudioBuffer|null=null,cues:SongCue[]=[],samples=new Float32Array(512)
let activeClip:SongClip|null=null
function add(){const id=crypto.randomUUID();library.value={...library.value,[key.value]:[...slots.value,{id,title:'新的演出片段',start:0,end:15,volume:.6,cues:'[]'}]};selected.value=id}
function update(field:keyof SongClip,value:string|number){if(!clip.value)return;library.value={...library.value,[key.value]:slots.value.map(x=>x.id===selected.value?{...x,[field]:value}:x)}}
function stop(){epoch++;activeClip=null;cancelAnimationFrame(raf);playing.value=false;preparing.value=false;for(const node of [source,vocal]){try{node?.stop()}catch{}node?.disconnect()}source=null;vocal=null;analyser?.disconnect();gain?.disconnect();mute?.disconnect();analyser=null;gain=null;mute=null;emit('mouth',0);emit('stop')}
async function dispose(){stop();const old=context;context=null;buffer=null;voice=null;filename.value='';vocalName.value='';await old?.close()}
watch(key,()=>{void dispose();selected.value=slots.value[0]?.id||''},{immediate:true})
watch(selected,()=>{void dispose();error.value='';lyric.value='';translation.value=''})
function remove(){stopDesktop();stop();void deleteSongAudio(songAudioKey(props.role,props.model,selected.value)).catch(e=>error.value=String(e));library.value={...library.value,[key.value]:slots.value.filter(x=>x.id!==selected.value)};selected.value=slots.value[0]?.id||''}
async function choose(event:Event,isVocal=false){
 const input=event.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file)return
 stop();const token=epoch,storageKey=songAudioKey(props.role,props.model,selected.value);error.value=''
 try{
  if(file.size>20*1024*1024)throw Error('单文件最多20MB')
  const ctx=context??(context=new AudioContext({sampleRate:44100}))
  const decoded=await ctx.decodeAudioData(await file.arrayBuffer())
  if(token!==epoch||ctx!==context)return
  if(decoded.duration>600||decoded.length*decoded.numberOfChannels>24000000)throw Error('音频超过10分钟或解码预算，请先裁切')
  if(!props.desktopHost&&typeof window.yuiro?.saveSongAudio==='function'){
   saving.value=true
   try{await saveSongAudio(storageKey,isVocal?'vocal':'main',file)}finally{saving.value=false}
   if(token!==epoch||ctx!==context)return
  }
  if(isVocal){voice=decoded;vocalName.value=file.name}else{buffer=decoded;filename.value=file.name}
 }catch(e){if(token===epoch)error.value=String(e)}
}
function apply(c:SongCue){if(c.text!==undefined){lyric.value=c.text;translation.value=c.translation||'';emit('subtitle',c.text+(c.translation?'\n'+c.translation:''))}if(c.motion!==undefined||c.expression!==undefined)emit('cue',c)}
function finish(){stop();emit('ended')}
function tick(){
 if(!playing.value||!context||!activeClip)return
 if(context.state!=='running'){emit('mouth',0);raf=requestAnimationFrame(tick);return}
 if(context.currentTime<clock){raf=requestAnimationFrame(tick);return}
 position.value=activeClip.start+context.currentTime-clock
 if(position.value>=activeClip.end){finish();return}
 const due:SongCue[]=[]
 while(next<cues.length&&cues[next].at<=position.value)due.push(cues[next++])
 // 卡帧后只接管最新状态，不把漏过的整串动作高速补播。
 if(due.length)cuesAtStart(due,position.value).forEach(apply)
 if(analyser){analyser.getFloatTimeDomainData(samples);let energy=0;for(const v of samples)energy+=v*v;emit('mouth',Math.min(1,Math.sqrt(energy/samples.length)*5))}
 raf=requestAnimationFrame(tick)
}
async function play(){
 stop();const token=epoch;error.value='';lyric.value='';translation.value=''
 try{
  if(!clip.value||!props.manifest||!props.ready||!buffer||!context)throw Error('先选择片段、音频，并等待模型就绪')
  const snapshot={...clip.value}
  const presence=JSON.parse(localStorage.getItem('yuiro-avatar-status')||'{}').presence
  if(presence&&presence!=='idle')throw Error('桌宠正在交互，请结束对话后再排演')
  clipBounds(snapshot.start,snapshot.end,buffer.duration)
  if(voice&&voice.duration<snapshot.end)throw Error('人声轨长度不足；需与主音轨同一起点')
  cues=parseSongCues(snapshot.cues,props.manifest);activeClip=snapshot
  preparing.value=true
  await props.prepare(cues.filter(c=>c.at<=snapshot.end))
  if(token!==epoch)return
  await context.resume();if(token!==epoch)return
  gain=context.createGain();gain.gain.value=Math.max(0,Math.min(1,snapshot.volume));gain.connect(context.destination)
  analyser=context.createAnalyser();analyser.fftSize=512
  source=context.createBufferSource();source.buffer=buffer;source.connect(gain)
  if(voice){vocal=context.createBufferSource();vocal.buffer=voice;vocal.connect(analyser);mute=context.createGain();mute.gain.value=0;analyser.connect(mute);mute.connect(context.destination)}else source.connect(analyser)
  clock=context.currentTime+.08;next=cues.findIndex(c=>c.at>snapshot.start);if(next<0)next=cues.length
  playing.value=true;preparing.value=false
  source.onended=()=>{if(token===epoch)finish()}
  source.start(clock,snapshot.start,snapshot.end-snapshot.start)
  vocal?.start(clock,snapshot.start,snapshot.end-snapshot.start)
  // 起点快照也只在真实时钟到达排期点后发出。
  const initial=cuesAtStart(cues,snapshot.start);let begun=false
  const begin=()=>{if(token!==epoch||!playing.value)return;if(context!.currentTime>=clock){if(!begun){initial.forEach(apply);begun=true}tick()}else raf=requestAnimationFrame(begin)}
  raf=requestAnimationFrame(begin)
  return true
 }catch(e){if(token===epoch){stop();error.value=String(e)}return false}
}
async function playSaved(id:string,autoPlay=true):Promise<void>{
 error.value=''
 try{
 library.value=JSON.parse(localStorage.getItem('yuiro-song-clips-v1')||'{}')
 selected.value=id;await nextTick()
 if(!clip.value)throw Error('片段不存在，请在调试台重新选择')
 const selection=epoch
 const files=await readSongAudio(songAudioKey(props.role,props.model,id))
 if(selection!==epoch)throw Error('片段加载已取消')
 if(!files.main)throw Error('片段音频未保存，请重新选择歌曲音频')
 let before=epoch
 await choose({target:{files:[files.main],value:''}} as unknown as Event)
 if(epoch!==before+1)throw Error('主音轨加载已取消')
 if(!buffer)throw Error(error.value||'主音轨加载失败')
 if(files.vocal){before=epoch;await choose({target:{files:[files.vocal],value:''}} as unknown as Event,true);if(epoch!==before+1)throw Error('人声轨加载已取消');if(!voice)throw Error(error.value||'人声轨加载失败')}
 if(autoPlay&&!await play())throw Error(error.value||'播放已取消')
 }catch(e){error.value=String(e);if(autoPlay)throw e}
}
function visibility(){if(document.hidden)stop()}
function petActivity(event:StorageEvent){
 if(event.key!=='yuiro-avatar-status'||(!playing.value&&!preparing.value))return
 try{if(JSON.parse(event.newValue||'{}').presence!=='idle')stop()}catch{stop()}
}
document.addEventListener('visibilitychange',visibility)
window.addEventListener('storage',petActivity)
onBeforeUnmount(()=>{offStatus?.();document.removeEventListener('visibilitychange',visibility);window.removeEventListener('storage',petActivity);void dispose()})
defineExpose({stop,playSaved})
</script>
<template>
 <section class="song-card">
  <h3>歌曲片段 · 本地排演</h3>
  <p class="hint">左侧可本地排演。片段与音频按角色/模型保存在本机；Hotaru Live 模型可发送至桌宠演出，不调用TTS或外部播放器。聊天、开启麦克风或换角优先停止演出。</p>
  <div class="row"><select v-model="selected" aria-label="演出片段"><option value="">选择片段</option><option v-for="s in slots" :key="s.id" :value="s.id">{{s.title}}</option></select><button class="btn" @click="add">新增</button><button class="btn" :disabled="!clip" @click="remove">删除</button></div>
  <template v-if="clip">
   <label>片段名称<input :value="clip.title" :disabled="playing||preparing" @input="update('title',($event.target as HTMLInputElement).value)"/></label>
   <div class="song-cover-settings">
    <div><img v-if="safeSongCover(clip.cover)" :src="safeSongCover(clip.cover)" alt="片段封面">
     <label>片段封面<input type="file" accept="image/png,image/jpeg,image/webp" @change="changeCover($event,false)"></label>
     <button v-if="clip.cover" class="btn" @click="update('cover','')">移除</button></div>
    <div><img v-if="safeSongCover(albumCovers[key])" :src="safeSongCover(albumCovers[key])" alt="专辑封面">
     <label>专辑封面（此舞台的默认封面）<input type="file" accept="image/png,image/jpeg,image/webp" @change="changeCover($event,true)"></label>
     <button v-if="albumCovers[key]" class="btn" @click="removeAlbumCover">移除</button></div>
   </div>
   <label>歌曲音频<input type="file" accept="audio/*" @change="choose($event)"/>{{filename||'未选择'}}</label>
   <button v-if="!desktopHost" class="btn" :disabled="playing||preparing||saving" @click="playSaved(selected,false)">读取本机已保存音轨</button>
   <label>可选：同起点人声轨（仅驱动口型，不重复播放）<input type="file" accept="audio/*" @change="choose($event,true)"/>{{vocalName||'未选择：暂用混音能量，乐器声也可能开口'}}</label>
   <div class="row"><label>起点（秒）<input type="number" min="0" step="0.1" :disabled="playing||preparing" :value="clip.start" @input="update('start',Number(($event.target as HTMLInputElement).value))"/></label><label>终点（秒）<input type="number" min="0" step="0.1" :disabled="playing||preparing" :value="clip.end" @input="update('end',Number(($event.target as HTMLInputElement).value))"/></label></div>
   <label>音量<input type="range" min="0" max="1" step="0.05" :disabled="playing" :value="clip.volume" @input="update('volume',Number(($event.target as HTMLInputElement).value))"/></label>
   <fieldset :disabled="playing||preparing"><legend>添加演出时刻</legend>
    <p v-if="manifest&&!manifest.expressions.length" class="hint">当前模型没有独立表情文件，先使用动作内的表情；不能套用日常模型的表情名称。</p>
    <label>原歌曲时间（秒）<input v-model.number="cueTime" type="number" min="0" step="0.1"/></label>
    <label>歌词<input v-model="cueText" placeholder="可留空，只编排动作"/></label><label>中文译文<input v-model="cueTranslation"/></label>
    <label>演奏/动作<select v-model="cueMotion"><option value="">保持当前动作</option><option v-for="m in manifest?.motions||[]" :key="`${m.group}#${m.index}`" :value="`${m.group}#${m.index}`">{{m.file.split('/').pop()}} · {{(m.durationMs/1000).toFixed(1)}}秒</option></select></label>
    <label>表情<select v-model="cueExpression"><option value="">保持当前表情</option><option v-for="e in manifest?.expressions||[]" :key="e.name" :value="e.name">{{e.name}}</option></select></label><button class="btn" @click="appendCue">加入时间轴</button>
   </fieldset>
   <details><summary>查看 / 编辑时间轴（高级）</summary><textarea rows="9" :disabled="playing||preparing" :value="clip.cues" @input="update('cues',($event.target as HTMLTextAreaElement).value)"/></details>
   <p class="hint">例：[{"at":0,"text":"自备歌词","translation":"中文译文","motion":"Motion","index":0}]。动作必须属于当前模型，不能把普通立绘的索引套到Live模型；素材动作播完不自动随机续播，可在时间轴明确编排下一段。</p>
   <div class="row"><button class="btn btn-primary" :disabled="playing||preparing||!ready||saving||!!desktopRequest" @click="play">{{preparing?'准备资源…':'播放片段'}}</button><button class="btn" @click="stop">停止 / 复位</button><span>{{position.toFixed(1)}}s</span></div>
   <div v-if="canDesktop&&!desktopHost" class="row"><button class="btn" :disabled="playing||preparing||saving||!!desktopRequest" @click="desktopPlay">在桌宠上演出</button><button v-if="desktopRequest" class="btn" @click="stopDesktop">停止桌面演出</button><small>{{desktopStatus}}</small></div>
   <p aria-live="polite">{{lyric}}<br/><small>{{translation}}</small></p>
  </template>
  <p v-if="error" role="alert">{{error}}</p>
 </section>
</template>
<style scoped>
.song-card{display:flex;flex-direction:column;gap:14px;padding:16px}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}label{display:flex;flex-direction:column;gap:6px}input,select,textarea{max-width:100%;background:var(--card-head);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:8px}textarea{font-family:monospace}
.song-cover-settings{display:grid;gap:8px;margin:10px 0}.song-cover-settings>div{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.song-cover-settings img{width:54px;height:54px;object-fit:cover;border-radius:8px}
</style>
