import asyncio,json,hashlib
from pathlib import Path
from appearance_thumbnails_live import connect,pages
LIVE='/live2d/Hotaru Shiomi/016_live_01/016_live_01.model3.json'
async def main():
 pet=next(p for p in pages() if 'index.html' in p['url'])
 async def run(pc,pe):
  await asyncio.sleep(3)
  await pc('Page.reload');await asyncio.sleep(3)
  before=await pe('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner')
  original=before['modelPath'];assert before['characterId']=='hotaru'
  snapshot="(async()=>{const r=await fetch('http://127.0.0.1:8200/api/config',{headers:{'x-yuiro-secret':await window.yuiro.getEngineSecret()}});return JSON.stringify(await r.json())})()"
  config=await pe(snapshot)
  await pe('window.yuiro.openDev("settings")');await asyncio.sleep(2)
  dev=next(p for p in pages() if 'dev.html' in p['url'])
  async def test(dc,de):
   async def wait(expr,ev=pe):
    for _ in range(100):
     if await ev(expr):return
     await asyncio.sleep(.2)
    raise RuntimeError(expr)
   async def button(text):await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==='+json.dumps(text)+').click()')
   await dc('Page.reload');await asyncio.sleep(2)
   await button('外观');await asyncio.sleep(2)
   models=await de('window.yuiro.scanLive2dModels()')
   assert len([m for m in models if 'Hotaru Shiomi/' in m['path']])==5
   await de('''window.studioInstance=(()=>{function walk(v){if(!v)return;if(v.component?.type.__name==='AppearanceStudio')return v.component;const c=v.component&&walk(v.component.subTree);if(c)return c;for(const a of Array.isArray(v.children)?v.children:[]){const r=walk(a);if(r)return r}}return walk(document.querySelector('#app')._vnode)})();void 0''')
   try:
    await de('window.yuiro.setPetOutfit('+json.dumps(LIVE)+',"hotaru")')
    await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()==='+json.dumps(LIVE)+'&&document.querySelector("#app")._vnode.component.refs.petComponent.getCompanionState().ready')
    after=await pe('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner')
    for key in ['sessionId','characterId','characterRevision','generation']:assert before[key]==after[key],(key,before,after)
    assert config==await pe(snapshot),'engine configuration changed'
    await wait('!document.querySelector(".stage-loading")',de)
    await de('''(()=>{const s=document.querySelector('[aria-label="每页资源数"]');s.value='0';s.dispatchEvent(new Event('change',{bubbles:true}))})()''')
    await asyncio.sleep(.3);assert await de('document.querySelectorAll(".resource-tile").length')==67
    await button('表情');await asyncio.sleep(.3);assert await de('document.querySelectorAll(".resource-tile").length')==46
    await de('studioInstance.refs.stage.applyAvatarIntent({motion:"Motion",motion_index:34,duration_ms:2100,priority:4})')
    await asyncio.sleep(.3);await button('暂停预览');await asyncio.sleep(3)
    assert await de('studioInstance.refs.stage.getAvatarState().motion')=='Motion','pause lost motion to release timer'
    await button('继续预览');await asyncio.sleep(.3);await button('停止 / 复位')
    assert await de('studioInstance.refs.stage.getAvatarState().motion')==''
    await de('window.yuiro.applyPetIntent('+json.dumps(dict(characterId='hotaru',modelPath=LIVE,motion='Motion',motionIndex=34,durationMs=2100))+')')
    await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getAvatarState().motion!==""')
    await de('window.yuiro.stopPetPreview("hotaru",'+json.dumps(LIVE)+')')
    await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getAvatarState().motion===""')
    await pe('document.querySelector("#app")._vnode.component.refs.petComponent.playReplyFeedback("happy",true)')
    await de('window.yuiro.stopPetPreview("hotaru",'+json.dumps(LIVE)+')');await asyncio.sleep(.2)
    assert await pe('document.querySelector("#app")._vnode.component.refs.petComponent.getReplyFeedbackState().active'),'preview stop interfered with unrelated reply'
    await pe('document.querySelector("#app")._vnode.component.refs.petComponent.cancelPerformance()')
    await de('window.yuiro.setPetOutfit('+json.dumps(original)+',"hiyori")');await asyncio.sleep(.4)
    assert await pe('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()')==LIVE
    result={'fiveHotaruVariants':True,'allMotions':67,'allExpressions':46,'pauseSurvivesTimeout':True,'previewStop':True,'mainPreviewStopOwnedOnly':True,'crossRoleRejected':True,'sessionAndEngineConfigurationUnchanged':True}
    Path('docs/plan/2026-12-03-outfits-live.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('PASS complete resources, preview pause/resume/stop, costume isolation and unchanged engine configuration/session')
   finally:
    await de('window.yuiro.setPetOutfit('+json.dumps(original)+',"hotaru")')
    await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()==='+json.dumps(original)+'&&document.querySelector("#app")._vnode.component.refs.petComponent.getCompanionState().ready')
  await connect(dev,test)
 await connect(pet,run)
asyncio.run(main())
