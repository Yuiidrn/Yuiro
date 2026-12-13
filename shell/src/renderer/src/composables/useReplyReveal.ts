import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { replyMarkdown } from '../utils/replyMarkdown'

interface Reply {
  text:string
  id?:string|number
  finish?:boolean
}
interface Glyph { node:Text; end:number; text:string }

/** 先完整解析、清洗 Markdown，再从安全 DOM 取可见前缀，避免逐字渲染链接地址、标记和半个 emoji。 */
export function useReplyReveal(target:Ref<HTMLElement|undefined>, scroll:Ref<HTMLElement|undefined>,
  props:Reply, prefs:()=>{delivery:'instant'|'type';speed:number}) {
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)')
  const segmenter=new Intl.Segmenter(undefined,{granularity:'grapheme'})
  const typing=ref(false)
  let body:DocumentFragment
  let glyphs:Glyph[]=[]
  let count=0, timer=0, nextAt=0, follow=true
  let previous:Reply|undefined

  function paint(scrollToEnd=true) {
    const el=target.value, viewport=scroll.value
    if(!el||!viewport)return
    typing.value=count<glyphs.length
    if(!typing.value)el.replaceChildren(body.cloneNode(true))
    else {
      const last=glyphs[count-1]
      const range=document.createRange()
      range.setStart(body,0)
      range.setEnd(last.node,last.end)
      el.replaceChildren(range.cloneContents())
    }
    if(follow&&scrollToEnd)viewport.scrollTop=viewport.scrollHeight
  }
  function finish() {
    clearTimeout(timer)
    if(!body)return
    count=glyphs.length
    paint(false)
  }
  function tick() {
    clearTimeout(timer)
    const now=performance.now()
    // 短句按标点留白，长答加速，在无语音阅读时限内留出读完的时间。
    const pace=Math.min(1000/prefs().speed,6800/Math.max(1,glyphs.length))
    do {
      const char=glyphs[count++].text
      const pause=/[。！？，、；：…!?,.;:\n]/u.test(glyphs[count]?.text??'') ? 1
        : /[。！？…!?.\n]/u.test(char) ? 5 : /[，、；：,;:]/u.test(char) ? 2.8 : 1
      nextAt+=pace*pause
    } while(count<glyphs.length&&nextAt<=now+6)
    paint()
    if(typing.value)timer=window.setTimeout(tick,Math.max(12,nextAt-performance.now()))
  }
  function update() {
    if(!target.value)return
    clearTimeout(timer)
    const same=previous && previous.id===props.id && props.text.startsWith(previous.text)
    if(!same){
      follow=true
      if(scroll.value)scroll.value.scrollTop=0
      count=0
    }
    const template=document.createElement('template')
    template.innerHTML=replyMarkdown(props.text)
    body=template.content
    const walker=document.createTreeWalker(body,NodeFilter.SHOW_TEXT)
    glyphs=[]
    let node:Text|null
    while((node=walker.nextNode() as Text|null)){
      for(const {segment,index} of segmenter.segment(node.data)){
        glyphs.push({node,end:index+segment.length,text:segment})
      }
    }
    previous={id:props.id,text:props.text}
    if(count>=glyphs.length || reduced.matches || props.finish || prefs().delivery==='instant')return finish()
    nextAt=performance.now()
    tick()
  }
  function motion(){if(reduced.matches)finish()}
  function trackScroll(){
    const e=scroll.value
    if(e)follow=e.scrollHeight-e.clientHeight-e.scrollTop<4
  }
  onMounted(()=>{reduced.addEventListener('change',motion);update()})
  watch(()=>[props.id,props.text] as const,update,{flush:'post'})
  watch(()=>props.finish,done=>{if(done)finish()})
  watch(()=>prefs().delivery,mode=>{if(mode==='instant')finish()})
  onBeforeUnmount(()=>{clearTimeout(timer);reduced.removeEventListener('change',motion)})
  return {typing,finish,trackScroll}
}
