/** 短时诊断探针：保留this/返回值/异常，只计同步耗时；父子阶段不可相加。 */
export function beginFrameProbe(targets:{name:string;object:any;method:string}[],now:()=>number=()=>performance.now()){
  const phases:Record<string,{samples:number;totalMs:number;maxMs:number;recentMs:number[]}>={}
  const restores:(()=>void)[]=[]
  try{for(const {name,object,method} of targets){
    if(typeof object?.[method]!=='function')continue
    const original=object[method]
    const stats={samples:0,totalMs:0,maxMs:0,recentMs:[] as number[]};phases[name]=stats
    const wrapped=function(this:any,...args:any[]){
      const start=now()
      try{return original.apply(this,args)}
      finally{
        const elapsed=Math.max(0,now()-start)
        stats.samples++;stats.totalMs+=elapsed;stats.maxMs=Math.max(stats.maxMs,elapsed)
        stats.recentMs.push(elapsed);if(stats.recentMs.length>1024)stats.recentMs.shift()
      }
    }
    object[method]=wrapped
    restores.push(()=>{if(object[method]===wrapped)object[method]=original})
  }}catch(error){for(const restore of restores.reverse())restore();throw error}
  let finished=false
  return {finish:()=>{
    if(!finished){finished=true;for(const restore of restores.reverse())restore()}
    return Object.fromEntries(Object.entries(phases).map(([name,p])=>{
      const sorted=[...p.recentMs].sort((a,b)=>a-b)
      return [name,{samples:p.samples,totalMs:p.totalMs,maxMs:p.maxMs,
        meanMs:p.samples?p.totalMs/p.samples:0,p95Ms:sorted[Math.floor((sorted.length-1)*.95)]??0}]
    }))
  }}
}
