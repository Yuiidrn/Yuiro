<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { animate, stagger } from 'animejs'

const props = defineProps<{
  text: string
  imageSrc?: string
  role: 'user' | 'assistant'
  index: number
  isNew: boolean
}>()

const emit = defineEmits<{
  (e: 'animdone', index: number): void
}>()

const el = ref<HTMLDivElement>()
const animating = ref(false)
// 大段粘贴用整块入场，避免为每个字生成节点和动画。
const popText = computed(() => animating.value && props.text.length <= 160 && !props.text.includes('\n'))

const bubbleClass = computed(() => ({
  'c-bubble': true,
  [`role-${props.role}`]: true,
  'is-new': props.isNew && animating.value,
}))

// 按 grapheme 切分（Intl.Segmenter，正确处理 emoji/组合字符）——
// airi PoppinText 模式：逐字错峰弹出，营造打字感。
const chars = computed<string[]>(() => {
  const seg = new Intl.Segmenter(undefined, { granularity: 'grapheme' })
  return Array.from(seg.segment(props.text), (s) => s.segment)
})

async function playEnterAnimation(): Promise<void> {
  const bubble = el.value
  if (!bubble || !props.isNew) return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    emit('animdone', props.index)
    return
  }
  animating.value = true
  await nextTick()
  if (el.value !== bubble) return

  const charEls = bubble.querySelectorAll('.c-char')
  const entrance = animate(bubble, {
    scale: [.92, 1],
    opacity: [0, 1],
    duration: 200,
    ease: 'outCubic',
  })
  if (charEls.length) {
    await animate(charEls, {
      opacity: [0, 1],
      translateY: [3, 0],
      delay: stagger(Math.min(17, 520 / charEls.length), { start: 65 }),
      duration: 180,
      ease: 'outQuad',
    })
  } else {
    await entrance
  }

  if (el.value !== bubble) return
  animating.value = false
  emit('animdone', props.index)
}

onMounted(() => {
  if (props.isNew) playEnterAnimation()
})

watch(() => props.isNew, (val) => {
  if (val) playEnterAnimation()
})
</script>

<template>
  <div ref="el" :class="bubbleClass">
    <img v-if="imageSrc" class="c-bubble-image" :src="imageSrc" alt="已发送的图片">
    <span v-if="text" class="c-bubble-text">
      <template v-if="popText"><span v-for="(ch, i) in chars" :key="i" class="c-char">{{ ch }}</span></template>
      <template v-else>{{ text }}</template>
    </span>
  </div>
</template>

<style scoped>
.c-bubble {
  box-sizing: border-box;
  padding: 8px 14px;
  width: fit-content;
  max-height: min(23vh, 155px);
  overflow: auto;
  overflow-wrap: anywhere;
  scrollbar-width: thin;
  scrollbar-color: currentColor transparent;
  transform-origin: bottom right;
  border-radius: 16px;
  font-size: var(--text-sm);
  line-height: 1.55;
  max-width: 86%;
  white-space: pre-wrap;
  -webkit-backdrop-filter: blur(10px);
  backdrop-filter: blur(10px);
  box-shadow: var(--chat-shadow);
  border: 1px solid transparent;
}
.c-bubble.is-new {
  opacity: 0;
  transform: scale(.92);
}

.c-bubble.role-user {
  align-self: flex-end;
  background: var(--msg-user-bg);
  color: var(--msg-user-text);
  border-bottom-right-radius: 6px;
  border-color: color-mix(in srgb, var(--msg-user-bg) 70%, transparent);
}

.c-bubble.role-assistant {
  align-self: flex-start;
  background: var(--msg-assistant-bg);
  color: var(--msg-assistant-text);
  border-bottom-left-radius: 6px;
  border-color: var(--chat-border);
}

.c-bubble-image {
  display: block;
  width: 48px;
  height: 48px;
  object-fit: contain;
  border-radius: 6px;
}
.c-bubble-image + .c-bubble-text {
  display: block;
  margin-top: 4px;
}
.c-char {
  display: inline-block;
}
.c-bubble.is-new .c-char {
  opacity: 0;
}
</style>

