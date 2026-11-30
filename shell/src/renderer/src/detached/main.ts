import { createApp } from 'vue'
import { addCollection } from '@iconify/vue'
import solarIcons from '@iconify-json/solar/icons.json'
import DetachedApp from './DetachedApp.vue'
import DialogueLineApp from './DialogueLineApp.vue'
const kind=new URLSearchParams(location.search).get('kind')
if(kind==='results') addCollection(solarIcons)
document.documentElement.dataset.detachedKind=kind||'speech'
createApp(kind==='connector'?DialogueLineApp:DetachedApp).mount('#app')
