import type { ConfigSchema, ConfigSections } from '@shared'
import { PAGE_LINKS, TAB_ITEMS, TAB_SECTIONS, resolveVisibleFields, type DevTab } from './configCatalog'

export interface Destination {
  tab: DevTab
  anchor?: string
  field?: string
}
interface SearchItem extends Destination {
  title: string
  group: string
  icon: string
  keywords: string
}

// 只索引字段元数据，不把密钥、路径、提示词、日记或记忆内容放入搜索结果。
export function searchSettings(input: string, schema: ConfigSchema, sections: ConfigSections) {
  const terms = input.trim().toLowerCase().split(/\s+/)
  const items: SearchItem[] = []
  for (const tab of TAB_ITEMS) {
    const add = (title: string, keywords = '', anchor?: string, field?: string) => {
      items.push({ tab: tab.key, title, keywords, anchor, field, group: tab.label, icon: tab.icon })
    }
    add(tab.label, [tab.key, tab.en, tab.keywords].join(' '))
    if (!terms[0]) continue
    for (const [anchor, title] of Object.entries(PAGE_LINKS[tab.key] ?? {})) {
      const keywords = anchor === 'panels'
        ? 'panels 回复气泡 对话框 回话框 配色 纯白 墨绿 奶黄白 雾紫 粉蓝 头顶 左侧 右侧 尖角 逐字 整句 出字速度 字幕'
        : anchor
      add(title, keywords, anchor)
    }
    if (tab.key === 'persona') {
      for (const [key, label] of Object.entries({
        name: '角色名', display_name: '显示名称', system_prompt: '系统提示词', persona_prompt: '角色提示词',
        language_style: '语言风格', language_examples: '模拟对话范例',
      })) add(label, key, undefined, key)
    }
    if (tab.key === 'speech' && sections.tts?.provider === 'edge-tts') add('音色', 'voice', undefined, 'voice')
    if (tab.key === 'memory') add('记忆归属', 'memory_subject', 'persona', 'memory_subject')
    // 日记使用专用阅读组件，没有通用配置卡。
    if (tab.key === 'diary') continue
    for (const section of TAB_SECTIONS[tab.key] ?? []) {
      const meta = schema[section] ?? {}
      for (const key of resolveVisibleFields(section, Object.keys(meta), sections[section] ?? {}, true)) {
        add(meta[key].label, section + ' ' + key, section, key)
      }
      if (section === 'llm' || section === 'search') add('API Key', 'api_key 密钥 ' + section, section, 'api_key')
      if (section === 'tts' && sections.tts?.provider === 'fish') add('Fish API Key', 'fish_key 密钥', section, 'fish_key')
    }
  }
  // 精确匹配字段名或“段名 字段名”时，优先定位控件，避免同名页面抢占回车。
  const phrase = terms.join(' ')
  const rank = (item: SearchItem) => {
    if (item.title.toLowerCase() === phrase) return 0
    if (item.field === phrase || item.anchor + ' ' + item.field === phrase) return 1
    return 2
  }
  return items.filter(item => {
    const text = [item.group, item.title, item.keywords].join(' ').toLowerCase()
    return terms.every(term => text.includes(term))
  }).sort((a, b) => rank(a) - rank(b))
}
