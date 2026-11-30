/** 壳层本地演出协议；不是引擎 WS 事件，不经过 LLM/TTS。 */
export interface SongPlayRequest {
  requestId: string
  characterId: string
  modelPath: string
  clipId: string
}
export interface SongStatus {
  requestId: string
  state: 'preparing' | 'playing' | 'finished' | 'cancelled' | 'error'
  message: string
}
export interface SongOwner {
  characterId: string
  characterRevision: number
  sessionId: string
  generation: number
  modelPath: string
}
export const SONG_LIVE_MODELS = [
  '/live2d/Hotaru Shiomi/016_live-mode_live_01/016_live-mode_live_01.model3.json',
  '/live2d/Hotaru Shiomi/016_live-mode_live_01_low/016_live-mode_live_01_low.model3.json',
]
export function validSongRequest(value: unknown): value is SongPlayRequest {
  const r = value as SongPlayRequest | null
  return !!r && r.characterId === 'hotaru' && SONG_LIVE_MODELS.includes(r.modelPath)
    && [r.requestId, r.clipId].every(s => typeof s === 'string' && s.length > 0 && s.length <= 100)
}
/** 接管时捕获现有回合身份；任何字段改变都会撤销本地演出所有权。 */
export function sameSongOwner(a: SongOwner, b: SongOwner): boolean {
  return a.characterId === b.characterId && a.characterRevision === b.characterRevision
    && a.sessionId === b.sessionId && a.generation === b.generation && a.modelPath === b.modelPath
}
