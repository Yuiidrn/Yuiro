"""验证独立桌面演示；只连接 demo 9233，不操作主桌宠。先生成本地音频。"""
import asyncio
import base64
import json
import urllib.request
from pathlib import Path

from appearance_thumbnails_live import connect

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/plan/song-demo-desktop'


async def main():
    page = next(p for p in json.load(urllib.request.urlopen(
        'http://127.0.0.1:9233/json/list')) if 'song-demo.html' in p['url'])
    OUT.mkdir(parents=True, exist_ok=True)

    async def work(call, ev):
        await call('Page.reload')
        await call('Page.bringToFront')
        for _ in range(80):
            if await ev('!!document.querySelector("canvas") && !!document.querySelector(".btn-primary") && !document.querySelector(".btn-primary").disabled'):
                break
            await asyncio.sleep(.25)
        else:
            raise RuntimeError('舞台就绪超时')
        root = (await call('DOM.getDocument'))['root']['nodeId']
        nodes = (await call('DOM.querySelectorAll', {
            'nodeId': root, 'selector': 'input[type=file]'}))['nodeIds']
        for node, name in zip(nodes, ['demo-piano-vowels.wav', 'demo-vowels.wav']):
            await call('DOM.setFileInputFiles', {'nodeId': node, 'files': [
                str(ROOT / '.env-local/song-demo' / name)]})
            await asyncio.sleep(.8)
        await ev('''(()=>{
          window.demoEvidence={starts:[],motions:[],samples:0,maxRms:0};
          const start=AudioBufferSourceNode.prototype.start;
          AudioBufferSourceNode.prototype.start=function(...a){window.demoContext=this.context;demoEvidence.starts.push(a);return start.apply(this,a)};
          const sample=AnalyserNode.prototype.getFloatTimeDomainData;
          AnalyserNode.prototype.getFloatTimeDomainData=function(a){sample.call(this,a);demoEvidence.samples++;demoEvidence.maxRms=Math.max(demoEvidence.maxRms,Math.sqrt(a.reduce((s,v)=>s+v*v,0)/a.length))};
          const stage=document.querySelector('#app')._vnode.component.refs.stage;
          const intent=stage.applyAvatarIntent;
          stage.applyAvatarIntent=function(a){demoEvidence.motions.push({at:window.demoContext?.currentTime,intent:a});return intent.call(this,a)};
        })()''')

        async def click(text):
            result = await call('Runtime.evaluate', {'expression':
                '[...document.querySelectorAll("button")].find(b=>b.textContent.trim()===' +
                json.dumps(text) + ').click()', 'userGesture': True, 'returnByValue': True})
            assert 'exceptionDetails' not in result, result

        await click('播放片段')
        states = []
        for delay, name in [(8, 'performance-01'), (11, 'performance-02'), (13, 'completed')]:
            await asyncio.sleep(delay)
            state = await ev('({time:window.demoContext?.currentTime,status:window.demoContext?.state,subtitle:document.querySelector("p[aria-live]").innerText,errors:[...document.querySelectorAll("[role=alert]")].map(x=>x.textContent),enabled:!document.querySelector(".btn-primary").disabled})')
            states.append(state)
            shot = await call('Page.captureScreenshot', {'format': 'png'})
            (OUT / (name + '.png')).write_bytes(base64.b64decode(shot['data']))
        evidence = await ev('demoEvidence')
        assert len(evidence['starts']) == 2, evidence
        assert evidence['starts'][0] == evidence['starts'][1], evidence
        assert [x['intent'].get('motion_index') for x in evidence['motions']] == [0, 3, 6, 1], evidence
        assert evidence['samples'] > 100 and evidence['maxRms'] > .01, evidence
        assert all(not s['errors'] for s in states), states
        assert states[-1]['enabled'], states
        await click('播放片段')
        await asyncio.sleep(1)
        await click('停止 / 复位')
        count = await ev('demoEvidence.samples')
        await asyncio.sleep(.5)
        assert await ev('demoEvidence.samples') == count, '停止后仍采样'
        result = dict(date='2026-11-29', model='016_live-mode_live_01',
                      durationSeconds=30.266, fullPlayback=evidence, states=states,
                      manualStopSamplingCeased=True,
                      limits=['合成音乐，非原唱', '输出图与动画实测，不代表人工听感或准确指法',
                              '音量口型，未进行音素识别'])
        (OUT / 'live-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        await call('Page.bringToFront')
        print('PASS: full playback, 4 timed motions, shared audio clock, RMS, manual stop; demo left ready')
    await connect(page, work)


if __name__ == '__main__':
    asyncio.run(main())
