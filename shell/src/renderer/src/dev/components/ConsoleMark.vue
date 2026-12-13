<script setup lang="ts">
import type { ConsoleRole } from '../consoleTheme'
defineProps<{role: ConsoleRole}>()
</script>

<template>
  <svg viewBox="0 0 48 48" fill="currentColor" aria-hidden="true">
    <template v-if="role === 'hotaru'">
      <g v-for="i in 5" :key="i" :transform="`rotate(${72*(i-1)},24,24)`">
        <path d="M24 22C19 19 13 12 18 7Q21 4 27 2C29 7 34 13 24 22Z"/>
        <path d="M24 22Q20 15 24 9Q22 14 25 21Z" fill="var(--card)"/>
        <path d="M31 17Q34 14 35 9Q37 15 31 17Z"/>
      </g>
      <circle cx="24" cy="24" r="3" fill="var(--text)"/>
    </template>
    <path v-else-if="role==='hiyori'" fill-rule="evenodd"
      d="M2 12H8V6H20V12H28V6H40V12H46V26H40V32H34V38H28V44H20V38H14V32H8V26H2ZM9 14V22H13V18H18V14Z"/>
    <path v-else d="M24 2Q27 21 46 24Q27 27 24 46Q21 27 2 24Q21 21 24 2"/>
  </svg>
</template>
