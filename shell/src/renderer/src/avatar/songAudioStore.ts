/** 固定媒体库由主进程托管；渲染层不接触任意路径，不把音频写入浏览器配置目录。 */
export interface SongAudioFiles {main?:File;vocal?:File}
export const songAudioKey=(role:string,model:string,id:string)=>JSON.stringify([role,model,id])
export async function readSongAudio(key:string):Promise<SongAudioFiles>{
  const stored=await window.yuiro.readSongAudio(key),result:SongAudioFiles={}
  for(const kind of ['main','vocal'] as const){
    const entry=stored[kind]
    if(entry)result[kind]=new File([new Uint8Array(entry.data)],entry.name,{type:entry.type})
  }
  return result
}
export async function saveSongAudio(key:string,kind:'main'|'vocal',file:File):Promise<void>{
  await window.yuiro.saveSongAudio(key,kind,{name:file.name,type:file.type,data:await file.arrayBuffer()})
}
export async function deleteSongAudio(key:string):Promise<void>{await window.yuiro.deleteSongAudio(key)}
