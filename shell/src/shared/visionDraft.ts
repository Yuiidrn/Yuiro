/** 图片仅在当前角色的预览与待发送草稿之间流转。 */
export interface VisionDraft {
  role: string
  revision: number
  jpeg: string
}

export type DraftResult = 'attached' | 'occupied' | 'stale' | 'unavailable'

export interface DraftOffer {
  id: string
  role: string
  revision: number
  expires: number
}
