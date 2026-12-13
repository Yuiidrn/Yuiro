import { computed, onBeforeUnmount } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import { roleModelPath, roleOutfitPath, rolePreviewPath } from '../../../shared/roleModels'
import { useConfigStore } from './stores/config'

/**
 * 调试台按角色和修订号挂载。旧组件异步返回时只能使用挂载时的身份，
 * 不可从已经切换的 store 借用新身份。切换中的舞台必须卸载，避免空路径触发默认模型。
 */
export function useAppearanceModels() {
  const store = useConfigStore()
  const role = store.character?.active_id ?? ''
  const revision = store.character?.revision
  let disposed = false
  onBeforeUnmount(() => { disposed = true })
  const active = () => !disposed && !!role && !store.switching && !store.character?.switching
    && store.character?.active_id === role && store.character.revision === revision

  const outfits = useLocalStorage<Record<string, string>>('yuiro-outfits-v1', {})
  const imports = useLocalStorage<Record<string, string>>('yuiro-model-owners-v1', {})
  const base = computed(() => active() ? roleModelPath(role, store.sections?.persona?.model_path) : '')
  const current = computed(() => roleOutfitPath(role, base.value, outfits.value?.[role]))

  function previewPath(path: string) {
    return active() ? rolePreviewPath(role, path, base.value, imports.value ?? {}) : ''
  }
  function registerImport(path: string) {
    const canonical = roleModelPath(role, path)
    if (!canonical || !active()) return false
    imports.value = { ...imports.value, [canonical]: role }
    return true
  }
  return { role, active, base, current, previewPath, registerImport }
}
