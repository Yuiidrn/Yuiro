"""实际调试台控件→跨窗口热更新；只临时修改新陪伴偏好并恢复。"""
import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import pages,connect
async def main():
 dev=next(p for p in pages() if 'dev.html' in p['url']);pet=next(p for p in pages() if p['title']=='Yuiro' and p['type']=='page')
 async def setup(c,e):
  await e("[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='外观').click()")
  for _ in range(80):
   if await e("[...document.querySelectorAll('button')].some(x=>x.textContent.trim()==='互动节奏')"):break
   await asyncio.sleep(.2)
  await e("[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='互动节奏').click()")
  await asyncio.sleep(.4)
  return await e("(()=>{const get=t=>[...document.querySelectorAll('label')].find(x=>x.textContent.includes(t)).querySelector('input');return {full:get('回复时播放已映射').checked,glow:get('正常回复结束后保留').checked,strength:get('游离幅度').value,hiyori:localStorage.getItem('yuiro-avatar-afterglow-enabled')}})()")
 before=await connect(dev,setup);report={'before':before,'scope':'real debugger controls and production pet; settings restored; no microphone/cloud/OS gestures'}
 async def controls(full,glow,strength):
  async def write(c,e):
   return await e("(()=>{const get=t=>[...document.querySelectorAll('label')].find(x=>x.textContent.includes(t)).querySelector('input');for(const [text,value]of [['回复时播放已映射',"+json.dumps(full)+"],['正常回复结束后保留',"+json.dumps(glow)+"]]){const i=get(text);i.checked=value;i.dispatchEvent(new Event('change',{bubbles:true}))}const r=get('游离幅度');r.value="+json.dumps(str(strength))+";r.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
  await connect(dev,write)
 async def read(c,e):
  return await e("(()=>{const a=[...document.querySelectorAll('*')].find(e=>e.__vueParentComponent?.setupState.sendText).__vueParentComponent.setupState;return a.petComponent.getCompanionState()})()")
 try:
  await controls(False,True,0)
  await asyncio.sleep(.2)
  state=await connect(pet,read);assert not state['settings']['replyMotionsEnabled'] and state['settings']['glanceStrength']==0
  async def start(c,e):
   await c('Page.bringToFront')
   await e("window.__settingsPet=[...document.querySelectorAll('*')].find(e=>e.__vueParentComponent?.setupState.sendText).__vueParentComponent.setupState.petComponent;__settingsPet.cancelPerformance();__settingsPet.playReplyFeedback('happy',true)")
   await asyncio.sleep(.5)
   return await e('__settingsPet.finishReplyFeedback(false);__settingsPet.getCompanionState()')
  report['active']=await connect(pet,start);assert report['active']['afterglow']
  await controls(False,False,0)
  await asyncio.sleep(.3)
  report['disabled']=await connect(pet,read);assert not report['disabled']['afterglow']
  await controls(False,True,0)
  await asyncio.sleep(.15)
  report['reenabled']=await connect(pet,read);assert not report['reenabled']['afterglow'],'must not revive old tail'
 finally:
  await controls(before['full'],before['glow'],before['strength'])
  async def clean(c,e):return await e("window.__settingsPet?.cancelPerformance();delete window.__settingsPet;true")
  await connect(pet,clean)
 report['restored']=await connect(pet,read)
 assert report['restored']['settings']['replyMotionsEnabled']==before['full'] and report['restored']['settings']['afterglowEnabled']==before['glow']
 async def verify(c,e):return await e("localStorage.getItem('yuiro-avatar-afterglow-enabled')")
 assert await connect(dev,verify)==before['hiyori']
 out=Path('docs/plan/companion-live/settings.json');out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('debugger hot update/cancel/no revival/role isolation/restoration passed')
if __name__=='__main__':asyncio.run(main())
