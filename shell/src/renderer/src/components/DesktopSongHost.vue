<script setup lang="ts">
import { nextTick,onBeforeUnmount,ref,watch } from 'vue'
import type { Live2DManifest } from '@shared'
import type Live2DCanvas from './Live2DCanvas.vue'
import SongClipCard from '../dev/components/SongClipCard.vue'
import type { SongCue } from '../avatar/songClip'
import {sameSongOwner,validSongRequest,type SongOwner,type SongPlayRequest,type SongStatus} from '../../../shared/songPerformance'
const props=defineProps<{owner:SongOwner;blocked:boolean;stage:InstanceType<typeof Live2DCanvas>|null}>()
const emit=defineEmits<{state:[value:{active:boolean;modelPath:string;mouth:number;subtitle:string;title:string}]}>()
const panel=ref<InstanceType<typeof SongClipCard>>(),manifest=ref<Live2DManifest|null>(null),request=ref<SongPlayRequest|null>(null)
let epoch=0,owner:SongOwner|null=null,readyPath='',deadline=0
let waitReady:{resolve:()=>void;reject:(e:Error)=>void}|null=null
let view={active:false,modelPath:'',mouth:0,subtitle:'',title:''}
function publish(state:SongStatus['state'],message:string,id=request.value?.requestId){
 if(id)window.yuiro.reportSongStatus({requestId:id,state,message})
 console.log('[song]',state,message)
}
function valid(){return !!request.value&&!!owner&&!props.blocked&&sameSongOwner(owner,props.owner)}
function update(patch:Partial<typeof view>){view={...view,...patch};emit('state',view)}
function stop(reason='已停止演出',state:SongStatus['state']='cancelled'){
 const id=request.value?.requestId
 epoch++;request.value=null;owner=null
 clearTimeout(deadline);waitReady?.reject(Error(reason));waitReady=null
 panel.value?.stop();props.stage?.cancelPerformance()
 update({active:false,modelPath:'',mouth:0,subtitle:'',title:''})
 if(id)publish(state,reason,id)
}
function modelReady(path:string){readyPath=path;if(path===request.value?.modelPath){waitReady?.resolve();waitReady=null}}
function modelFailed(path:string,message:string){if(path===request.value?.modelPath)stop('演出模型加载失败：'+message,'error')}
async function prepare(cues:SongCue[]){
 if(!valid())throw Error('演出身份已过期')
 if(props.stage?.getModelPath()===request.value!.modelPath&&props.stage.getCompanionState().ready)readyPath=request.value!.modelPath
 if(readyPath!==request.value!.modelPath)await new Promise<void>((resolve,reject)=>{waitReady={resolve,reject}})
 if(!valid())throw Error('模型加载期间演出已取消')
 await props.stage!.preloadSong(cues)
 if(!valid())throw Error('资源准备期间演出已取消')
}
async function start(value:SongPlayRequest){
 if(request.value)stop('被新的演出请求替换')
 if(!validSongRequest(value)||value.characterId!==props.owner.characterId||props.blocked||!props.owner.sessionId){
  publish('error','请切换至 Hotaru，结束对话并关闭麦克风后再演出',value.requestId);return
 }
 if(!props.stage?.getCompanionState().ready||props.stage.getAvatarState().until>Date.now()){
  publish('error','请等待模型和当前动作就绪后再演出',value.requestId);return
 }
 const ticket=++epoch;owner={...props.owner};request.value=value;readyPath='';manifest.value=null
 props.stage?.cancelPerformance()
 update({active:true,modelPath:value.modelPath,mouth:0,subtitle:'准备舞台…',title:'歌曲片段演出'})
 publish('preparing','正在载入演出模型与本地音频')
 deadline=window.setTimeout(()=>stop('演出准备超时，请检查模型和音轨','error'),20000)
 try{
  manifest.value=await window.yuiro.inspectPetModel(value.modelPath)
  if(ticket!==epoch||!valid())return
  await nextTick()
  await panel.value!.playSaved(value.clipId)
  if(ticket!==epoch||!valid())return
  clearTimeout(deadline)
  publish('playing','桌宠正在演出；发送消息、开启麦克风或换角会停止')
 }catch(e){if(ticket===epoch)stop(String(e),'error')}
}
function cue(row:SongCue){
 if(!valid())return
 if(row.text!==undefined)update({subtitle:row.text+(row.translation?'\n'+row.translation:'')})
 if(row.motion!==undefined||row.expression!==undefined)props.stage?.applyAvatarIntent({
  motion:row.motion,motion_index:row.index,expression:row.expression,priority:4,source:'song-desktop'})
}
function mouth(value:number){if(valid())update({mouth:value})}
watch(()=>[props.owner.characterId,props.owner.characterRevision,props.owner.sessionId,props.owner.generation,props.owner.modelPath,props.blocked],()=>{
 if(request.value&&!valid())stop('对话、角色或会话已变化，演出让位')
},{flush:'sync'})
function visibility(){if(document.hidden&&request.value)stop('桌宠已隐藏，演出停止')}
function key(event:KeyboardEvent){if(event.key==='Escape'&&request.value)stop()}
document.addEventListener('visibilitychange',visibility);window.addEventListener('keydown',key)
onBeforeUnmount(()=>{stop('桌宠窗口已关闭');document.removeEventListener('visibilitychange',visibility);window.removeEventListener('keydown',key)})
defineExpose({start,stop,modelReady,modelFailed,stopRequest:(id:string)=>{if(id===request.value?.requestId)stop()}})
</script>
<template><div hidden aria-hidden="true"><SongClipCard v-if="request&&manifest" ref="panel" :key="request.requestId" desktop-host :role="request.characterId" :model="request.modelPath" :manifest="manifest" :ready="true" :prepare="prepare" @mouth="mouth" @cue="cue" @subtitle="valid()&&update({subtitle:$event})" @ended="stop('演出结束，正在恢复日常模型','finished')"/></div></template>
