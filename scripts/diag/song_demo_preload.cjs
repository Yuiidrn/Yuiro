// 独立排演只开放模型清单；不暴露密钥、引擎或系统控制能力。
const {contextBridge,ipcRenderer}=require('electron')
contextBridge.exposeInMainWorld('yuiro',{
 inspectPetModel:path=>ipcRenderer.invoke('live2d:inspect-model',path),
 on:()=>()=>{},onCursorPoint:()=>()=>{},onWindowBounds:()=>()=>{},
 startOverlayTracking:()=>Promise.resolve(),fitWindowToModel:()=>Promise.resolve()
})
