/** 新增客户端搜索消息的单一类型来源；旧 WS 事件暂沿用既有实现。 */
export interface ClientSearchRequest {
  type:'media:search';backend:'netease_client';keyword:string;request_id:number;daily?:boolean;library?:boolean;
  character_id:string;character_revision:number;session_id:string
}
export interface ClientSearchReply {
  type:'media:search-result';request_id:number;character_id:string;character_revision:number;session_id:string;
  status:'ok'|'error';keyword:string;items:Record<string,unknown>[];note:string;library?:boolean
}

type ClientConnectIdentity = {
  request_id: number; character_id: string; character_revision: number; session_id: string
}
export type ClientConnectRequest = ClientConnectIdentity & { type: 'media:connect' }
export type ClientConnectReply = ClientConnectIdentity & {
  type: 'media:connect-result'; status: 'ok' | 'error'; note: string
}

/** 原文直存复用独立日记会话，不进入Agent/工具循环。 */
export interface DiarySaveRawRequest {title?:string;attachment_ids?:string[];type:'diary:save_raw';privacy:'local_only'|'shared'|'discard'}

/** 日记陪伴轨道：只生成短句，不保存正文、不调用工具。 */
export type DiaryQuipRequest = {type:'diary:quip';text:string;idle_s:number;request_id:number} | {type:'diary:quip_cancel'}

export interface DiaryInteractionRequest {type:"diary:interact";request_id:number;kind:"short"|"paragraph";text:string;segment_id:string|null;tts:boolean}

/** 已认证控制连接上的渲染回执；引擎按意图ID和会话验证。 */
export interface AvatarPlaybackReceipt {
  type:'avatar:receipt';intent_id:string;session_id:string;
  phase:'started'|'finished'|'cancelled'|'rejected';duration_ms?:number
  /** 只有真正开始看实物时才申请在本次停留内更新目标。 */
  focus_ms?:number
  reason?:'busy'|'song_busy'|'model_unready'|'stale'|'no_motion'
}

export interface VisionAvatarCancel {
  type:'vision:avatar_cancel'; intent_id:string; character_id:string; character_revision:number
}

export interface VisionVoiceReceipt {
  type:'vision:voice_receipt'; intent_id:string; generation:number;
  phase:'playing'|'finished'|'cancelled'|'empty'|'failed'
}

/** 已确认在场者的短期几何信号，不承载图像、模板或情绪诊断。 */
/** 仅在本段语音有效的视线。与人脸槽位和说话内容无关。 */
export interface ListeningScope { speech_id:string; generation:number }
export interface VisionAttentionFrame {
  listening?:ListeningScope
  type:'vision:attention';character_id:string;character_revision:number;observation_id:string;
  sequence:number;state:'sample'|'lost'|'end';sent_ms:number;valid_until_ms:number;
  x?:number;y?:number;confidence?:number
}

/** 仅限已通过裁决的视觉 avatar:intent。关联当前人脸帧，不传物品名或图像。 */
export interface VisionObjectFocus {
  observation_id: string
  sequence: number
  moving?: boolean
  /** 原始相机坐标，左上 (-1,-1)，右下 (1,1)。镜像由角色设置决定。 */
  x: number
  y: number
}

/** 只更新正在播放的注视目标，不触发新表演。帧序与本次人脸检测一致。 */
export type VisionObjectUpdate = {
  type: 'vision:object_update'
  intent_id: string
  character_id: string
  character_revision: number
  observation_id: string
  sequence: number
  sampled_ms: number
  valid_until_ms: number
} & ({state:'sample'; x:number; y:number; lift?:true} | {state:'lost'})

/** 可选本地侧路，不持有对话、不参与TTS排期。 */
export interface AvatarReactionRequest {text:string;character_id:string;character_revision:number;kind?:'react'|'say'}
export interface AvatarSemanticWarmRequest {warm_only:true;character_id:string;character_revision:number}
export interface AvatarSemanticWarmResult {status:'ready'|'warming'|'unavailable';reason:string}
export type AvatarReactionResult = {
  status:'selected'|'skipped'|'warming'|'unavailable';reason:string;
  category?:'concern'|'joy'|'warm'|'reflect'|null;score?:number;margin?:number;elapsed_ms?:number
  emotion?:'happy'|'sad'|'surprised'|'shy'|'thinking'|'angry'|null
}

