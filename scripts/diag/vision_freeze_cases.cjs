// 隔离调试台中的真实 Worker 和画布视频。只在 vision_summary_live.cjs --freeze 下运行。
module.exports = async function freezeCases({root,role,button,wait,nextTick}) {
  const source=document.createElement('canvas')
  source.width=1920;source.height=1080
  const ctx=source.getContext('2d')
  let track,lit=false,outside=false,inside=false
  function paint(){
    ctx.fillStyle='#242628';ctx.fillRect(0,0,source.width,source.height)
    if(outside){ctx.fillStyle='#ff0000';ctx.fillRect(0,0,300,1080)}
    if(inside){ctx.fillStyle='#fff';ctx.fillRect(480,270,960,540)}
    if(lit){ctx.fillStyle='#ffe4a0';ctx.fillRect(480,360,240,180)}
  }
  const timer=setInterval(paint,100)
  window.yuiro.visionWindows=async()=>[{id:'fixture',name:'色块窗口'}]
  window.yuiro.visionSelectWindow=async()=>true
  navigator.mediaDevices.getDisplayMedia=async()=>{
    paint()
    const stream=source.captureStream(10)
    track=stream.getVideoTracks()[0]
    return stream
  }
  const editor=()=>root.querySelector('.frozen-editor')
  const heading=()=>root.querySelector('.vision-heading').textContent
  async function arm(scoped=false){
    lit=false;outside=false;inside=false
    button('选择窗口').click()
    await wait(()=>root.querySelector('[aria-label="采集窗口"]'))
    const picker=root.querySelector('[aria-label="采集窗口"]')
    picker.value='fixture';picker.dispatchEvent(new Event('change'))
    await wait(()=>button('开始本地观察'))
    button('开始本地观察').click()
    await wait(()=>button('定格下一处变化'))
    if(scoped){
      button('圈选观察区').click();await nextTick()
      if(button('定格下一处变化'))throw Error('圈选途中允许定格')
      root.querySelector('.vision-feed .crop-surface').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))
      await nextTick()
      if(!button('圈选观察区')||root.querySelector('.watch-outline'))throw Error('取消后仍保留草稿选区')
      button('圈选观察区').click();await nextTick()
      button('使用观察区').click();await nextTick()
    } else if (root.querySelector('.watch-outline'))throw Error('窗口观察区残留')
    button('定格下一处变化').click()
    await wait(()=>heading().includes('等待下一处局部变化'))
  }
  async function freeze(){
    await arm()
    lit=true;paint()
    await wait(editor)
    if(track.readyState!=='ended'||root.querySelector('video'))throw Error('定格仍在采集')
    const canvas=editor().querySelector('canvas')
    if(canvas.width!==1280||canvas.height!==720)throw Error('定格缓冲尺寸异常')
    if(root.querySelector('.observation-options,.observation-summary')||!root.querySelector('.image-workspace'))
      throw Error('定格编辑区混入摄像头设置')
    return canvas
  }
  try{
    await arm(true)
    outside=true;paint()
    await new Promise(resolve=>setTimeout(resolve,1400))
    if(!button('取消定格'))throw Error('观察区外变化误触发')
    inside=true;paint();await wait(editor)
    const scoped=editor().querySelector('canvas')
    if(scoped.width!==960||scoped.height!==540||track.readyState!=='ended')throw Error('定格没有按观察区裁剪')
    for(const [x,y] of [[0,0],[959,539],[480,270]]){
      if(scoped.getContext('2d').getImageData(x,y,1,1).data[1]<240)throw Error('定格包含观察区外像素')
    }
    button('使用整个观察区').click()
    await wait(()=>root.querySelector('.vision-preview img')?.naturalWidth===960)
    button('停止并清除').click();await nextTick()
    await arm(true)
    source.width=1600
    await wait(()=>button('圈选观察区') && button('定格下一处变化'))
    if(root.querySelector('.watch-outline'))throw Error('窗口缩放后仍使用旧选区')
    button('停止并清除').click();await nextTick()
    source.width=1920
    const shot=await freeze()
    window.yuiro.offerVisionDraft=async()=> 'occupied'
    button('将选区放入聊天').click()
    await wait(()=>root.querySelector('[role="alert"]')?.textContent.includes('已有待发送图片'))
    if(editor()?.querySelector('canvas')!==shot)throw Error('聊天有草稿时原定格未保留')
    const surface=editor().querySelector('.crop-surface')
    const outline=editor().querySelector('.crop-outline')
    const initial=outline.style.left
    surface.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));await nextTick()
    if(outline.style.left===initial)throw Error('键盘未能移动选区')
    const initialWidth=outline.style.width
    surface.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true}));await nextTick()
    if(outline.style.width===initialWidth)throw Error('键盘未能调整选区大小')
    button('恢复变化选区').click();await nextTick()
    if(outline.style.left!==initial)throw Error('未能恢复变化选区')
    role.value='hiyori';await nextTick()
    if(editor()||button('使用选区')||root.contains(shot))throw Error('换角后定格仍存在')
    await arm()
    role.value='hotaru';await nextTick()
    if(track.readyState!=='ended'||button('取消定格'))throw Error('换角后仍在等变化')
    await freeze()
    button('使用整帧').click();await wait(()=>root.querySelector('.vision-preview img')?.naturalWidth===1280)
    button('停止并清除').click();await nextTick()
    await freeze()
    const start=performance.now()
    while(editor()&&performance.now()-start<32000)await new Promise(resolve=>setTimeout(resolve,200))
    const expiryMs=Math.round(performance.now()-start)
    if(editor()||root.querySelector('.vision-preview img')||expiryMs<29000||!heading().includes('到期'))
      throw Error('定格到期未清除')
    return {scoped:[960,540],outsideIgnored:true,source:[1920,1080],frozen:[1280,720],keyboard:true,roleCleanup:true,wholeFrame:true,expiryMs}
  }finally{clearInterval(timer)}
}
