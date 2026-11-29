<script setup lang="ts">
import { ref } from 'vue'
import type { Live2DManifest } from '@shared'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import SongClipCard from './SongClipCard.vue'
import type { SongCue } from '../../avatar/songClip'
const model='/live2d/Hotaru Shiomi/016_live-mode_live_01/016_live-mode_live_01.model3.json'
const stage=ref<InstanceType<typeof Live2DCanvas>>(),mouth=ref(0),ready=ref(false),error=ref(''),manifest=ref<Live2DManifest|null>(null)
const cues:SongCue[]=[{at:0,motion:'Motion',index:0,text:'DEMO · 白花のステージ',translation:'白花舞台 · 原创合成音乐 / 示例字幕'},
 {at:4.983,motion:'Motion',index:3,text:'Piano & synthetic vowels',translation:'钢琴琶音与合成元音 · 非角色原唱'},
 {at:15.633,motion:'Motion',index:6,text:'A little light, a little bloom',translation:'一点星光，一点花开 · 不是演唱转写'},
 {at:26.283,motion:'Motion',index:1,text:'Thank you for listening',translation:'谢谢聆听 · 可点击播放片段重看'}]
localStorage.setItem('yuiro-song-clips-v1',JSON.stringify({[`demo-hotaru:${model}`]:[{id:'demo-white-flower',title:'白花舞台 · 合成键盘演出',start:0,end:30.266,volume:.4,cues:JSON.stringify(cues,null,2)}]}))
async function loaded(){try{manifest.value=await window.yuiro.inspectPetModel(model);ready.value=true}catch(e){error.value=String(e)}}
async function prepare(rows:SongCue[]){if(!stage.value)throw Error('舞台未就绪');await stage.value.preloadSong(rows)}
function cue(row:SongCue){stage.value?.applyAvatarIntent({motion:row.motion,motion_index:row.index,expression:row.expression,priority:4,source:'song-demo'})}
function stop(){mouth.value=0;stage.value?.cancelPerformance()}
</script>
<template><div class="demo"><header><span>YUIRO · LIVE REHEARSAL</span><h1>白花舞台 <small>Hotaru Shiomi</small></h1><p>独立桌面演示 · 原创合成钢琴与元音，不是 millsage 歌曲或角色原唱</p></header><div class="columns"><section class="stage"><Live2DCanvas ref="stage" :mouth-open="mouth" :model-path="model" :bottom-reserve="16" preview preview-exact @ready="loaded" @failed="(_path,message)=>error=message"/><div class="badge">实际 Live2D 演奏素材 · 音量口型</div></section><aside><p v-if="error" role="alert">{{error}}</p><SongClipCard :model="model" role="demo-hotaru" :manifest="manifest" :ready="ready" :prepare="prepare" @mouth="mouth=$event" @cue="cue" @stop="stop"/></aside></div></div></template>
<style>
:root{--text:#374744;--muted:#748681;--border:#dce5de;--card-head:#f2f6f2;--accent:#6f9482;font-family:'Segoe UI','Microsoft YaHei',sans-serif;color:var(--text);background:#f8fbf8}*{box-sizing:border-box}body{margin:0}.demo{height:100vh;display:flex;flex-direction:column}header{padding:20px 30px 12px;border-bottom:1px solid var(--border)}header span{letter-spacing:.22em;font-size:11px;color:var(--muted)}h1{margin:8px 0;font-size:27px;font-weight:500}h1 small{font-size:15px;color:var(--muted)}header p{font-size:12px;margin:6px 0}.columns{display:grid;grid-template-columns:minmax(380px,1fr) minmax(370px,440px);min-height:0;flex:1}.stage{position:relative;min-height:0;background:radial-gradient(ellipse at 50% 35%,#fff 0,#edf3ee 70%,#e0ebe3 100%)}aside{overflow:auto;border-left:1px solid var(--border);background:#ffffffd9}.badge{position:absolute;bottom:14px;left:20px;font-size:12px;color:var(--muted)}.btn{border:1px solid var(--border);border-radius:14px;background:white;color:var(--text);padding:8px 13px;cursor:pointer}.btn-primary{background:#6f9482;color:white}.btn:disabled{opacity:.5}.hint{font-size:12px;color:var(--muted);line-height:1.6}fieldset{border:1px solid var(--border);border-radius:12px}input,textarea,select{font:inherit}h3{font-size:16px}

/* 演示突出舞台；完整编排仍在调试台，右栏保留音轨与播放控制。 */
aside .song-card{gap:10px;font-size:13px}aside .song-card>fieldset,aside .song-card>details,aside .song-card>.hint,aside .song-card>.row:first-of-type,aside .song-card>label:first-of-type{display:none}aside .song-card>.row:last-of-type{position:sticky;bottom:0;background:#f8fbf8;padding:12px 0}aside .song-card>p[aria-live]{font-size:18px;line-height:1.8;color:#486b59}aside .song-card>p[aria-live] small{font-size:13px}
</style>
