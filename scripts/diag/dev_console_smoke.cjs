/**
 * 构建后跑真实 Electron 渲染器。使用临时用户目录和内存角色卡，不启动引擎或连接外部服务。
 * cd shell && pnpm build && pnpm exec electron ../scripts/diag/dev_console_smoke.cjs
 * 设置 YUIRO_CONSOLE_SHOTS 可导出模拟数据截图。
 */
const { app, BrowserWindow, session, ipcMain } = require('electron')
const assert = require('node:assert/strict')
const path = require('node:path')
const os = require('node:os')
const fs = require('node:fs')
const { setTimeout: delay } = require('node:timers/promises')
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'yuiro-dev-smoke-'))
app.setPath('userData', temp)
app.dock?.hide()
app.on('quit', () => fs.rmSync(temp, {recursive:true, force:true}))

async function run() {
  const sandbox = session.fromPartition('dev-console-smoke')
  let role = 'hotaru'
  let revision = 1
  const roles = [{id:'hotaru', label:'Hotaru Shiomi'}, {id:'hiyori', label:'Hiyori'}]
  const character = () => ({ active_id:role, revision, items:roles, role_sections:['llm','tts','persona'] })
  const backend = () => role === 'hotaru' ? 'qwen3-flash' : 'gpt-4o-mini'
  const headers = {
    'Access-Control-Allow-Origin':'*', 'Access-Control-Allow-Methods':'GET,POST,OPTIONS',
    'Access-Control-Allow-Headers':'content-type,x-yuiro-secret,x-yuiro-character',
    'Content-Type':'application/json',
  }
  sandbox.protocol.handle('https', () => new Response(null, {status:403}))
  sandbox.protocol.handle('http', async request => {
    if (request.method === 'OPTIONS') return new Response(null, {status:204, headers})
    const url = new URL(request.url)
    if (url.pathname === '/api/characters/switch') {
      role = (await request.json()).id
      revision++
    }
    const response = {
      '/api/config': {character:character(), backend:backend(),
        sections:{llm:{model:backend()},tts:{provider:'edge-tts'},persona:{}},
        schema:{llm:{model:{type:'string',label:'模型'}}}},
      '/api/status': {engine:{version:'0.1.0',chat_backend:backend()},systemd:{transport:'native',tool_count:18}},
      '/api/characters/switch':character(),
      '/api/providers/llm/key':{status:'unset'},
    }[url.pathname]
    return new Response(JSON.stringify(response ?? {}), {headers,status:response ? 200 : 404})
  })
  ipcMain.handle('engine:secret', () => '')
  const window = new BrowserWindow({
    width:980, height:720, show:false,
    webPreferences:{
      session:sandbox, backgroundThrottling:false, offscreen:true, sandbox:false,
      preload:path.resolve(__dirname,'../../shell/out/preload/index.mjs'),
    },
  })
  const web = window.webContents
  web.on('console-message',(_e,level,message)=>{if(level>=3)console.log('[render]',message.slice(0,380))})
  const evaluate = expr => web.executeJavaScript(expr)
  async function until(condition) {
    for (let n=0;n<100;n++) {
      if (await evaluate(condition)) return
      await delay(50)
    }
    console.error(await evaluate("({role:document.querySelector('.dev-shell')?.dataset.role, img:document.querySelector('.art')?.src, alert:document.querySelector('[role=alert]')?.textContent})"))
    throw new Error(condition + ' 未满足')
  }
  async function shot(name) {
    if (!process.env.YUIRO_CONSOLE_SHOTS) return
    await web.capturePage()
    web.invalidate()
    await delay(800)
    const file = path.join(process.env.YUIRO_CONSOLE_SHOTS, name + '.png')
    fs.mkdirSync(path.dirname(file), {recursive:true})
    fs.writeFileSync(file, (await web.capturePage()).toPNG())
  }
  async function check(id, theme) {
    await until(`document.querySelector('.dev-shell[data-role="${id}"] .art')?.naturalWidth > 1500 &&
      document.documentElement.dataset.theme==='${theme}' &&
      document.querySelector('.character-picker select')?.disabled===false`)
    assert.equal(await evaluate("document.querySelector('.character-picker select').value"),id)
    assert.equal(await evaluate("document.querySelectorAll('.st-run').length"),4)
    assert.ok(await evaluate(`document.fonts.ready.then(()=>[...document.fonts].some(font=>
      font.family==='${id==='hotaru'?'Cormorant':'Fredoka'}' && font.status==='loaded'))`))
  }
  const change = id => evaluate(`{
    const select=document.querySelector('.character-picker select')
    select.value='${id}'
    select.dispatchEvent(new Event('change',{bubbles:true}))
  }`)
  await window.loadFile(path.resolve(__dirname,'../../shell/out/renderer/dev.html'), {query:{section:'settings'}})
  await check('hotaru','light')
  await shot('hotaru')
  const classic = () => evaluate("document.querySelector('.dev-shell').dataset.classic")
  const toggle = () => evaluate("document.querySelector('.palette-toggle').click()")
  assert.equal(await classic(),'false')
  await toggle()
  assert.equal(await classic(),'true')
  await shot('hotaru-forest')
  await toggle()
  await evaluate("document.querySelector('.expand').click()")
  await until("!!document.querySelector('.dial:modal .ticks')")
  await shot('hotaru-clock')
  await evaluate("document.querySelector('.expand').click()")
  await evaluate("document.querySelector('[aria-label=夜间模式]').click()")
  await check('hotaru','dark')
  await shot('hotaru-dark')
  await toggle()
  await change('hiyori')
  await check('hiyori','light')
  assert.equal(await classic(),'true')
  await shot('hiyori-butter')
  await toggle()
  assert.equal(await classic(),'false')
  await shot('hiyori')
  await change('hotaru')
  await check('hotaru','dark')
  assert.equal(await classic(),'true')
  await evaluate("document.querySelector('.finder').click()")
  await evaluate(`{
    const input=document.querySelector('.query input')
    input.value='llm model'
    input.dispatchEvent(new Event('input',{bubbles:true}))
  }`)
  await until("document.querySelector('.list [role=option] span')?.textContent==='模型'")
  await evaluate("document.querySelector('.list [role=option]').click()")
  await until("document.activeElement.id==='llm-model'")
  assert.equal(await evaluate("document.activeElement.value"), backend())
  // 在同一个隔离会话中启动实际回复窗口，验证修改无需离开输入框就能落盘、跨窗生效。
  let saved={width:420,height:560,fillRatio:.55,xOffset:0,yOffset:.45}
  let current={...saved}
  ipcMain.handle('detached:geometry',()=>null)
  ipcMain.handle('dev:get-pet-layout',()=>current)
  ipcMain.handle('dev:set-pet-layout',async (_,value,persist)=>{
    current={...value}
    if(persist)saved={...current}
    // 故意让旧的回读迟到，不能覆盖后续输入。
    if(value.height===670)await delay(100)
    return value
  })
  const reply=new BrowserWindow({show:false,webPreferences:{
    session:sandbox,backgroundThrottling:false,offscreen:true,sandbox:false,
    preload:path.resolve(__dirname,'../../shell/out/preload/index.mjs'),
  }})
  ipcMain.on('detached:ready',event=>event.sender.send('detached:state',{
    key:'live',speech:{text:'即时保存',visible:true,finish:true,width:240,alpha:1},results:null,
  }))
  await reply.loadFile(path.resolve(__dirname,'../../shell/out/renderer/detached.html'))
  const click=label=>evaluate(`[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===${JSON.stringify(label)}).click()`)
  const input=(selector,value)=>evaluate(`(()=>{
    const field=document.querySelector('${selector}')
    field.focus()
    field.value='${value}'
    field.dispatchEvent(new Event('input',{bubbles:true}))
  })()`)
  await click('桌宠界面')
  await until("!!document.querySelector('.ui-parameter-pane')")
  await click('面板细节')
  const stored="JSON.parse(localStorage.getItem('yuiro-detached-ui-v1'))"
  const font=()=>reply.webContents.executeJavaScript("getComputedStyle(document.querySelector('.reply-surface')).fontSize")
  await input('input[aria-label="字号数值"]',22)
  await until(stored+'.speech.fontSize===22')
  assert.equal(await evaluate('document.activeElement.getAttribute("aria-label")'),'字号数值')
  for(let n=0;n<50 && await font()!=='22px';n++)await delay(20)
  assert.equal(await font(),'22px')
  const width='input[aria-label="最大宽度数值"]'
  await input(width,2)
  assert.equal(await evaluate('document.activeElement.value'),'2')
  await input(width,281)
  await until("localStorage.getItem('yuiro-speech-bubble-max-w')==='281'")
  await input('input[aria-label="回复上下微调数值"]',54)
  await until("localStorage.getItem('yuiro-speech-bubble-offset-y')==='54'")
  await input('input[aria-label="尖角长度数值"]',0)
  await click('头顶')
  await until(stored+'.speech.tail===0')
  await evaluate("[...document.querySelectorAll('label.check')].find(l=>l.textContent.trim()==='气泡尖角').querySelector('input').click()")
  await click('左侧')
  await click('头顶')
  await until(stored+".speechSide==='top' && !"+stored+".speech.comic")
  assert.equal(await evaluate(stored+'.speech.edgeAvoidance'),false)
  await click('窗口与模型')
  await until("!!document.querySelector('#win-h-number')?.offsetWidth")
  await input('#win-h-number',670)
  await input('#win-h-number',680)
  await delay(220)
  assert.equal(saved.height,680)
  assert.equal(current.height,680)
  assert.equal(await evaluate("document.querySelector('#win-h').value"),'680')
  await input('#model-scale',.9)
  await delay(320)
  assert.equal(saved.fillRatio,.9)
  assert.equal(current.fillRatio,.9)
  await input('#model-x',35)
  await click('气泡与卡片')
  await until("!!document.querySelector('.ui-parameter-pane')")
  assert.equal(saved.xOffset,35)
  await click('右侧')
  await click('整句')
  await click('墨绿')
  await until(stored+".roleSkins.hotaru==='forest'")
  assert.equal(await evaluate(stored+'.speechSide'),'right')
  assert.equal(await evaluate(stored+'.speech.delivery'),'instant')
  await window.loadFile(path.resolve(__dirname,'../../shell/out/renderer/dev.html'),{query:{section:'ui'}})
  await until("document.querySelector('input[aria-label=字号数值]')?.value==='22'")
  assert.equal(await evaluate("document.querySelector('input[aria-label=最大宽度数值]').value"),'281')
  assert.equal(await evaluate("document.querySelector('input[aria-label=回复上下微调数值]').value"),'54')
  assert.equal(await evaluate(stored+'.speech.comic'),false)
  await click('窗口与模型')
  await until("document.querySelector('#win-h-number')?.value==='680'")
  assert.equal(await evaluate("document.querySelector('#model-scale').value"),'0.9')
  console.log('桌宠界面通过未失焦输入、回复窗同步、延迟回读、滑杆停留、切页及重载检查。')
  reply.destroy()
  console.log('Electron 调试台通过本地资源、全窗表盘、双向角色与明暗隔离、搜索聚焦检查。')
}
app.whenReady().then(run).then(()=>app.quit(), error=>{console.error(error);app.exit(1)})
