// 离线挂载调试台表单的 setup，复用 Pinia 存储和 Vue 侦听器。无引擎、凭证、角色文件读写。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const fromShell = require('node:module').createRequire(path.resolve(__dirname, '../../shell/package.json'))
const { compileScript, parse } = fromShell('vue/compiler-sfc')
const ts = fromShell('typescript')
const vue = fromShell('vue')
const { createPinia, setActivePinia } = fromShell('pinia')
const dev = path.resolve(__dirname, '../../shell/src/renderer/src/dev')
const modules = {
  pinia: fromShell('pinia'),
  vue: { ...vue, onMounted() {}, onBeforeUnmount() {} },
  '../api': { api: {} },
}

function load(file) {
  const source = fs.readFileSync(path.join(dev, file), 'utf8')
  const code = file.endsWith('.vue') ? compileScript(parse(source).descriptor, { id: file }).content : source
  const compiled = ts.transpileModule(code, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  })
  const exports = {}
  vm.runInNewContext(compiled.outputText, {
    exports, Error, require: id => modules[id] ?? {}, setTimeout() {},
  }, { filename: file })
  return exports
}

async function run() {
  setActivePinia(createPinia())
  modules['../configCatalog'] = load('configCatalog.ts')
  modules['./configCatalog'] = modules['../configCatalog']
  const { TAB_ITEMS, initialTab, resolveVisibleFields, summaryOfFields } = modules['./configCatalog']
  const { searchSettings } = load('settingsSearch.ts')
  const { consoleRole } = load('consoleTheme.ts')
  for (const key of ['settings', 'status', '', 'unknown']) assert.equal(initialTab(key), 'overview')
  assert.equal(TAB_ITEMS.length, 17)
  assert.equal(new Set(TAB_ITEMS.map(t => t.key)).size, TAB_ITEMS.length)
  for (const {key} of TAB_ITEMS) assert.equal(initialTab(key), key)
  for (const id of ['hotaru', 'hiyori']) assert.equal(consoleRole(id), id)
  assert.equal(consoleRole('lily'), 'neutral')
  assert.equal(consoleRole(), 'neutral')
  const system = ['backend', 'transport', 'command', 'http_url', 'file_roots']
  const visible = (backend, transport) => Array.from(resolveVisibleFields('systemd', system, {backend, transport}, true))
  assert.deepEqual(visible('native', 'stdio'), ['backend', 'file_roots'])
  assert.deepEqual(visible('daemon', 'stdio'), ['backend', 'transport', 'command'])
  assert.deepEqual(visible('daemon', 'http'), ['backend', 'transport', 'http_url'])
  const schema = {
    llm: {model: {label: '模型'}},
    tts: {fish_model: {label: '合成模型'}, tts_url: {label: '服务地址'}},
    server: {shared_secret: {secret: true, label: '共享密钥'}},
  }
  const sections = {tts: {provider: 'fish'}, server: {shared_secret: 'never-show-me'}}
  assert.equal(summaryOfFields(['shared_secret'], schema.server, sections.server), '')
  assert.equal(searchSettings('never-show-me', schema, sections).length, 0)
  assert.equal(searchSettings('服务地址', schema, sections).length, 0)
  assert.equal(searchSettings('llm model', schema, sections)[0].field, 'model')
  assert.equal(searchSettings('fish_model', schema, sections)[0].tab, 'speech')
  assert.equal(searchSettings('memory_subject', schema, sections)[0].anchor, 'persona')
  assert.equal(searchSettings('shared_secret', schema, sections)[0].field, 'shared_secret')
  assert.equal(searchSettings('聊天坞', schema, sections)[0].anchor, 'dock')
  for (const keyword of ['头顶', '逐字', '对话框', '回复气泡']) {
    assert.equal(searchSettings(keyword, schema, sections)[0].anchor, 'panels')
  }

  modules['../personaStylePreset'] = load('personaStylePreset.ts')
  modules['../stores/config'] = load('stores/config.ts')
  const store = modules['../stores/config'].useConfigStore()
  store.character = { active_id: 'hotaru', revision: 3, role_sections: ['language', 'persona'] }
  store.schema = {
    language: { speak_language: { type: 'select' }, translate_mode: { type: 'select' } },
    vad: { barge_in_enabled: { type: 'bool' } },
    persona: { memory_subject: { type: 'string' }, name: { type: 'string' } },
  }
  store.sections = {
    language: { speak_language: 'ja', translate_mode: 'sentence' },
    vad: { barge_in_enabled: false },
    persona: { name: 'Hotaru', memory_subject: 'A' },
  }
  modules['../api'].api.putConfig = async (patch, role, revision) => {
    assert.equal(role, 'hotaru')
    assert.equal(revision, 3)
    const sections = JSON.parse(JSON.stringify(store.sections))
    for (const [name, value] of Object.entries(patch)) Object.assign(sections[name], value)
    return { sections, backend: 'mock' }
  }

  const setup = load('components/SectionForm.vue').default.setup
  let reveal
  const language = setup({ section: 'language' }, { expose: methods => { reveal = methods.reveal } })
  const vad = setup({ section: 'vad' }, { expose() {} })
  language.collapsed.value = true
  assert(!language.visibleKeys.value.includes('translate_mode'))
  reveal('translate_mode')
  assert(!language.collapsed.value && language.visibleKeys.value.includes('translate_mode'))
  assert.equal(store.hasDraftChanges, false)
  language.draft.translate_mode = 'full'
  language.markDirty()
  vad.draft.barge_in_enabled = true
  vad.markDirty()
  await language.apply()
  assert.equal(store.sections.language.translate_mode, 'full')
  assert(!language.dirty.value)
  assert.equal(store.sections.vad.barge_in_enabled, false)
  assert(vad.dirty.value && vad.draft.barge_in_enabled && store.hasDraftChanges)
  await vad.apply()
  assert.equal(store.sections.vad.barge_in_enabled, true)
  assert(!store.hasDraftChanges)

  const memory = setup({ section: 'persona', only: ['memory_subject'] }, { expose() {} })
  assert.deepEqual(Object.keys(memory.buildPatch()), ['memory_subject'])
  const persona = load('components/PersonaForm.vue').default.setup({}, { expose() {} })
  persona.loadHotaruReference()
  assert.equal(persona.examples.value.length, 12)
  persona.removeExample(0)
  persona.addExample()
  assert.equal(persona.examples.value.length, 12)
  persona.addExample()
  assert.equal(persona.examples.value.length, 12)
  await persona.apply()
  assert(persona.applyError.value)
  store.character.active_id = 'hiyori'
  const other = load('components/PersonaForm.vue').default.setup({}, { expose() {} })
  other.loadHotaruReference()
  assert.equal(other.examples.value.length, 0)

  // 被拒绝的切换不能把旧草稿重置成已保存；切换成功但读取失败时也不能沿用旧角色的数据。
  store.hasDraftChanges = true
  modules['../api'].api.switchCharacter = async () => { throw new Error('拒绝切换') }
  await store.switchCharacter('hotaru')
  assert.equal(store.character.active_id, 'hiyori')
  assert.equal(store.saveError, '拒绝切换')
  assert(store.hasDraftChanges)
  modules['../api'].api.switchCharacter = async () => ({active_id: 'hotaru', revision: 5, items: []})
  modules['../api'].api.getConfig = async () => { throw new Error('读取失败') }
  await store.switchCharacter('hotaru')
  assert.equal(store.character.active_id, 'hotaru')
  assert.equal(Object.keys(store.sections).length, 0)
  assert.equal(store.saveError, '读取失败')
  assert(!store.hasDraftChanges && !store.switching)

}

run().then(() => console.log('调试台表单通过搜索定位、多卡草稿、分段保存及角色范例隔离检查。'))
  .catch(error => { console.error(error); process.exitCode = 1 })
