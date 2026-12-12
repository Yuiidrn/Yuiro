import {desktopCapturer, ipcMain, type Session, type WebContents} from 'electron'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {randomUUID} from 'node:crypto'
import type {DraftOffer, DraftResult, VisionDraft} from '../shared/visionDraft'
import type {VisionObservation} from '../shared/visionObservation'

/** 授权与选窗只接受本机调试台主框架，授权在下一次请求后消耗。 */
export function registerVisionCapture(
  session: Session,
  debug: () => WebContents | undefined,
  microphones: () => (WebContents | undefined)[],
  pet: () => WebContents | undefined,
  changed: () => void = () => {},
) {
  let cameraGrant: {sender: WebContents; expires: number} | undefined
  let screenGrant: {sender: WebContents; source: Electron.DesktopCapturerSource; expires: number} | undefined
  let windowSelection: {sender: WebContents; ids: Set<string>; expires: number} | undefined
  let windowRequest = 0
  const renderer = process.env.ELECTRON_RENDERER_URL
  const trustedUrl = (url: string, pages = ['', 'index.html', 'dev.html', 'diary.html']) => {
    const base = url.split(/[?#]/, 1)[0]
    return pages.some(page => base === (renderer
      ? new URL(page, renderer.endsWith('/') ? renderer : renderer + '/').href
      : pathToFileURL(join(__dirname, '../renderer', page || 'index.html')).href))
  }
  const trustedFrame = (event: Electron.IpcMainInvokeEvent) =>
    event.sender === debug() && event.senderFrame === event.sender.mainFrame
    && trustedUrl(event.sender.getURL())
  let observation:VisionObservation|null = null
  let owner:WebContents|undefined
  function publish() {
    const target = pet()
    if (target && !target.isDestroyed() && trustedUrl(target.getURL(), ['', 'index.html']))
      target.send('vision:observation-state',observation)
    changed()
  }
  function clearObservation() {
    if (!owner) return
    owner.removeListener('did-navigate',clearObservation)
    owner.removeListener('render-process-gone',clearObservation)
    owner.removeListener('destroyed',clearObservation)
    owner = undefined
    observation = null
    publish()
  }
  const petFrame = (event:Electron.IpcMainInvokeEvent) =>
    event.sender===pet() && event.senderFrame===event.sender.mainFrame && trustedUrl(event.sender.getURL(),['','index.html'])
  function requestStop(id:unknown) {
    if (!observation || observation.id!==id || !owner || owner!==debug() || owner.isDestroyed()) return false
    owner.send('vision:stop-observation',id)
    return true
  }
  ipcMain.handle('vision:observation-began',(event, value:VisionObservation)=>{
    if (!trustedFrame(event) || !trustedUrl(event.sender.getURL(),['dev.html']) || !value ||
        typeof value.id!=='string' || !/^[\da-f-]{36}$/i.test(value.id) || !['camera','window'].includes(value.kind)) return false
    if (owner) return owner===event.sender && observation?.id===value.id && observation.kind===value.kind
    owner = event.sender
    observation = {id:value.id,kind:value.kind}
    owner.once('did-navigate',clearObservation)
    owner.once('render-process-gone',clearObservation)
    owner.once('destroyed',clearObservation)
    publish()
    return true
  })
  ipcMain.handle('vision:observation-ended',(event,id:unknown)=>{
    if (trustedFrame(event) && owner===event.sender && observation?.id===id) clearObservation()
  })
  ipcMain.handle('vision:observation-state',event=>petFrame(event) ? observation : null)
  ipcMain.handle('vision:request-stop',(event,id:unknown)=>petFrame(event) && requestStop(id))
  let draft: {offer:DraftOffer; jpeg:string; claimed:boolean; source:WebContents; target:WebContents;
    finish:(result:DraftResult)=>void} | undefined
  ipcMain.handle('vision:offer-draft', (event, value:VisionDraft): Promise<DraftResult> | DraftResult => {
    const target = pet()
    if (!trustedFrame(event) || !trustedUrl(event.sender.getURL(), ['dev.html']) || !target ||
        target.isDestroyed() || !trustedUrl(target.getURL(), ['', 'index.html'])) return 'unavailable'
    if (!value || typeof value.role !== 'string' || !value.role || value.role.length > 100 ||
        !Number.isSafeInteger(value.revision) || value.revision < 0 ||
        typeof value.jpeg !== 'string' || value.jpeg.length > 699052 || value.jpeg.length % 4 !== 0 ||
        !value.jpeg.startsWith('/9j/') || !/^[A-Za-z0-9+/]+={0,2}$/.test(value.jpeg) ||
        Buffer.byteLength(value.jpeg, 'base64') > 512 * 1024) return 'unavailable'
    if (draft) return 'occupied'
    const offer = {id:randomUUID(), role:value.role, revision:value.revision, expires:Date.now()+3000}
    return new Promise(resolve => {
      const finish = (result:DraftResult) => {
        if (draft?.offer.id !== offer.id) return
        clearTimeout(timeout)
        draft = undefined
        resolve(result)
      }
      const timeout = setTimeout(()=>finish('unavailable'), 3000)
      draft = {offer, jpeg:value.jpeg, claimed:false, source:event.sender, target, finish}
      try {target.send('vision:draft-offer', offer)} catch {finish('unavailable')}
    })
  })
  const currentOffer = (event:Electron.IpcMainInvokeEvent, id:unknown) =>
    draft && id === draft.offer.id && Date.now() < draft.offer.expires &&
    event.sender === draft.target && event.sender === pet() && event.senderFrame === event.sender.mainFrame &&
    trustedUrl(event.sender.getURL(), ['', 'index.html']) && draft.source === debug() &&
    !draft.source.isDestroyed() && trustedUrl(draft.source.getURL(), ['dev.html']) ? draft : undefined
  ipcMain.handle('vision:take-draft', (event, id:unknown) => {
    const item = currentOffer(event,id)
    if (!item || item.claimed) return null
    item.claimed = true
    const jpeg = item.jpeg
    item.jpeg = ''
    return jpeg
  })
  ipcMain.handle('vision:finish-draft', (event, id:unknown, result:DraftResult) => {
    const item = currentOffer(event,id)
    if (item && ((result === 'attached' && item.claimed) || result === 'occupied' || result === 'stale')) item.finish(result)
  })
  const cameraAllowed = (contents: WebContents) =>
    contents === debug() && cameraGrant?.sender === contents && cameraGrant.expires >= Date.now()
  const windowAllowed = (contents: WebContents) =>
    contents === debug() && screenGrant?.sender === contents && screenGrant.expires >= Date.now()

  session.setPermissionRequestHandler((contents, permission, callback, details) => {
    const types = (details as Electron.MediaAccessPermissionRequest).mediaTypes
    if (!details.isMainFrame || !contents || !trustedUrl(details.requestingUrl)) {
      callback(false)
      return
    }
    // Electron 33 把窗口捕获报告为 media，且 mediaTypes 为空。
    // 此处只放行权限检查，具体来源与用户手势由 DisplayMedia handler 校验。
    if (permission === 'media' && !types?.length) {
      callback(windowAllowed(contents))
      return
    }
    if (permission !== 'media' || !types?.length) {callback(false); return}
    if (types.length === 1 && types[0] === 'video') {
      const granted = cameraAllowed(contents)
      if (cameraGrant?.sender === contents) cameraGrant = undefined
      callback(granted)
      return
    }
    callback(types.every(type => type === 'audio') && microphones().includes(contents))
  })
  session.setPermissionCheckHandler((contents, permission, _origin, details) => {
    if (!contents || permission !== 'media' || !details.isMainFrame || details.requestingUrl !== contents.getURL()
        || !trustedUrl(contents.getURL())) return false
    if (details.mediaType === 'video') return cameraAllowed(contents)
    return details.mediaType === 'audio' && microphones().includes(contents)
  })
  ipcMain.handle('vision:arm-camera', event => {
    if (!trustedFrame(event)) return false
    cameraGrant = {sender: event.sender, expires: Date.now() + 10_000}
    return true
  })
  ipcMain.handle('vision:windows', async event => {
    if (!trustedFrame(event)) return []
    const request = ++windowRequest
    windowSelection = undefined
    screenGrant = undefined
    const sources = await desktopCapturer.getSources({
      types: ['window'], thumbnailSize: {width: 0, height: 0},
    })
    if (request !== windowRequest || !trustedFrame(event)) return []
    const choices = sources.slice(0, 100).map(({id, name}) => ({id, name}))
    windowSelection = {sender: event.sender, ids: new Set(choices.map(source => source.id)),
      expires: Date.now() + 60_000}
    return choices
  })
  ipcMain.handle('vision:select-window', async (event, id: unknown) => {
    if (!trustedFrame(event) || typeof id !== 'string' || windowSelection?.sender !== event.sender
        || windowSelection.expires < Date.now() || !windowSelection.ids.has(id)) return false
    const selection = windowSelection
    const request = ++windowRequest
    screenGrant = undefined
    const sources = await desktopCapturer.getSources({
      types: ['window'], thumbnailSize: {width: 0, height: 0},
    })
    const source = sources.find(candidate => candidate.id === id)
    if (!source || request !== windowRequest || !trustedFrame(event) || windowSelection !== selection
        || selection.expires < Date.now()) return false
    screenGrant = {sender: event.sender, source, expires: Date.now() + 10_000}
    return true
  })
  ipcMain.handle('vision:revoke', event => {
    if (!trustedFrame(event)) return
    if (draft?.source === event.sender && !draft.claimed) draft.finish('stale')
    windowRequest++
    if (cameraGrant?.sender === event.sender) cameraGrant = undefined
    if (screenGrant?.sender === event.sender) screenGrant = undefined
    if (windowSelection?.sender === event.sender) windowSelection = undefined
  })
  session.setDisplayMediaRequestHandler((request, callback) => {
    const contents = debug()
    if (!contents || request.frame !== contents.mainFrame || !trustedUrl(contents.getURL())
        || !request.userGesture || !request.videoRequested || request.audioRequested
        || !screenGrant || !windowAllowed(contents)) {
      callback({})
      return
    }
    const {source} = screenGrant
    screenGrant = undefined
    windowSelection = undefined
    callback({video: source})
  })
  return {get active(){return observation}, requestStop}
}
