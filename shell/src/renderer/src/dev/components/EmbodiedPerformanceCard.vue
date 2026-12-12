<script setup lang="ts">
import { computed } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import { useEmbodiedPref,type EmbodiedPreferences } from '../../composables/useEmbodiedPref'
const {config,set,role,reset}=useEmbodiedPref()
const semanticModel=useLocalStorage('yuiro-avatar-semantic-model',{role:'',status:'off',at:0})
const modelStatus:Record<string,string>={off:'未启用',warming:'正在后台预热',ready:'已就绪',unavailable:'暂不可用',deferred:'预热尚未完成，后续请求可重试'}
const status=useLocalStorage('yuiro-embodied-status',{role:'',attention:'none',rhythmBeats:0,material:false,
  direction:{emotion:'',attention:'engaged',rhythm:'measured',reason:''},trace:[] as {at:number;x:number;y:number;z:number;rhythm:number}[]})
const current=computed(()=>status.value.role===role.value)
const names:Record<string,string>={listener:'正在倾听',none:'自然状态',mouse:'鼠标',camera:'已验证镜头',intent:'对话意图',
  engaged:'关注对方',reflective:'思考侧望',averted:'轻微避开',gentle:'柔和',measured:'沉稳',lively:'明快',
  'concern-for-user':'关切用户','share-users-good-news':'分享喜悦','warm-acknowledgement':'温暖回应','confirmed-reply':'回复表达'}
Object.assign(names,{'local-semantic-concern':'本地候选：关切','local-semantic-joy':'本地候选：认可',
  'local-semantic-warm':'本地候选：温暖回应','local-semantic-reflect':'本地候选：思考',happy:'开心',thinking:'思考',shy:'羞涩',sad:'低落',surprised:'惊讶',angry:'生气'})
names['local-semantic-delivery']='本地候选：回复表达'
Object.assign(names,{cry:'哭泣',tearful:'眼泛泪光',tearful_smile:'含泪微笑',sobbing:'哭出声',nervous:'紧张',affection:'心动',pale:'脸色发白',panic:'惊慌',sparkling:'闪亮期待',
  determined:'自信',singing:'演唱',dizzy:'晕眩',shadow:'阴影特效',puzzled:'困惑',questioning:'疑问',laughing:'开怀笑',bored:'无聊'})
function flag(key:keyof EmbodiedPreferences,event:Event){set(key,(event.target as HTMLInputElement).checked as never)}
function amount(key:keyof EmbodiedPreferences,event:Event){set(key,Number((event.target as HTMLInputElement).value) as never)}
function line(axis:'x'|'y'|'z'|'rhythm'){
  const frames=status.value.trace
  return frames.map((p,i)=>`${frames.length>1?i/(frames.length-1)*300:0},${40-Math.max(-15,Math.min(15,axis==='rhythm'?p[axis]*10:p[axis]))*2}`).join(' ')
}
</script>

<template>
  <div class="bubble embodied-card">
    <h3 class="bubble-title">注视 · 头部节奏 · 情绪</h3>
    <p class="hint">按当前角色独立保存。完整素材、单击与歌曲演出优先；开关可用于定位动作争抢。</p>
    <div class="controls">
      <label><input type="checkbox" :checked="config.gaze" @change="flag('gaze',$event)">意图注视</label>
      <label>注视幅度 {{config.gazeAmount.toFixed(2)}}<input aria-label="意图注视幅度" type="range" min="0" max="1.5" step="0.05" :value="config.gazeAmount" @input="amount('gazeAmount',$event)"></label>
      <label><input type="checkbox" :checked="config.head" @change="flag('head',$event)">镜头转身、倾听与回复时的头身动作</label>
      <label>节奏幅度 {{config.headAmount.toFixed(2)}}<input aria-label="头身节奏幅度" type="range" min="0" max="1.5" step="0.05" :value="config.headAmount" @input="amount('headAmount',$event)"></label>
      <label><input type="checkbox" :checked="config.emotion" @change="flag('emotion',$event)">情绪表情层</label>
      <label>表情强度 {{config.emotionAmount.toFixed(2)}}<input aria-label="情绪表情强度" type="range" min="0" max="1" step="0.05" :value="config.emotionAmount" @input="amount('emotionAmount',$event)"></label>
      <label><input type="checkbox" :checked="config.liveListening" @change="flag('liveListening',$event)">说话时略抬头，停顿时轻点头</label>
      <label><input type="checkbox" :checked="config.listening" @change="flag('listening',$event)">对用户近况作关切／认可／温暖回应</label>
      <label><input type="checkbox" :checked="config.semantic" @change="flag('semantic',$event)">本地语义候选实验（可能误判，默认关闭）</label>
      <label><input type="checkbox" :checked="config.camera" @change="flag('camera',$event)">跟随镜头中已确认的人和物品</label>
      <label><input type="checkbox" :checked="config.mirror" @change="flag('mirror',$event)">镜像镜头注视方向</label>
    </div>
    <p class="hint">在“视觉”页手动开启摄像头并开始观察。物品回应需单独开启。角色先转眼，再转头，持续侧看时身体会轻轻跟上。位置只用于短期注视，不推断人的情绪。</p>
    <p v-if="config.semantic" class="hint">语义实验只在本机计算，开启后后台预热；冷加载或超时跳过，不阻塞文字和朗读。当前模型仍可能混淆否定、转述和隐含情绪；实验结果不会写入记忆。当前角色模型状态：{{semanticModel.role===role?(modelStatus[semanticModel.status]||'等待状态'):'等待同步'}}。</p>
    <div v-if="current" class="performance-status" aria-live="polite">
      <p>注视来源：{{names[status.attention]||status.attention}} · {{status.material?'完整素材占用':'控制层可用'}}</p>
      <p>表达：{{names[status.direction.emotion]||status.direction.emotion||'中性'}} · {{names[status.direction.attention]}} · {{names[status.direction.rhythm]}} · {{names[status.direction.reason]||status.direction.reason}}</p>
      <svg viewBox="0 0 300 80" role="img" aria-label="最近头部角度与实际播放重音曲线">
        <path d="M0 40 H300" stroke="currentColor" opacity=".15"/>
        <polyline :points="line('x')" stroke="#62978b"/><polyline :points="line('y')" stroke="#9b8ab8"/>
        <polyline :points="line('z')" stroke="#c6a369"/><polyline :points="line('rhythm')" stroke="#b47e8d"/>
      </svg>
      <p class="hint">绿：头X · 紫：头Y · 金：头Z · 粉：播放重音。重音累计 {{status.rhythmBeats}} 次；参数曲线不代替视觉自然度判断。</p>
    </div>
    <button class="btn" @click="reset">恢复本角色表达默认</button>
  </div>
</template>
<style scoped>
.embodied-card{padding:18px;margin:12px 0;min-width:0;max-width:100%;box-sizing:border-box;font-size:13px;line-height:1.6}.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px 22px}.controls label{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:8px;min-width:0}.controls input[type=checkbox]{accent-color:var(--accent);width:14px;height:14px}.controls input[type=range]{width:100%;min-width:0;accent-color:var(--accent)}.hint{font-size:12px;opacity:.7;line-height:1.6}.performance-status{padding:12px 0}.performance-status p{font-size:13px}.performance-status svg{width:100%;max-height:100px;background:var(--chat-surface-solid,transparent);border-radius:12px}.performance-status polyline{fill:none;stroke-width:1.6}
</style>
