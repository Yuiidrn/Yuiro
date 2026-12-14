/**
 * 构建后从 shell 运行 pnpm exec electron ../scripts/diag/reply_window_smoke.cjs
 * 使用临时目录和离屏窗口，验证实际 preload、尺寸回传、逐字渲染与窗口定位。
 */
const electron = require('electron')
const {app,BrowserWindow,ipcMain,screen}=electron
const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const { setTimeout: wait } = require('node:timers/promises')
const shell = path.resolve(__dirname,'../../shell')
const ts = require('node:module').createRequire(path.join(shell,'package.json'))('typescript')
const temp = fs.mkdtempSync(path.join(require('node:os').tmpdir(),'yuiro-reply-test-'))
app.setPath('userData',temp)
app.dock?.hide()
app.on('quit',()=>fs.rmSync(temp,{recursive:true,force:true}))
delete process.env.ELECTRON_RENDERER_URL

let bubble
// 使用系统真实窗口和 setBounds。只把显示与隐藏换成离屏标记，测试不抢桌面或键盘。
function offscreen(options) {
  const win=new BrowserWindow({...options,show:false,webPreferences:{...options.webPreferences,
    offscreen:true,backgroundThrottling:false,sandbox:false,preload:path.join(shell,'out/preload/index.mjs')}})
  win.shown=false
  win.isVisible=()=>win.shown
  win.showInactive=()=>{win.shown=true}
  win.hide=()=>{win.shown=false}
  win.webContents.on('console-message', (_e,n,message)=>{if(n>=3)console.error(message)})
  return win
}
function load(file) {
  const code=fs.readFileSync(path.join(shell,'src',file+'.ts'),'utf8')
  const js=ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
  const local=name=>name==='electron'?{app,ipcMain,screen,BrowserWindow:function(opts){bubble=offscreen(opts);return bubble}}
    :name.startsWith('.')?load(path.join(path.dirname(file),name)):require(name)
  const out={}
  new Function('exports','require','__dirname',js)(out,local,path.join(shell,'out/main'))
  return out
}
const read=()=>bubble.webContents.executeJavaScript(`(()=>{
  const q=s=>document.querySelector(s), r=q('.reply-frame'), v=q('.reply-surface')
  return r?{side:r.dataset.side,typing:r.dataset.typing==='true',width:r.offsetWidth,height:r.offsetHeight,
    pin:q('img.headpiece[data-motif=pins]')?.naturalWidth,layered:r.dataset.layered,
    flower:q('img.headpiece[data-motif=jasmine]')?.naturalWidth,
    vine:q('.thorns')?.naturalWidth,
    thorns:!!q('.thorns'),paper:getComputedStyle(r).getPropertyValue('--panel-rgb').trim(),
    gradients:!!q('.bubble-outline linearGradient,.bubble-outline radialGradient'),
    alpha:q('.bubble-outline')?.style.opacity,tail:!!q('.reply-tail'),
    motif:r.dataset.mark,fill:q('.bubble-outline path:last-child')?.getAttribute('fill'),
    text:q('.reply-copy').textContent.trim(),skin:document.documentElement.dataset.skin,scroll:v.scrollHeight-v.clientHeight,
    tags:!!v.querySelector('img,script,svg,input,iframe'),strong:v.querySelector('strong')?.textContent,
    safe:[...v.querySelectorAll('a[href]')].every(a=>a.href.startsWith('https://')),
    viewBox:q('.bubble-outline')?.getAttribute('viewBox'),top:v.scrollTop, path:q('.bubble-outline path')?.getAttribute('d'),font:getComputedStyle(v).fontSize,
    footer:q('.reply-footer')?.offsetHeight,source:!!q('.reply-sources')}:null
})()`)
async function until(check,label) {
  let row
  for(let i=0;i<160;i++){
    if(bubble&&!bubble.webContents.isLoadingMainFrame()){
      row=await read()
      if(check(row))return row
    }
    await wait(30)
  }
  throw new Error(label+' '+JSON.stringify(row)?.slice(0,520))
}
async function capture(name) {
  if(!process.env.YUIRO_REPLY_SHOTS)return
  await bubble.webContents.capturePage()
  bubble.webContents.invalidate()
  await wait(280)
  fs.mkdirSync(process.env.YUIRO_REPLY_SHOTS,{recursive:true})
  fs.writeFileSync(path.join(process.env.YUIRO_REPLY_SHOTS,name+'.png'),(await bubble.webContents.capturePage()).toPNG())
}
async function run(){
  const work=screen.getPrimaryDisplay().workArea
  const pet=offscreen({width:320,height:360,frame:false,x:Math.round(work.x+work.width/2-160),y:work.y+245})
  const page=path.join(temp,'pet.html')
  fs.writeFileSync(page,'<!doctype html><title>测试</title>')
  await pet.loadFile(page)
  pet.showInactive()
  const send=expr=>pet.webContents.executeJavaScript(expr)
  load('main/detachedUi').registerDetachedUi(()=>pet)
  const {normalizeUiAppearance}=load('shared/uiAppearance')
  const {dialogueSettings}=load('shared/dialogueLine')
  const ui=normalizeUiAppearance({speech:{speed:13,edgeAvoidance:true}})
  let role='hotaru'
  const settings=()=>send(`localStorage.setItem('yuiro-active-character','${role}');localStorage.setItem('yuiro-detached-ui-v1',${JSON.stringify(JSON.stringify(ui))})`)
  await settings()
  let sequence=0
  const publish=async(text,id='first',extra={},sameKey=false)=>{
    const speech={...dialogueSettings(ui,role,244,.98,0,0),id,text,visible:!!text,...extra}
    if(!sameKey)sequence++
    const state={key:'test-'+sequence,viewport:{width:320,height:360},anchor:{x:10,y:10,width:300,height:340},
      outline:[{x:92,y:30,width:136,height:280}],speech,results:null}
    await send(`window.yuiro.publishDetached(${JSON.stringify(state)})`)
  }
  const first='**风铃响了**，听见了吗？'
  await publish(first)
  await until(r=>bubble.shown && r?.text && r.typing,'开始逐字')
  const from=bubble.getBounds()
  assert.equal((await read()).motif,'pins')
  assert.equal(from.width,(await read()).width)
  assert.equal((await read()).side,'bottom')
  await until(r=>r?.text.length>=6 && r.typing,'逐字进度')
  const partial=await read()
  assert(!partial.text.includes('*'))
  assert.equal(partial.strong,'风铃响了')
  await publish(first,'first',{motif:'jasmine'})
  const costume=await until(r=>r?.motif==='jasmine','出字中换装')
  assert(costume.text.startsWith(partial.text)&&costume.typing)
  const next=first+'今天也一起，弹一首喜欢的曲子吧。'
  await publish(next,'first',{sources:[{title:'例子',url:'javascript:alert(1)'}]})
  await wait(60)
  const appended=await read()
  assert(appended.text.startsWith(partial.text)&&appended.typing&&!appended.source)
  assert(bubble.shown)
  await until(r=>r?.height>from.height+10 && r.width>from.width+10,'宽高增长')
  await bubble.webContents.executeJavaScript("document.querySelector('.reply-surface').click()")
  const complete=await until(r=>!!r&&!r.typing&&r.text.endsWith('曲子吧。'),'点击补全')
  await wait(160)
  const to=bubble.getBounds()
  assert.equal(to.y+to.height,from.y+from.height)
  assert(Math.abs(to.x+to.width/2-from.x-from.width/2)<=1)
  assert.equal(to.width,complete.width)
  assert.equal(to.height,complete.height)
  assert(complete.path.includes(' '+to.width/2+' '+(to.height-5)+' C '))
  assert.equal(complete.skin,'lily')
  assert.equal(complete.motif,'pins')
  assert.equal(complete.layered,'true')
  assert.equal(complete.fill,'rgb(var(--panel-rgb))')
  assert.equal(complete.paper,'255, 255, 255')
  assert(!complete.gradients)
  await until(r=>r&&!r.thorns,'日常服荆条淡出')
  assert(complete.pin>0,'发卡本地资源必须已加载')
  await capture('top')
  await publish(next,'first',{motif:'jasmine'})
  const stage=await until(r=>r?.motif==='jasmine','换演出服')
  assert(!stage.typing && stage.text===complete.text)
  assert(stage.thorns && !stage.gradients && stage.paper==='255, 255, 255')
  await until(r=>r?.flower&&r.vine&&!r.pin,'演出服头饰就绪，日常发卡淡出')
  await capture('hotaru-stage')
  const changed=await read()
  assert.equal(changed.width,complete.width)
  assert.equal(changed.height,complete.height)
  assert(await bubble.webContents.executeJavaScript(`(()=>{
    const root=document.querySelector('.reply-frame').getBoundingClientRect()
    const flower=document.querySelector('.headpiece[data-motif=jasmine]')
    const branch=document.querySelector('.thorns')
    const a=flower.getBoundingClientRect(),b=branch.getBoundingClientRect()
    return flower.naturalWidth>0&&branch.naturalWidth>0&&a.right>root.right-5&&a.top<root.top+5
      &&b.left<root.left+7&&b.bottom>root.bottom-18&&!document.querySelector('[data-motif=pins]')
  })()`))
  console.log('头顶尖角定点、逐字增长、Markdown 增量与点击补全通过',from,to)
  // 调整外观时桌宠沿用同一回复和测量键，不能等到下一句才生效。
  const original={...ui.speech}
  Object.assign(ui.speech,{fontSize:22,maxHeight:98,comic:false})
  await settings()
  await publish(next,'first',{offsetY:54,offsetX:-32,width:158,alpha:.53},true)
  const updated=await until(r=>{
    const b=bubble.getBounds()
    return bubble.shown && r?.side==='bottom' && r.font==='22px' && !r.tail && r.alpha==='0.53'
      && r.width===158 && r.height===98 && b.width===r.width && b.height===r.height
      && b.y+b.height===to.y+to.height+54 && Math.abs(b.x+b.width/2-(to.x+to.width/2-32))<=1
  },'头顶气泡实时调整')
  assert(updated.scroll>0 && !updated.typing && updated.text===complete.text)
  ui.speech=original
  await settings()
  await publish(next,'first',{},true)
  await until(r=>r?.tail && r.font===complete.font && bubble.getBounds().y===to.y,'恢复头顶气泡')
  console.log('同一条头顶回复实时应用偏移、宽高、透明度、字号及尖角通过。')
  for(const side of ['left','right']){
    ui.speechSide=side
    await settings()
    await publish(next,'first')
    const r=await until(r=>r?.side===(side==='left'?'right':'left')&&!r.typing,'方向')
    await wait(90)
    const b=bubble.getBounds(), a=pet.getBounds()
    assert(side==='left'?b.x+b.width<a.x+92:b.x>a.x+228)
    const sized=await read()
    assert.equal(sized.viewBox,'0 0 '+b.width+' '+b.height)
    assert(!r.path.includes('NaN'))
    await capture(side)
  }
  ui.speechSide='top'
  await settings()
  pet.setPosition(pet.getBounds().x,work.y+12)
  await publish('文字将会被打断，这部分不能再出现。','second')
  await until(r=>r?.typing&&r.side!=='bottom','顶边换侧')
  await publish('','second')
  await until(r=>!r&&!bubble.shown,'打断')
  await wait(190)
  assert.equal(await read(),null)
  role='hiyori'
  await settings()
  await publish('信号收到！🎧今天想听我唱什么？','third')
  await until(r=>r?.skin==='cream'&&r.typing,'角色切换')
  await publish('信号收到！🎧今天想听我唱什么？','third',{finish:true})
  await until(r=>r?.skin==='cream'&&!r.typing&&r.text.endsWith('什么？'),'播完补全')
  const heart=await read()
  assert.equal(heart.motif,'heart')
  assert.equal(heart.layered,'false')
  assert.equal(heart.paper,'255, 252, 245')
  assert.equal(heart.fill,'rgb(var(--panel-rgb))')
  await capture('hiyori-side')
  ui.speech.delivery='instant'
  ui.speech.maxHeight=152
  ui.theme='dark'
  await settings()
  await wait(120)
  const long='**来源** [网站](https://example.org) [危险](javascript:alert(1)) <script>void 0</script> ![a](https://example.org/a.jpg)\n\n'+'字'.repeat(300)
  await publish(long,'fourth',{sources:[{title:'引用',url:'https://example.org'}]})
  const final=await until(r=>r?.source&&r.text.endsWith('字')&&!r.typing,'整句')
  assert(!final.tags && final.safe && final.scroll>0 && final.height<=152 && final.footer)
  assert.equal(final.strong,'来源')
  assert.equal(final.top,0)
  await capture('long')
  console.log('两侧方向、顶边回退、打断、切角、播放收尾、长文滚动、来源清洗通过')
}
app.whenReady().then(run).then(()=>app.quit(),err=>{console.error(err);app.exit(1)})
