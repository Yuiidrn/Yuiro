// 调试台只接受引擎已确认的角色。气泡皮肤、服装或显示名都不能改变角色归属。
import hotaru from './art/hotaru.png'
import hiyori from './art/hiyori.png'

export const portraits = {
  hotaru: { art: hotaru, name: 'Hotaru Shiomi', credit: 'millsage', part: 'KEY. & VO.' },
  hiyori: { art: hiyori, name: 'Hiyori', credit: 'Yuiro', part: 'AI COMPANION' },
}
export function consoleRole(id?: string) {
  return id === 'hotaru' || id === 'hiyori' ? id : 'neutral'
}
export type ConsoleRole = ReturnType<typeof consoleRole>
