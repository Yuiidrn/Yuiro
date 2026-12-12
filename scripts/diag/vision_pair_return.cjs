// 换位前后各看两侧。采样计时以面板更换画面为起点，眼睛方向以镜像后的最终参数为准。
const assert=require('node:assert/strict')
const {setTimeout:delay}=require('node:timers/promises')

module.exports=async function returnCases({role,call,request,execute,label}){
  const trials=[]
  // 隔离窗口中测量预检的主线程交付和异步回传时间。
  await execute('('+measureProbes.toString()+')()')
  for(const order of ['normal','reverse'])for(const side of ['left','right']){
    const expected=(side==='left')===(order==='normal')?'self':'friend'
    for(const kind of ['blank',label]){
      const {data}=await request('fixture',{pair_scene:[order,side,kind].join('_')})
      await call('load',kind,data.jpeg)
    }
    await request('start',{role,pair:true,shared:true})
    await call('begin','blank',false,'fresh',15)
    const frames=[]
    let shown
    for(let i=0;i<23;i++){
      const {ms,jpeg}=await call('packet')
      const {data,events}=await request('frame',{jpeg})
      assert.equal(events.length,1)
      const e=events[0]
      assert.equal(e.type,'vision:attention')
      assert(!data.attention&&!('profile' in e||'focus' in e||'label' in e||'lines' in e))
      if(data.focus==='object'){
        assert.equal(data.object.label,label)
        assert.equal(e.x<0,side==='left')
        assert(e.y>0&&!('pair_target' in data.lines))
      }else if(data.focus){
        assert.equal(data.lines.pair_target,Number(data.focus==='friend'))
        assert.equal(e.x>0,(data.focus==='friend')===(order==='normal'))
      }
      frames.push([ms,data.focus,data.object?.label,data.elapsed_ms])
      await call('reply',data,events,i===22)
      if(i===10){
        assert.equal(data.focus,'self')
        if((order==='reverse')!==process.argv.includes('--late-first'))await delay(92)
        shown=await call('swap',label)
      }
    }
    const {points}=await call('finish',false)
    await execute('window.deliver('+JSON.stringify((await request('stop')).events)+')')
    const obj=frames.findIndex(row=>row[1]==='object')
    const after=frames.slice(obj+1).filter(row=>row[1]!=='object')
    const gaze=points.find(p=>p.ms>frames[obj]?.[0]&&p.source==='camera'&&p.eyeY<-.04)
    const back=points.find(p=>p.ms>after[0]?.[0]&&p.source==='camera'&&p.eyeY>.04&&Math.abs(p.eyeX)>.07)
    assert(obj>10&&gaze&&back&&after.length>=2,JSON.stringify({order,side,frames,gaze,back}))
    const actual=after[0][1]
    assert(after.every(row=>row[1]===actual))
    assert.equal(back.eyeX>0,(actual==='self')===(order==='normal'))
    const probeMs=await execute('window.pairProbeMs.splice(0)')
    const gaps=points.slice(1).map((point,i)=>point.ms-points[i].ms).sort((a,b)=>a-b)
    const row={order,side,label,expected,actual,shown,gaze:gaze.ms,back:back.ms,probeMs,
      frameP95:gaps[Math.ceil(gaps.length*.95)-1],maxGap:gaps.at(-1),
      eyeX:+back.eyeX.toFixed(3),eyeY:+back.eyeY.toFixed(3),frames}
    trials.push(row)
    console.error('位置回看',role,order,side,expected,actual,gaze.ms-shown,back.ms-gaze.ms)
    if(!process.argv.includes('--record-original')){
      assert.equal(actual,expected)
      assert(probeMs.length&&probeMs.every(x=>typeof x.changed==='boolean'))
      assert(probeMs.filter(x=>x.changed).length<=1)
      assert(frames[10][0]-frames[9][0]>165,'静止时不应加快采集')
    }
  }
  return trials
}

function measureProbes(){
  window.pairProbeMs=[]
  let start
  window.VideoFrame=new Proxy(window.VideoFrame,{
    construct(target,args){
      if(args[0] instanceof HTMLCanvasElement)start=performance.now()
      return Reflect.construct(target,args)
    }
  })
  const post=Worker.prototype.postMessage
  Worker.prototype.postMessage=function(...args){
    if(!args[0].before)return post.apply(this,args)
    const at=start
    const row={}
    this.addEventListener('message',({data})=>{
      row.total=+(performance.now()-at).toFixed(2)
      row.changed=data.changed
    },{once:true})
    post.apply(this,args)
    row.main=+(performance.now()-at).toFixed(2)
    window.pairProbeMs.push(row)
  }
}
