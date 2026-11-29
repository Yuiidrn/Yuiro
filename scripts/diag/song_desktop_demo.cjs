/** 独立演示窗口，不启动第二个桌宠/引擎，不读写真实角色配置。 */
const {app,BrowserWindow,ipcMain,screen}=require('electron')
const path=require('node:path'),fs=require('node:fs')
const root=path.resolve(__dirname,'../..'),shell=path.join(root,'shell')
fs.mkdirSync(path.join(root,'.env-local/song-demo-profile'),{recursive:true})
app.setPath('userData',path.join(root,'.env-local/song-demo-profile'))
app.commandLine.appendSwitch('remote-debugging-address','127.0.0.1')
app.commandLine.appendSwitch('remote-debugging-port','9233')
const ts=require(path.join(shell,'node_modules/typescript'))
require.extensions['.ts']=(module,file)=>module._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,file)
const {inspectModel}=require(path.join(shell,'src/main/live2dManifest.ts'))
let win
app.whenReady().then(()=>{
 const fixed='/live2d/Hotaru Shiomi/016_live-mode_live_01/016_live-mode_live_01.model3.json'
 ipcMain.handle('live2d:inspect-model',(_event,input)=>{if(input!==fixed)throw Error('Demo只允许指定Live模型');return inspectModel(path.join(shell,'src/renderer/public',fixed))})
 ipcMain.handle('window:fit-to-model',()=>{})
 const work=screen.getPrimaryDisplay().workAreaSize
 win=new BrowserWindow({title:'Yuiro · Hotaru Live Demo（合成音乐）',width:Math.min(1120,work.width-30),height:Math.min(850,work.height-30),backgroundColor:'#f8fbf8',webPreferences:{preload:path.join(__dirname,'song_demo_preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true,backgroundThrottling:false}})
 win.webContents.setWindowOpenHandler(()=>({action:'deny'}))
 win.loadFile(path.join(shell,'out/renderer/song-demo.html'))
 win.on('closed',()=>app.quit())
})
app.on('window-all-closed',()=>app.quit())
