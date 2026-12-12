// 从仓库根用 Electron 运行。真实主进程、预加载和托盘菜单，Chromium 测试摄像头。
const {app, BrowserWindow, Tray} = require('electron')
const assert = require('node:assert/strict')
const http = require('node:http')
const path = require('node:path')
const {pathToFileURL} = require('node:url')
const {setTimeout: delay} = require('node:timers/promises')

const profile = path.resolve('.env-local/vision-tray-test')
app.setPath('userData', profile)
process.env.YUIRO_DATA_DIR = profile
app.commandLine.appendSwitch('use-fake-device-for-media-stream')
let menu
const attach = Tray.prototype.setContextMenu
Tray.prototype.setContextMenu = function (next) {
  attach.call(this, next)
  menu = next
}
async function until(read) {
  for (let i = 0; i < 150; i++) {
    const value = await read()
    if (value) return value
    await delay(80)
  }
  throw Error('等待超时 ' + read)
}
const fixture = http.createServer((_req, res) => {
  res.writeHead(200, {'Content-Type':'text/html', 'Content-Security-Policy':"default-src 'none'"})
  res.end('<!doctype html><title>Yuiro tray test</title>')
})
async function run() {
  await new Promise(resolve => fixture.listen(0, '127.0.0.1', resolve))
  const origin = 'http://127.0.0.1:' + fixture.address().port
  process.env.ELECTRON_RENDERER_URL = origin
  await import(pathToFileURL(path.resolve('shell/out/main/index.js')).href)
  const find = page => BrowserWindow.getAllWindows().find(win =>
    win.webContents.getURL().split('?')[0] === origin + page && !win.webContents.isLoading())
  const pet = await until(() => find('/'))
  await pet.webContents.executeJavaScript("window.yuiro.openDev('vision')")
  const panel = await until(() => find('/dev.html'))
  await panel.webContents.executeJavaScript(`window.yuiro.onStopVisionObservation(async id => {
    if (id !== window.captureId) return
    window.track.stop()
    await window.yuiro.visionObservationEnded(id)
  }); true`)
  const stopItem = () => menu?.items.find(item => item.label === '停止摄像头采集')
  assert.ok(!stopItem())
  let previous
  for (let i = 0; i < 2; i++) {
    assert.equal(await panel.webContents.executeJavaScript(`(async()=>{
      if (!await window.yuiro.visionArmCamera()) return false
      const stream = await navigator.mediaDevices.getUserMedia({video:true})
      window.track = stream.getVideoTracks()[0]
      window.captureId = crypto.randomUUID()
      return window.yuiro.visionObservationBegan({id:window.captureId,kind:'camera'})
    })()`, true), true)
    const item = await until(stopItem)
    assert.equal((await pet.webContents.executeJavaScript('window.yuiro.visionObservationState()')).kind, 'camera')
    if (previous) {
      previous.click()
      // 通过一次主进程往返，让已发送的停止通知先抵达调试页。
      await panel.webContents.executeJavaScript('window.yuiro.visionRevoke()')
      assert.equal(await panel.webContents.executeJavaScript('window.track.readyState'), 'live')
    }
    item.click()
    await until(async () => !stopItem() && await panel.webContents.executeJavaScript("window.track.readyState === 'ended'"))
    assert.equal(await pet.webContents.executeJavaScript('window.yuiro.visionObservationState()'), null)
    previous = item
  }
  console.log('托盘实菜单回归通过：两轮摄像头轨道停止、旧菜单隔离、空闲菜单恢复')
}
run().then(() => app.exit(0), error => { console.error(error); app.exit(1) })
