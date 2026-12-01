import {desktopCapturer, ipcMain, type Session, type WebContents} from 'electron'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

/** 授权与选窗只接受本机调试台主框架，授权在下一次请求后消耗。 */
export function registerVisionCapture(
  session: Session,
  debug: () => WebContents | undefined,
  microphones: () => (WebContents | undefined)[],
): void {
  let cameraGrant: {sender: WebContents; expires: number} | undefined
  let screenGrant: {sender: WebContents; source: Electron.DesktopCapturerSource; expires: number} | undefined
  let windowSelection: {sender: WebContents; ids: Set<string>; expires: number} | undefined
  let windowRequest = 0
  const renderer = process.env.ELECTRON_RENDERER_URL
  const trustedUrl = (url: string) => {
    const base = url.split(/[?#]/, 1)[0]
    return ['', 'index.html', 'dev.html', 'diary.html'].some(page => base === (renderer
      ? new URL(page, renderer.endsWith('/') ? renderer : renderer + '/').href
      : pathToFileURL(join(__dirname, '../renderer', page || 'index.html')).href))
  }
  const trustedFrame = (event: Electron.IpcMainInvokeEvent) =>
    event.sender === debug() && event.senderFrame === event.sender.mainFrame
    && trustedUrl(event.sender.getURL())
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
}
