import { computed } from 'vue'
import { useLocalStorage } from '@vueuse/core'

export interface EmbodiedPreferences {
  liveListening:boolean;listening:boolean;semantic:boolean;camera:boolean;mirror:boolean;gaze:boolean;head:boolean;emotion:boolean;
  gazeAmount:number;headAmount:number;emotionAmount:number
}
const defaults:EmbodiedPreferences={liveListening:true,listening:true,semantic:false,camera:true,mirror:true,gaze:true,head:true,emotion:true,
  gazeAmount:.7,headAmount:1,emotionAmount:1}
export function useEmbodiedPref(){
  const role=useLocalStorage('yuiro-active-character','hiyori')
  const saved=useLocalStorage<Record<string,Partial<EmbodiedPreferences>>>('yuiro-embodied-performance-v1',{})
  const config=computed<EmbodiedPreferences>(()=>{
    const value={...defaults,...saved.value[role.value]}
    for(const key of ['gazeAmount','headAmount','emotionAmount'] as const){
      const n=Number(value[key]);value[key]=Number.isFinite(n)?Math.max(0,Math.min(1.5,n)):defaults[key]
    }
    for(const key of ['liveListening','listening','semantic','camera','mirror','gaze','head','emotion'] as const)value[key]=typeof value[key]==='boolean'?value[key]:defaults[key]
    return value
  })
  function set<K extends keyof EmbodiedPreferences>(key:K,value:EmbodiedPreferences[K]){
    saved.value={...saved.value,[role.value]:{...config.value,[key]:value}}
  }
  return {config,set,role,reset:()=>{saved.value={...saved.value,[role.value]:{...defaults}}}}
}
