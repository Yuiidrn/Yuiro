<script setup lang="ts">
import type {VisionResponse} from '../visionResponses'

const props = defineProps<{responses:VisionResponse[]}>()
const eventName = {wave:'确认挥手',return:'重新入镜',object:'物品回应'}
const time = new Intl.DateTimeFormat(undefined, {hour:'2-digit',minute:'2-digit',second:'2-digit'})
const voiceCopy:Record<string,string> = {off:'本次未开启朗读',waiting:'等动作起播',muted:'角色的回复朗读已关闭',
  no_motion:'动作未起播，已跳过问候',expired:'问候已过时',busy:'对话占用，已跳过问候',
  unavailable:'当前语音服务未就绪',preparing:'已开始准备语音',sent:'已发送音频',playing:'已收到起播回执',
  finished:'播放完成',failed:'音频处理失败',empty:'桌面未播出音频',cancelled:'已打断',
  disconnected:'桌宠连接已断开，问候已结束'}
const playbackCopy: Record<string,string> = {
  queued:'动作已排队', started:'Live2D 已起播', finished:'Live2D 播放完成', cancelled:'动作已取消',
  timeout:'桌面回执超时', rejected:'桌面未播放', busy:'桌宠正在交互', song_busy:'歌曲演出中',
  model_unready:'模型正在加载', stale:'角色或请求已变化', no_motion:'模型缺少招呼动作或表情',
  desktop_offline:'桌宠未连接', no_receipt:'未收到起播回执', no_finish:'未收到结束回执',
}
function lastFeedback(entry:VisionResponse) {
  if (entry.mode==='shadow') return '仅预览 · '+entry.reason
  if (!entry.playback) return entry.reason
  const voice = entry.playback.voice_phase
  if (voice && !['off','muted','waiting','no_motion'].includes(voice))
    return '问候语音 · '+(voiceCopy[voice] ?? voice)
  return playbackCopy[entry.playback.reason ?? ''] ?? playbackCopy[entry.playback.phase] ?? entry.playback.phase
}
</script>

<template>
  <details class="response-history">
    <summary>回应记录 <span aria-live="polite" aria-atomic="true">{{eventName[props.responses[0].event]}} · {{lastFeedback(props.responses[0])}}</span></summary>
    <ol aria-label="最近的桌宠回应">
      <li v-for="entry in responses" :key="entry.at">
        <header>
          <strong>{{eventName[entry.event]}}</strong>
          <time :datetime="new Date(entry.at).toISOString()">{{time.format(entry.at)}}</time>
        </header>
        <p v-if="entry.mode==='shadow' || !entry.playback">{{entry.mode==='shadow' ? '仅预览' : '桌面回应'}} · {{entry.reason}}</p>
        <template v-if="entry.playback">
          <p>动作回执 · {{playbackCopy[entry.playback.phase] ?? entry.playback.phase}}
            <span v-if="entry.playback.reason && playbackCopy[entry.playback.reason]"> · {{playbackCopy[entry.playback.reason]}}</span>
            <small v-if="entry.playback.start_ms != null">起播 {{entry.playback.start_ms}} ms</small>
          </p>
          <p v-if="entry.playback.voice_phase">问候语音 · {{voiceCopy[entry.playback.voice_phase] ?? entry.playback.voice_phase}}
            <small v-if="entry.playback.voice_start_ms != null">起播 {{entry.playback.voice_start_ms}} ms</small>
          </p>
        </template>
      </li>
    </ol>
  </details>
</template>

<style scoped>
.response-history{min-width:0;border-top:1px solid var(--border);padding-top:.55em}
summary{cursor:pointer}
summary span,time,small{color:var(--muted,var(--text));font-size:.85em;font-variant-numeric:tabular-nums}
ol{list-style:none;margin:.65em 0 0;padding:0;display:grid;gap:.7em}
li{border-inline-start:2px solid var(--accent);padding-inline-start:.75em}
header{display:flex;align-items:baseline;gap:.75em;flex-wrap:wrap}
p{font-size:.9em;overflow-wrap:anywhere;margin:.2em 0 0}
small{margin-inline-start:.5em}
</style>
