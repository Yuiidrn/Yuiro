import { createApp } from 'vue'
localStorage.setItem('yuiro-appearance',JSON.stringify({width:480,height:640,fillRatio:.95,xOffset:0,yOffset:.5}))
void import('./dev/components/SongDemo.vue').then(({default:component})=>createApp(component).mount('#app'))
