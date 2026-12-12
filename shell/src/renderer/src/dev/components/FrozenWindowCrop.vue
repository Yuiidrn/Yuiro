<script setup lang="ts">
import {onMounted, ref} from 'vue'
import RegionPicker from './RegionPicker.vue'
import type {ChangeRegion} from '../windowChanges'

const props = defineProps<{image:HTMLCanvasElement; initial:ChangeRegion; offering:boolean; cropped?:boolean}>()
const emit = defineEmits<{choose:[region?:ChangeRegion]; chat:[region:ChangeRegion]}>()
const imageHost = ref<HTMLDivElement>()
const region = ref({...props.initial})
onMounted(()=>imageHost.value?.replaceChildren(props.image))
</script>

<template>
  <div class="frozen-editor">
    <div class="crop-host" :style="{width:'min(100%, '+Math.min(image.width,480*image.width/image.height)+'px)'}">
      <div ref="imageHost"></div>
      <RegionPicker v-model:region="region" :width="image.width" :height="image.height" />
    </div>
    <fieldset class="crop-actions" :disabled="offering" aria-label="使用定格画面">
      <button class="btn btn-primary" @click="emit('chat',region)">{{offering ? '正在放入…' : '将选区放入聊天'}}</button>
      <button class="btn" @click="emit('choose',region)">使用选区</button>
      <button class="btn" @click="emit('choose')">{{cropped ? '使用整个观察区' : '使用整帧'}}</button>
      <button v-if="region.x!==initial.x || region.y!==initial.y || region.width!==initial.width || region.height!==initial.height"
        class="btn" @click="region={...initial}">恢复变化选区</button>
    </fieldset>
  </div>
</template>

<style scoped>
.frozen-editor{display:grid;gap:.75rem}
.crop-host{position:relative;overflow:hidden;margin:auto;max-width:100%;border-radius:10px}
.crop-host :deep(canvas){width:100%;height:auto;display:block}
.crop-actions{display:flex;flex-wrap:wrap;gap:.5rem;border:0;padding:0;margin:0;min-width:0}
</style>
