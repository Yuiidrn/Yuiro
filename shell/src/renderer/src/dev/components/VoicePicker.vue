<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { useConfigStore } from '../stores/config'

/**
 * 音色选择（调试台「声音」页）
 *
 * 原本挂在「性格」页 —— 但它决定的是嗓音，与 tts / asr / vad 同属声音链路，故移到这里。
 * 写入引擎配置 persona.voice；用原生 datalist 兼顾「选预设」与「自由输入」。
 */
const store = useConfigStore()

/** edge-tts 常用中文音色预设（也可直接输入任意音色名）。 */
const VOICE_PRESETS = [
  'zh-CN-XiaoxiaoNeural',
  'zh-CN-XiaoyiNeural',
  'zh-CN-YunjianNeural',
  'zh-CN-YunxiNeural',
  'zh-CN-YunxiaNeural',
  'zh-CN-YunyangNeural',
  'zh-CN-liaoning-XiaobeiNeural',
  'zh-TW-HsiaoChenNeural',
  'zh-HK-HiuMaanNeural',
]

const remote = computed(() => store.sections.persona ?? {})

const value = ref('')
const dirty = ref(false)
const applying = ref(false)
const saved = ref(false)
const error = ref('')

watch(remote, () => {
  if (dirty.value && !applying.value && (store.saving || store.hasDraftChanges)) return
  value.value = String(remote.value.voice ?? '')
  dirty.value = false
  saved.value = false
}, { immediate: true, deep: true, flush: 'sync' })
watch(() => store.saving, (saving) => {
  if (!saving && dirty.value) store.hasDraftChanges = true
})

function markDirty(): void {
  dirty.value = true
  store.hasDraftChanges = true
  saved.value = false
}

async function apply(): Promise<void> {
  applying.value = true
  error.value = ''
  try {
    await store.applySection('persona', { voice: value.value })
    saved.value = true
    setTimeout(() => { saved.value = false }, 2000)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    applying.value = false
  }
}
</script>

<template>
  <div class="bubble voice-picker" data-field="voice">
    <div class="vp-head">
      <Icon icon="solar:music-note-slider-linear" width="20" />
      <h3 class="vp-title"><label for="persona-voice">音色</label></h3>
      <span class="vp-engine">Edge TTS</span>
      <span v-if="saved" class="pill pill-ok" role="status">已保存</span>
      <span v-else-if="dirty" class="pill pill-warn">未保存</span>
    </div>
    <div class="vp-row">
      <input
        id="persona-voice"
        v-model="value"
        :disabled="applying"
        class="vp-input"
        list="yuiro-voice-presets"
        placeholder="zh-CN-XiaoxiaoNeural"
        title="可选预设或输入音色名"
        @input="markDirty" />
      <datalist id="yuiro-voice-presets">
        <option v-for="v in VOICE_PRESETS" :key="v" :value="v" />
      </datalist>
      <button class="btn btn-primary" :disabled="!dirty || applying || store.saving || store.switching || store.loading" @click="apply">
        {{ applying ? '保存中…' : '保存音色' }}
      </button>
    </div>
    <p v-if="error" class="vp-error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.voice-picker, .vp-head, .vp-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.voice-picker { gap: 14px 24px; }
.vp-head svg { color: var(--accent-ink); }
.vp-title { margin: 0; font: 650 16px var(--display); letter-spacing: .05em; }
.vp-engine { font-size: 12px; color: var(--muted); }
.vp-row { flex: 1 1 270px; }
.vp-input {
  flex: 1;
  min-width: 0;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 13px;
  font-family: inherit;
}
.vp-input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.vp-error { margin: 0; flex-basis: 100%; overflow-wrap: anywhere; font-size: 12px; color: var(--err); }
</style>
