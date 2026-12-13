<script setup lang="ts">
import { computed } from 'vue'
import type { ReplyMotif } from '../../../shared/outfits'
const props=defineProps<{skin:'cream'|'lily';motif?:ReplyMotif}>()
const mark = computed(()=>props.motif ?? (props.skin==='lily'?'pins':'heart'))
</script>
<template>
  <img v-if="mark==='pins'" class="character-motif" data-motif="pins" alt="" draggable="false" src="../styles/hotaru-pins.svg"/>
  <img v-else-if="mark==='jasmine'" class="character-motif" data-motif="jasmine" alt="" draggable="false" src="../styles/hotaru-jasmine.svg"/>
  <svg v-else class="character-motif" data-motif="heart" viewBox="0 0 84 26" fill="none" aria-hidden="true" focusable="false">
    <g>
      <path d="M4 12v3m5-7v11m5-15v18m5-12v7m5-10v12m5-7v3" stroke="var(--panel-highlight)" stroke-width="2.7" />
      <path d="M37 7h4V4h7v3h4V4h7v3h4v8h-4v3h-4v3h-3v3h-4v-3h-3v-3h-4v-3h-4Z" fill="currentColor"/>
      <path d="M41 8h5v3h-5z" fill="#fff"/>
      <path d="M68 12h4V8h3v4h4v3h-4v4h-3v-4h-4Z" fill="var(--panel-highlight)"/>
    </g>
  </svg>
</template>
<style scoped>.character-motif{pointer-events:none;flex:none;color:var(--panel-accent)}</style>
