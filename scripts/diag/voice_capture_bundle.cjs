// pnpm build 后在 Electron 中验证生产资源及页面实际 CSP，完全离线，不连接任何设备。
const {app,BrowserWindow}=require('electron')
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path'),os=require('node:os')
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'yuiro-capture-'))
app.setPath('userData',dir)
app.commandLine.appendSwitch('mute-audio')
app.dock?.hide()

async function check(){
  const results=[]
  for(const sampleRate of [44100,48000,96000]){
    const context=new OfflineAudioContext(1,sampleRate*2,sampleRate)
    await context.audioWorklet.addModule('./mic.js')
    const node=new AudioWorkletNode(context,'yuiro-mic',{numberOfOutputs:0,channelCount:1,channelCountMode:'explicit'})
    const chunks=[]
    node.port.onmessage=({data})=>chunks.push(data)
    const src=context.createBufferSource()
    const buffer=context.createBuffer(1,sampleRate*2,sampleRate)
    buffer.getChannelData(0).fill(.125)
    src.buffer=buffer
    src.connect(node)
    src.start()
    const rendered=await context.startRendering()
    for(let i=0;i<60&&chunks.length<62;i++)await new Promise(r=>setTimeout(r,5))
    const silent=rendered.getChannelData(0).every(v=>v===0)
    const valid=chunks.every(({level,pcm})=>level===.5&&pcm.length===512&&pcm.every(v=>v===4096))
    results.push({sampleRate,received:chunks.length,silent,valid})
    node.port.close()
    node.disconnect()
  }
  return results
}
app.whenReady().then(async()=>{
  const root=path.resolve('shell/out/renderer')
  const csp=fs.readFileSync(path.join(root,'index.html'),'utf8').match(/<meta http-equiv="Content-Security-Policy"[^>]+>/i)[0]
  const bundle=fs.readdirSync(path.join(root,'assets')).find(x=>/^micCapture-.+\.js$/.test(x))
  fs.copyFileSync(path.join(root,'assets',bundle),path.join(dir,'mic.js'))
  fs.writeFileSync(path.join(dir,'index.html'),'<!doctype html>'+csp+'<div></div>')
  const win=new BrowserWindow({show:false,webPreferences:{backgroundThrottling:false}})
  try{
    await win.loadFile(path.join(dir,'index.html'))
    const rows=await win.webContents.executeJavaScript('('+check.toString()+')().catch(e=>({error:String(e)}))')
    console.log(JSON.stringify(rows))
    assert(Array.isArray(rows)&&rows.every(row=>row.silent&&row.valid&&row.received===62))
  }finally{win.destroy()}
}).then(()=>app.quit(),e=>{console.error(e);app.exit(1)})
app.on('quit',()=>fs.rmSync(dir,{recursive:true,force:true,maxRetries:3}))
