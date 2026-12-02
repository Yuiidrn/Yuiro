import asyncio,json,sys
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 phase=sys.argv[1];out=Path('docs/plan/layout-regression-2026-12-01');out.mkdir(exist_ok=True)
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  if phase=='after':await c('Page.reload');await asyncio.sleep(4)
  await e('''(()=>{if(document.querySelector(".chat-input"))return;function find(v){if(!v)return;if(v.component?.type.__name==="BracketMenu")return v.component;if(v.component){const c=find(v.component.subTree);if(c)return c}for(const ch of Array.isArray(v.children)?v.children:[]){const c=find(ch);if(c)return c}}find(document.querySelector("#app")._vnode)?.emit("action","chat")})()''');await asyncio.sleep(.3)
  original=await e('window.yuiro.getPetLayout()')
  rect='document.querySelector("#app")._vnode.component.refs.petComponent.getLocalModelRect()'
  r={}
  try:
   await e('window.yuiro.setPetLayout('+json.dumps(original)+',false)');await asyncio.sleep(.4)
   r['base']=await e(rect)
   await e('window.layoutOldInput=document.querySelector(".chat-input").value;document.querySelector(".chat-input").value="长文本回归测试".repeat(150);document.querySelector(".chat-input").dispatchEvent(new Event("input",{bubbles:true}));window.layoutOldPadding=document.querySelector(".chat-dock").style.height;document.querySelector(".chat-dock").style.height="300px"')
   await asyncio.sleep(.5);r['expandedDock']=await e(rect)
   await e('document.querySelector(".chat-dock").style.height=window.layoutOldPadding;document.querySelector(".chat-input").value=window.layoutOldInput;document.querySelector(".chat-input").dispatchEvent(new Event("input",{bubbles:true}))');await asyncio.sleep(.4)
   for name,patch in [('zoom',{'fillRatio':min(2,original['fillRatio']+.1)}),('horizontal',{'xOffset':original['xOffset']+15}),('vertical',{'yOffset':.55 if original['yOffset']!=.55 else .6})]:
    await e('window.yuiro.setPetLayout('+json.dumps({**original,**patch})+',false)');await asyncio.sleep(.4);r[name]=await e(rect)
   if phase=='after':
    assert abs(r['base']['width']-r['expandedDock']['width'])<.01,r
    assert r['zoom']['width']>r['base']['width']+1,r
    assert abs(r['horizontal']['left']-r['base']['left']-15)<.1,r
    assert abs(r['vertical']['top']-r['base']['top'])>1,r
    assert abs(r['base']['width']/r['base']['height']-r['zoom']['width']/r['zoom']['height'])<1e-6,r
   (out/(phase+'.json')).write_text(json.dumps(r,indent=2),encoding='utf-8');print(phase,json.dumps(r))
  finally:
   await e('window.yuiro.setPetLayout('+json.dumps(original)+',false)')
 await connect(p,work)
asyncio.run(main())
