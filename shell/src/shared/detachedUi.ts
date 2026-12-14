/** Presentation-only IPC. The pet renderer remains the sole owner of replies/actions. */
export type UiKind = 'speech' | 'results' | 'sources' | 'songClips'
export interface UiRect { x: number; y: number; width: number; height: number }
export interface ClientPlayback { backend:'netease_client';song_id:string;name:string;artist:string;status:'playing'|'paused';playback_id:string;can_stop:false;liked?:boolean|null;playlist_id?:string|null;playlist_name?:string|null;mode?:string|null }
export type MusicRecovery = 'connect' | 'library'
export interface MusicNotice { text: string; recovery?: MusicRecovery }
export interface DetachedState {
  key: string
  outline?: UiRect[]
  anchor: UiRect
  viewport: { width: number; height: number }
  gap?:number
  speech: {
    motif?: import('./outfits').ReplyMotif
    /** 同一条回复的句子增量共用 id；重置、重试、切角后必须更换。 */
    id?: string
    finish?: boolean
    tailLength?: number
    maxHeight?: number
    availableHeight?: number
    edgeAvoidance?:boolean; sources?:{title:string;url:string}[]; text: string; visible: boolean; width: number; alpha: number; offsetX: number; offsetY: number;side?:'top'|'left'|'right';anchorY?:number;tailSide?:'bottom'|'left'|'right';headY?:number;tipY?:number;line?:{mouthX:number;mouthY:number;fontSize:number;color:string;stroke:number;rise?:number;bend?:number} }
  results: { title: string; note?:string; kind: string; items: Record<string, unknown>[]; width: number; alpha: number; side: 'left' | 'right'; offsetX: number; offsetY: number; playback?:ClientPlayback|null;busy?:boolean;musicNotice?:MusicNotice|null } | null
  sources?: DetachedState['results']
  songClips?: DetachedState['results']
}
export type MusicQueueAction = 'previous' | 'next' | 'shuffle' | 'save_queue'
export type NativeQueueMode = 'queue_loop' | 'shuffle_loop'
export interface DetachedAction { kind: UiKind; key: string; index?: number; dismiss?: boolean; action?: 'pick'|'open_official'|'client_play'|'client_pause'|'client_resume'|'client_like'|'client_unlike'|'music_connect'|'music_library'|MusicQueueAction|NativeQueueMode }
export type DetachedContent = Pick<DetachedState,'key'|'speech'|'results'|'sources'|'songClips'>
export interface DialogueConnector {key:string;path:string;width:number;height:number;color:string;stroke:number}
