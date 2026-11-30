/** 固定本地媒体库，不接受文件路径；遵守项目数据落 D 盘的约定。 */
import {app,ipcMain,type WebContents} from 'electron'
import {mkdir,readFile,writeFile,stat,rm} from 'node:fs/promises'
import {join,dirname} from 'node:path'
import {createHash} from 'node:crypto'
const LIMIT=20*1024*1024
export function registerSongAudioStore(allowed:(sender:WebContents)=>boolean):void{
  function location(key:unknown,kind:unknown):string{
    if(typeof key!=='string'||key.length>2000||!['main','vocal'].includes(String(kind)))throw Error('音轨标识无效')
    const fields=JSON.parse(key)
    if(!Array.isArray(fields)||fields.length!==3||!fields.every(v=>typeof v==='string'&&v.length>0&&v.length<1000))throw Error('音轨归属无效')
    return join(process.env.YUIRO_DATA_DIR||app.getPath('userData'),'song-audio',createHash('sha256').update(key).digest('hex'),String(kind))
  }
  ipcMain.handle('song:audio-save',async(event,key,kind,file:{name:string;type:string;data:ArrayBuffer})=>{
    if(!allowed(event.sender))throw Error('窗口无权保存音轨')
    const path=location(key,kind)
    if(!file||!(file.data instanceof ArrayBuffer)||file.data.byteLength>LIMIT||!file.data.byteLength)throw Error('音轨须在20MB内')
    await mkdir(dirname(path),{recursive:true})
    await writeFile(path,Buffer.from(file.data))
    await writeFile(path+'.json',JSON.stringify({name:String(file.name||'audio.wav').slice(0,255),type:String(file.type||'audio/wav').slice(0,100)}))
  })
  ipcMain.handle('song:audio-read',async(event,key)=>{
    if(!allowed(event.sender))throw Error('窗口无权读取音轨')
    const result:Record<string,{name:string;type:string;data:Uint8Array}>={}
    for(const kind of ['main','vocal']){
      const path=location(key,kind)
      try{
        if((await stat(path)).size>LIMIT)throw Error('已存音轨超出预算')
        const meta=JSON.parse(await readFile(path+'.json','utf8'))
        result[kind]={...meta,data:await readFile(path)}
      }catch(e){if((e as NodeJS.ErrnoException).code!=='ENOENT')throw e}
    }
    return result
  })
  ipcMain.handle('song:audio-delete',async(event,key)=>{
    if(!allowed(event.sender))throw Error('窗口无权删除音轨')
    for(const kind of ['main','vocal']){const path=location(key,kind);await rm(path,{force:true});await rm(path+'.json',{force:true})}
  })
}
