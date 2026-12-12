"""双角色真实画布参数/像素同步诊断；不录桌面、不取消捕获保护、不宣称自然度评分。"""
import asyncio
import argparse
import base64
import json
from pathlib import Path

from appearance_thumbnails_live import connect, pages
from avatar_dual_natural_acceptance_live import select_role

OUT = Path('docs/plan/2026-12-04-expression-artifacts')
SAMPLE = r'''(async()=>{
const stage=document.querySelector('#app')._vnode.component.refs.petComponent;
const source=stage.canvasRef;if(!(source instanceof HTMLCanvasElement))throw Error('missing actual canvas');
const readback=true;
if(document.visibilityState!=='visible')throw Error('actual renderer hidden');
stage.cancelPerformance();
const raster=document.createElement('canvas');raster.width=96;raster.height=128;
const ctx=raster.getContext('2d',{willReadFrequently:true});
const started=performance.now(),rows=[],pictures=[],peaks=new Map();let previous=null,previousTime=started,phase='settle',nextPicture=0;
const marks=[.3,1.6,3.9,6.3,8.5,10.8];
function apply(t){
 const next=t<.8?'settle':t<3.2?'happy':t<5.6?'thinking':t<8?'shy':'afterglow';
 if(next!==phase){phase=next;if(next==='afterglow')stage.finishReplyFeedback(false);else if(!stage.playReplyFeedback(next,true))throw Error('profile blocked: '+next)}
}
await new Promise((resolve,reject)=>{
 function sample(){try{
  const now=performance.now(),seconds=(now-started)/1000,dt=now-previousTime,costStart=performance.now();
  apply(seconds);
  const rect=stage.getLocalModelRect(),scale=Math.min(90/rect.width,122/rect.height);
  ctx.clearRect(0,0,96,128);
  const ratioX=source.width/source.clientWidth,ratioY=source.height/source.clientHeight;
  if(readback)ctx.drawImage(source,rect.left*ratioX,rect.top*ratioY,rect.width*ratioX,rect.height*ratioY,
   (96-rect.width*scale)/2,(128-rect.height*scale)/2,rect.width*scale,rect.height*scale);
  const pixels=readback?ctx.getImageData(0,0,96,128).data:new Uint8ClampedArray(0);let all=0,head=0;
  if(previous){for(let i=0;i<pixels.length;i+=4){const a=pixels[i+3]/255,b=previous[i+3]/255;
    const d=(Math.abs(pixels[i]*a-previous[i]*b)+Math.abs(pixels[i+1]*a-previous[i+1]*b)+Math.abs(pixels[i+2]*a-previous[i+2]*b)+Math.abs(pixels[i+3]-previous[i+3]))/(4*255);
    all+=d;if(i<96*43*4)head+=d;
  }}
  all/=96*128;head/=96*43;
  const normalized=dt>0?head*16.667/dt:0;
  const physics=stage.getPhysicsPoseState(),embodied=stage.getEmbodimentState(),companion=stage.getCompanionState();
  const row={seconds,dt_ms:dt,phase,pixel_all:all,pixel_top_third:head,normalized_top_third:normalized,
    head:physics.inputs,physics_mismatches:physics.mismatches,afterglow:companion.afterglow,expression_weight:companion.weight,
    direction:embodied.direction.emotion};
  if(readback&&previous&&dt<60&&normalized>(peaks.get(phase)?.value??-1))peaks.set(phase,{value:normalized,seconds,before:previous.slice(),after:pixels.slice()});
  previous=pixels;previousTime=now;
  if(readback&&nextPicture<marks.length&&seconds>=marks[nextPicture]){
    pictures.push({phase,seconds,full:stage.capturePreview(false),head:stage.capturePreview(true)});nextPicture++;
  }
  row.capture_ms=performance.now()-costStart;rows.push(row);
  if(seconds<12)requestAnimationFrame(sample);else resolve();
 }catch(error){reject(error)}}requestAnimationFrame(sample);
});
const sheet=document.createElement('canvas');sheet.width=pictures.length*180;sheet.height=470;
const paint=sheet.getContext('2d');paint.fillStyle='#edf1ee';paint.fillRect(0,0,sheet.width,sheet.height);
async function draw(data,x,y){const img=new Image();img.src=data;await img.decode();paint.drawImage(img,x,y)}
for(let i=0;i<pictures.length;i++){const p=pictures[i];await draw(p.full,i*180,28);await draw(p.head,i*180,284);paint.fillStyle='#30443b';paint.font='12px sans-serif';paint.fillText(p.phase+' '+p.seconds.toFixed(1)+'s',i*180+8,18)}
const peakImages=[];for(const [name,p] of peaks){const strip=document.createElement('canvas');strip.width=192;strip.height=128;const s=strip.getContext('2d');s.putImageData(new ImageData(p.before,96,128),0,0);s.putImageData(new ImageData(p.after,96,128),96,0);peakImages.push({phase:name,seconds:p.seconds,value:p.value,png:strip.toDataURL('image/png')})}
return {scope:'actual controlled renderer at fixed canvas-local crop; top third is geometric region, not face detector; pixel outliers are not naturalness verdicts',rows,contact:sheet.toDataURL('image/png'),peakImages,
 visibility:document.visibilityState,readback_enabled:readback,physics:stage.getPhysicsPoseState().mismatches};
})()'''


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-readback', action='store_true')
    parser.add_argument('--role', choices=['hiyori', 'hotaru'])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    pet = next(page for page in pages() if 'index.html' in page['url'])
    async def original_state(call, evaluate):
        await evaluate('window.yuiro.openDev("settings")')
        return await evaluate('localStorage.getItem("yuiro-active-character")')
    original = await connect(pet, original_state)
    await asyncio.sleep(2)
    results = []
    try:
        roles = [args.role] if args.role else ['hiyori', 'hotaru']
        for role in roles:
            await select_role(role)
            async def measure(call, evaluate):
                await call('Page.bringToFront')
                key = 'yuiro-avatar-reply-motions-enabled'+(':hotaru' if role == 'hotaru' else '')
                saved = {k: await evaluate('localStorage.getItem('+json.dumps(k)+')') for k in [key, 'yuiro-embodied-performance-v1']}
                async def storage(k, value):
                    await evaluate('(()=>{const k='+json.dumps(k)+',v='+json.dumps(value)+';if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);window.dispatchEvent(new StorageEvent("storage",{key:k,newValue:v,storageArea:localStorage}))})()')
                try:
                    assert await evaluate('document.querySelector("#app")._vnode.component.refs.petComponent.$props.presence==="idle"&&!document.querySelector(".mic-btn.recording")')
                    await storage(key, 'false')
                    prefs = json.loads(saved['yuiro-embodied-performance-v1'] or '{}')
                    prefs[role] = {**prefs.get(role, {}), 'semantic': False, 'gaze': False, 'head': True, 'headAmount': 1, 'emotion': True, 'emotionAmount': 1}
                    await storage('yuiro-embodied-performance-v1', json.dumps(prefs))
                    await asyncio.sleep(.3)
                    data = await evaluate(SAMPLE.replace('const readback=true;', 'const readback=false;') if args.no_readback else SAMPLE)
                    contact = OUT / f'{role}-expression-phases.png'
                    image_data = data.pop('contact')
                    if not args.no_readback:
                        contact.write_bytes(base64.b64decode(image_data.split(',')[1]))
                    for image in data['peakImages']:
                        path = OUT / f'{role}-pixel-peak-{image["phase"]}.png'
                        path.write_bytes(base64.b64decode(image.pop('png').split(',')[1]))
                        image['path'] = path.as_posix()
                    data['role'] = role
                    data['contact_path'] = None if args.no_readback else contact.as_posix()
                    assert data['physics'] == 0 and len(data['rows']) > 100
                    assert all(row['capture_ms'] >= 0 for row in data['rows'])
                    results.append(data)
                    print('sampled', role, 'frames', len(data['rows']), 'max_capture_ms', round(max(row['capture_ms'] for row in data['rows']), 2), flush=True)
                finally:
                    await evaluate('document.querySelector("#app")._vnode.component.refs.petComponent.cancelPerformance()')
                    for k, value in saved.items():
                        await storage(k, value)
            await connect(next(page for page in pages() if 'index.html' in page['url']), measure)
    finally:
        await select_role(original)
    assert {row['role'] for row in results} == set(roles), 'Every requested role capture is required'
    report_name = '2026-12-04-embodied-no-readback-profile.json' if args.no_readback else '2026-12-04-embodied-pixel-live.json'
    Path('docs/plan', report_name).write_text(json.dumps({'roles': results, 'restored_role': original, 'limitations': ['Controlled procedural profiles, full reply clips temporarily disabled', 'No audio, real microphone or camera test', 'Portrait crops recenter independently: use full figures and fixed-crop pixel metrics for position', 'Capture work itself affects frame time; no universal naturalness threshold']}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('PASS:', len(results), 'actual role canvases; readback', not args.no_readback, '; original role/preferences restored; capture protection unchanged')


if __name__ == '__main__':
    asyncio.run(main())