/** 文字回复朗读帧绑定权威会话与generation，旧回合不能重新入队。 */
export interface ReplySpeechIdentity { session_id:string;generation:number;reply_request_id?:string;character_id?:string }
export interface ControlInterrupt { type:'interrupt' }
/** 音频连接可继续接收播放回执；录音结束独立释放模型使用租约。 */
export interface AudioInputState { type:'audio:input_state';active:boolean;input_id?:number }
/** input_id 只在当前音频连接内有效。停播不能凭旧代际的电平恢复倾听。 */
export interface VoiceActivity extends ReplySpeechIdentity {
  type:'vad:state';state:'active'|'inactive';input_id?:number;speech_id?:string
}
export interface VoiceInterrupted extends ReplySpeechIdentity {
  type:'tts:interrupted';reason?:string;input_id?:number;recording?:boolean
}
export interface ReplyPresentation extends ReplySpeechIdentity {
  type:'chat:sentence'|'chat:reset'|'llm:sentence'|'llm:reset';text?:string;sentence_index?:number
}
export interface ChatUserRequest {
  type:'chat:user';text:string;web_search?:boolean;stream_reply?:boolean;reply_request_id?:string;
  image?:string;
  bilingual_order?:BilingualOrder|'baseline'
}
export interface ControlInterruptComplete extends ReplySpeechIdentity {
  type:'interrupt:complete';settle_ms:number
}
export interface ChatBusy { type:'chat:busy';message:string }
/** 仅显式开启服务端实验后允许，普通输入始终走既有 AgentLoop。 */
export type BilingualOrder='ja_first'|'zh_first'
export interface BilingualSentence extends ReplySpeechIdentity {
  type:'chat:sentence';text:string;reply_request_id:string
}
export interface OutputExperimentMetrics {
  type:'experiment:metrics'|'experiment:audio_metrics';session_id:string;generation:number;
  reply_request_id:string;metrics?:Record<string,unknown>;stages_ms?:Record<string,number>
}
/** 回合中间状态也会影响口型/气泡/表现，必须与音频共享身份护栏。 */
export interface SpeechStateIdentity extends ReplySpeechIdentity { character_id:string }
/** Agent的自动反应由真实工具阶段驱动，携带角色/回合身份。 */
export interface AgentActivityFrame extends SpeechStateIdentity {
  type:'agent:activity';character_revision:number;activity_id:string;
  stage:'tool'|'tool_result';outcome:'running'|'success'|'waiting'|'error'|'unknown';
  tool:string;text:string;progress:string;motion_slot?:string;motion_group?:string;motion_index?:number|null
  search_state?:'not_searched'|'searching'|'sources'|'empty'|'failed'|'ambiguous'|'insufficient'
}
/** 实际播放占用按片段释放；不能以tts:end替代播放结束。 */
export interface SpeechPlaybackIdentity extends ReplySpeechIdentity {
  character_id:string;playback_id:string
}
export interface SpeechAudioFrame extends SpeechPlaybackIdentity {
  type:'tts:audio';wav:string;sample_rate:number;slice_ms:number;volumes:number[];streaming?:boolean;stream_id?:string;sentence_index?:number;sentence_start?:boolean;sentence_emotion?:string;sentence_text?:string
}
export type SpeechPlaybackReceipt = SpeechPlaybackIdentity & {
  type:'audio:playback_started'|'audio:playback_finished'
}
export interface OutputTimingSnapshot {
  trace_id?:string;stages_ms?:Record<string,number>;
  input_audit?:Record<string,unknown>;llm_usage?:Record<string,unknown>
}
export type ReplySpeechEvent = ReplySpeechIdentity & OutputTimingSnapshot & (
  {type:'tts:reply_audio';wav:string;sample_rate:number;slice_ms:number;volumes:number[];streaming?:boolean;stream_id?:string;sentence_index?:number;sentence_start?:boolean;sentence_emotion?:string;sentence_text?:string} |
  {type:'tts:reply_start';session_id:string;generation:number} |
  {type:'tts:reply_end';reason?:string}
)
