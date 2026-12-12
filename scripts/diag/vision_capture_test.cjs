const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {createRequire} = require('node:module')
const ts = createRequire(path.resolve('shell/package.json'))('typescript')
const handlers = new Map()
const source = {id: 'window:1:0', name: '测试窗口'}
let deferSources = false
let completeSources
const capturer = {
  getSources: async options => {
    assert.deepEqual(options, {types: ['window'], thumbnailSize: {width: 0, height: 0}})
    if (deferSources) await new Promise(resolve => {completeSources = resolve})
    return [source]
  },
}
const testModule = {exports: {}}
const filename = path.resolve('shell/src/main/visionCapture.ts')
const code = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText
new Function('require', 'module', 'exports', '__dirname', code)(
  id => id === 'electron' ? {desktopCapturer: capturer, ipcMain: {handle: (name, fn) => handlers.set(name, fn)}} : require(id),
  testModule, testModule.exports, path.dirname(filename),
)
process.env.ELECTRON_RENDERER_URL = 'http://localhost:5173'
const debug = Object.assign(new (require('node:events').EventEmitter)(),{
  mainFrame: {}, getURL: () => 'http://localhost:5173/dev.html?section=settings'})
let offer
debug.isDestroyed = () => false
const pet = {mainFrame: {}, getURL: () => 'http://localhost:5173/', isDestroyed: () => false,
  send(channel, payload) {if(channel==='vision:observation-state')return;assert.equal(channel, 'vision:draft-offer');offer=payload}}
let permission, display
const capture=testModule.exports.registerVisionCapture({
  setPermissionRequestHandler: cb => {permission = cb},
  setPermissionCheckHandler: () => {},
  setDisplayMediaRequestHandler: cb => {display = cb},
}, () => debug, () => [debug, pet], () => pet)
const event = {sender: debug, senderFrame: debug.mainFrame}
const request = (sender, mediaTypes, isMainFrame = true) => {
  let outcome
  permission(sender, 'media', value => {outcome = value},
    {mediaTypes, isMainFrame, requestingUrl: sender.getURL()})
  return outcome
}

async function main() {
  const snapshot=handlers.get('vision:observation-state'), begin=handlers.get('vision:observation-began')
  const end=handlers.get('vision:observation-ended'), stop=handlers.get('vision:request-stop')
  const petEvent={sender:pet,senderFrame:pet.mainFrame}
  const first={id:require('node:crypto').randomUUID(),kind:'camera'}
  const second={id:require('node:crypto').randomUUID(),kind:'window'}
  const stops=[]
  debug.send=(channel,id)=>{assert.equal(channel,'vision:stop-observation');stops.push(id)}
  assert.equal(begin(petEvent,first),false)
  assert.equal(begin({...event,senderFrame:{}},first),false)
  assert.equal(begin(event,first),true)
  assert.deepEqual(snapshot(petEvent),first)
  assert.equal(snapshot(event),null)
  assert.equal(begin(event,second),false)
  assert.equal(stop(event,first.id),false)
  assert.equal(stop(petEvent,first.id),true)
  assert.deepEqual(snapshot(petEvent),first)
  end(event,first.id)
  assert.equal(begin(event,second),true)
  assert.equal(capture.requestStop(first.id),false)
  end(event,first.id)
  assert.deepEqual(capture.active,second)
  assert.equal(capture.requestStop(second.id),true)
  assert.deepEqual(stops,[first.id,second.id])
  for(const signal of ['did-navigate','render-process-gone','destroyed']){
    debug.emit(signal)
    assert.equal(snapshot(petEvent),null)
    assert.equal(debug.listenerCount('did-navigate'),0)
    if(signal!=='destroyed')assert.equal(begin(event,second),true)
  }
  const attach = handlers.get('vision:offer-draft'), take = handlers.get('vision:take-draft')
  const finish = handlers.get('vision:finish-draft'), receiver = {sender:pet,senderFrame:pet.mainFrame}
  const img = {role:'hotaru',revision:1,jpeg:'/9j/2Q=='}
  assert.equal(await attach(receiver,img),'unavailable')
  assert.equal(await attach(event,{...img,jpeg:'bad'}),'unavailable')
  const pendingDraft = attach(event,img)
  assert.equal(await attach(event,img),'occupied')
  assert.equal(take(event,offer.id),null)
  assert.equal(take({...receiver,senderFrame:{}},offer.id),null)
  assert.equal(take(receiver,offer.id),img.jpeg)
  assert.equal(take(receiver,offer.id),null)
  finish(receiver,offer.id,'attached')
  assert.equal(await pendingDraft,'attached')
  const cancelled = attach(event,img)
  handlers.get('vision:revoke')(event)
  assert.equal(await cancelled,'stale')
  assert.equal(take(receiver,offer.id),null)
  assert.equal(request(pet, ['audio']), true)
  assert.equal(request(pet, ['audio'], false), false)
  assert.equal(request(debug, ['video']), false)
  assert.equal(handlers.get('vision:arm-camera')({...event, senderFrame: {}}), false)
  assert.equal(handlers.get('vision:arm-camera')(event), true)
  assert.equal(request(debug, ['video']), true)
  assert.equal(request(debug, ['video']), false)
  assert.equal(request(debug, []), false)
  assert.deepEqual(await handlers.get('vision:windows')(event), [source])
  assert.equal(await handlers.get('vision:select-window')(event, 'screen:1:0'), false)
  assert.equal(await handlers.get('vision:select-window')(event, source.id), true)
  assert.equal(request(pet, []), false)
  assert.equal(request(debug, [], false), false)
  assert.equal(request(debug, []), true)
  const share = {frame: debug.mainFrame, userGesture: true, videoRequested: true, audioRequested: false}
  display({...share, userGesture: false}, streams => assert.deepEqual(streams, {}))
  display({...share, audioRequested: true}, streams => assert.deepEqual(streams, {}))
  display(share, streams => assert.deepEqual(streams, {video: source}))
  assert.equal(request(debug, []), false)
  display(share, streams => assert.deepEqual(streams, {}))
  assert.equal(await handlers.get('vision:select-window')(event, source.id), false)
  deferSources = true
  const lateList = handlers.get('vision:windows')(event)
  handlers.get('vision:revoke')(event)
  completeSources()
  assert.deepEqual(await lateList, [])
  assert.equal(await handlers.get('vision:select-window')(event, source.id), false)
  deferSources = false
  await handlers.get('vision:windows')(event)
  deferSources = true
  const lateSelection = handlers.get('vision:select-window')(event, source.id)
  handlers.get('vision:revoke')(event)
  completeSources()
  assert.equal(await lateSelection, false)
  display(share, streams => assert.deepEqual(streams, {}))
  console.log('视觉权限回归通过：麦克风、摄像头一次性授权、选窗、音频拒绝、重放与迟到授权拒绝')
}
main().catch(error => {console.error(error); process.exitCode = 1})
