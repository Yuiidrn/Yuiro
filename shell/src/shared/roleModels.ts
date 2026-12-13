import { canWearOutfit, HOTARU_OUTFITS } from './outfits'

const HIYORI_MODEL = '/live2d/hiyori/Hiyori.model3.json'

export function defaultRoleModel(role: string): string {
  return role === 'hotaru' ? HOTARU_OUTFITS[0] : role === 'hiyori' ? HIYORI_MODEL : ''
}

/** 扫描、配置、衣装缓存都使用同一种资源路径。拒绝空段、跨目录和二次转义。 */
function localModel(value: unknown): string {
  if (typeof value !== 'string') return ''
  let path: string
  try { path = decodeURIComponent(value.trim()) } catch { return '' }
  if (!path.startsWith('/live2d/') || !path.endsWith('.model3.json') || /[\\%?#:\u0000-\u001f]/.test(path)) return ''
  const parts = path.slice(1).split('/')
  if (parts.length < 3 || parts.some(p => !p || p === '.' || p === '..' || p.trim() !== p)) return ''
  return path
}

/** 内置模型及其各版本归属固定。也识别导入目录中保留原文件名的副本。 */
function modelOwner(path: string): string {
  const parts = path.toLowerCase().split('/')
  const hiyori = parts.includes('hiyori') || parts.includes('hiyori.model3.json')
  const hotaru = parts.some(p => /^hotaru(?:[ _-]shiomi)?(?:\.model3\.json)?$/.test(p))
    || /^016_(?:child_)?(?:casual_spring|live(?:-mode_live)?)_01(?:_low|_still)?\.model3\.json$/.test(parts.at(-1) ?? '')
  if (hiyori && hotaru) return 'conflict'
  return hiyori ? 'hiyori' : hotaru ? 'hotaru' : ''
}

/** 只对角色卡明确指定的自定义主模型开放。绝不能用这个入口放行全部磁盘扫描结果。 */
export function roleModelPath(role: string, configured: unknown): string {
  if (!defaultRoleModel(role)) return ''
  const path = localModel(configured)
  const owner = modelOwner(path)
  return owner && owner !== role ? '' : path
}

/** 导入前只检查所选目录内的相对路径，不把用户目录名当成角色标记。 */
export function roleImportAllowed(role: string, directory: string, entry: string): boolean {
  const root = directory.replaceAll('\\', '/').replace(/\/+$/, '')
  const file = entry.replaceAll('\\', '/')
  if (!root || !file.startsWith(root + '/')) return false
  const relative = file.slice(root.lastIndexOf('/') + 1)
  return !!roleModelPath(role, '/live2d/' + relative)
}

/** 衣装偏好不可信。跨角色、演出专用资源或过期路径都回退到已验证的主模型。 */
export function roleOutfitPath(role: string, configured: unknown, saved: unknown): string {
  const base = roleModelPath(role, configured)
  const path = roleModelPath(role, saved)
  return base && path && canWearOutfit(role, path, base) ? path : base
}

/** 未归属的磁盘资源只在当前角色配置或导入记录明确指向时出现。 */
export function rolePreviewPath(
  role: string, path: unknown, configured: unknown, imports: Record<string, string>,
): string {
  const candidate = roleModelPath(role, path)
  if (!candidate) return ''
  if (candidate === roleModelPath(role, configured)) return candidate
  const owner = modelOwner(candidate) || imports[candidate]
  return owner === role ? candidate : ''
}
