<script setup lang="ts">
import { ref } from 'vue'

const props=defineProps<{modelValue:number;min:number;max:number;step:number}>()
const emit=defineEmits<{'update:modelValue':[number]}>()
// 允许暂时清空、输入负号或小数点；合法数值立即同步，编辑结束后再显示实际值。
const draft=ref<string>()
function input(event:Event) {
  const field=event.target as HTMLInputElement
  draft.value=field.value
  const n=field.valueAsNumber
  if(Number.isFinite(n)&&n>=props.min&&n<=props.max&&n!==props.modelValue) emit('update:modelValue',n)
}
function finish(event:Event) {
  const field=event.target as HTMLInputElement
  const n=field.valueAsNumber
  const value=Number.isFinite(n)?Math.max(props.min,Math.min(props.max,n)):props.modelValue
  if(draft.value===undefined || n<props.min || n>props.max) {
    if(value!==props.modelValue) emit('update:modelValue',value)
  }
  draft.value=undefined
}
</script>
<template>
  <input type="number" :min="min" :max="max" :step="step" :value="draft ?? modelValue"
    @input="input" @change="finish" @blur="draft=undefined" />
</template>
