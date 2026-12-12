"""Windows 客户端窄适配：固定 UI 操作与白名单状态，不开放任意 CDP/JS 接口。"""
from __future__ import annotations

import asyncio
import ctypes
import json
import os
import socket
import struct
import subprocess
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import httpx
import websockets

from . import ops

PORT = 9223
_search_lock = asyncio.Lock()


class _MissingListener(RuntimeError):
    pass


async def _client_socket() -> str | None:
    try:
        await asyncio.to_thread(_verified_listener)
    except _MissingListener:
        if not await asyncio.to_thread(_running):
            return None
        raise RuntimeError(
            '网易云已打开，但未启用 Yuiro 的本机连接。请从系统托盘彻底退出网易云，'
            '然后在 Yuiro 重试搜歌、日推或点播，由 Yuiro 重新打开客户端。'
        ) from None
    async with httpx.AsyncClient(trust_env=False, timeout=2) as h:
        response = await h.get(f'http://127.0.0.1:{PORT}/json')
        response.raise_for_status()
        targets = [p for p in response.json() if p.get('url') == 'orpheus://orpheus/pub/app.html' and p.get('type') == 'page']
    if len(targets) != 1:
        raise RuntimeError('网易云主页面尚未就绪或不唯一，请稍后重试')
    return _checked_socket(targets[0]['webSocketDebuggerUrl'])


async def readiness() -> dict:
    # 搜索只依赖主页面。播放、收藏另行读取并核对当前歌曲。
    return {'source': 'client_ready' if await _client_socket() else 'client_closed'}


@asynccontextmanager
async def _connection(url: str | None = None):
    if url is None:
        url = await _client_socket()
    if url is None:
        raise RuntimeError('网易云客户端已退出，请重试')
    async with websockets.connect(url, open_timeout=2, max_size=131072) as ws:
        yield ws


async def _rpc(ws, method: str, params: dict, request_id: int = 1) -> dict:
    await ws.send(json.dumps({'id':request_id, 'method':method, 'params':params}))
    async with asyncio.timeout(5):
        while True:
            message = json.loads(await ws.recv())
            if message.get('id') != request_id:
                continue
            if message.get('error') or message.get('result', {}).get('exceptionDetails'):
                raise RuntimeError('当前网易云版本的界面操作不兼容，未回退其他服务')
            return message.get('result', {})


async def search(keyword: str, limit: int = 8) -> dict:
    """通过客户端原生搜索框触发 UI；只读搜索结果，不调用开放平台。"""
    if not keyword.strip() or len(keyword) > 100 or any(ord(ch)<32 for ch in keyword):
        raise ValueError('搜索词需为 1–100 个可显示字符')
    async with _search_lock, _connection() as ws:
        focus = """(()=>{const a=[...document.querySelectorAll('input[type=search]')].filter(e=>e.closest('.searchbox')&&e.getBoundingClientRect().width>0);if(a.length!==1)return false;a[0].focus();a[0].select();return document.activeElement===a[0]})()"""
        deadline = time.monotonic() + 3
        while True:
            reply = await _rpc(ws, 'Runtime.evaluate', {'expression': focus, 'returnByValue': True})
            if reply.get('result', {}).get('value') is True:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError('未找到可用的网易云搜索框，请打开客户端主界面后重试')
            await asyncio.sleep(.2)
        await _rpc(ws, 'Input.insertText', {'text':keyword}, 2)
        await asyncio.sleep(.25)
        await _rpc(ws, 'Input.dispatchKeyEvent', {'type':'keyDown','key':'Enter','code':'Enter','windowsVirtualKeyCode':13,'nativeVirtualKeyCode':13,'text':'\r'}, 3)
        await _rpc(ws, 'Input.dispatchKeyEvent', {'type':'keyUp','key':'Enter','code':'Enter','windowsVirtualKeyCode':13}, 4)
        previous = None
        deadline = time.monotonic()+12
        while time.monotonic()<deadline:
            result = await _rpc(ws, 'Runtime.evaluate', {'expression':_SEARCH_ROWS,'returnByValue':True}, 5)
            data = result.get('result', {}).get('value') or {}
            if data.get('keyword') == keyword and data.get('items'):
                signature = json.dumps(data['items'], sort_keys=True)
                if signature == previous:
                    return {'status':'ok','source':'netease_client_ui','keyword':keyword,
                            'items':data['items'][:max(1,min(6,limit))]}
                previous = signature
            else:
                previous = None
            await asyncio.sleep(.3)
        raise RuntimeError('客户端未返回可核验的本次单曲结果，未使用 CLI/API 回退')


_SEARCH_ROWS = r"""(()=>{
const logs=[...document.querySelectorAll('[data-log]')];
const read=e=>{try{return JSON.parse(e.getAttribute('data-log')||'{}')}catch{return {}}};
const page=logs.find(e=>read(e).oid==='page_pc_search_result');
if(!page)return {keyword:'',items:[]};
const items=[],seen=new Set();
for(const e of page.querySelectorAll('[data-log]')){
 const d=read(e),p=d.params||{};
 if(d.oid!=='cell_pc_common_songcard'||p.s_ctype!=='song'||!(/^[1-9]\d{0,19}$/).test(String(p.s_cid)))continue;
 const name=e.querySelector('.cmd-metacard-content .header')?.textContent?.trim();
 const artist=e.querySelector('.cmd-metacard-content .artist')?.textContent?.trim();
 if(!name||!artist||seen.has(String(p.s_cid)))continue;
 seen.add(String(p.s_cid));items.push({song_id:String(p.s_cid),name:name.slice(0,200),artist:artist.slice(0,200),source:'netease_client_ui'});
 if(items.length>=6)break;
}
return {keyword:String(read(page).params?.s_cid||''),items};})()"""

# 只检查当前客户端的已加载模块，不执行下载的第三方代码。版本变更无法识别即失败。
_CURRENT = r"""(()=>{
if(typeof webpackJsonp==='undefined')throw Error('Unsupported client');
if(!window.__yuiroMusicRequire)webpackJsonp.push([[987662],{987662:function(m,e,r){window.__yuiroMusicRequire=r}},[[987662]]]);
const r=window.__yuiroMusicRequire;
for(const m of Object.values(r.c||{}))for(const v of Object.values(m.exports||{})){
 if(!v||typeof v.getStore!=='function')continue;
 const s=v.getStore(),p=s&&s.playing;if(!p||!('curPlaying' in p))continue;
 const t=p.curPlaying&&p.curPlaying.track||{};
 const queue=s.playingList?.curPlayingList;
 let key=null;
 if(Array.isArray(queue)&&queue.length&&queue.length<=20000){
  const ids=[...new Set(queue.map(x=>String(x.resourceId??'')))];
  if(ids.every(id=>/^[1-9]\d{0,19}$/.test(id))){
   let hash=2166136261;for(const ch of ids.sort().join(','))hash=Math.imul(hash^ch.charCodeAt(0),16777619);
   key=ids.length+':'+(hash>>>0);
  }
 }
 return {song_id:String(p.curPlaying&&p.curPlaying.resourceId||''),name:String(t.name||p.resourceName||''),
 playlist_id:p.curPlaying?.fromInfo?.originalScene==='playlist'?String(p.curPlaying.fromInfo.sourceData?.id||''):'',
 playlist_name:p.curPlaying?.fromInfo?.originalScene==='playlist'?String(p.curPlaying.fromInfo.sourceData?.name||'').slice(0,150):'',
 queue_version:s.playingList?.updateNumber??null,queue_key:key,mode:String(p.playingMode||''),
 artist:(t.ar||t.artists||[]).map(a=>a.name||'').join(' / '),duration:Number(p.resourceDuration||0),
 preview:!!(p.freeTrialInfo||p.resourceIsTryType),liked:(()=>{const a=[...document.querySelectorAll('[aria-label=like_number],[aria-label=likenumber_red]')].filter(e=>e.getClientRects().length);if(a.length!==1)return null;return a[0].getAttribute('aria-label')==='likenumber_red'})(),source:'client_store'};
}throw Error('Unsupported current track state');})()"""


def _verified_listener() -> None:
    """确认端口仅绑定回环且属于已注册的官方 exe，拒绝端口被其他应用占用。"""
    if os.name != 'nt':
        raise RuntimeError('官方客户端桥接仅支持 Windows')
    # wintypes 在非 Windows 上 import 即报错，故只能在确认平台后延迟导入
    from ctypes import wintypes

    class Row(ctypes.Structure):
        _fields_ = [(key, wintypes.DWORD) for key in ('state', 'address', 'port', 'remote_address', 'remote_port', 'pid')]
    size = wintypes.DWORD()
    get_table = ctypes.windll.iphlpapi.GetExtendedTcpTable
    get_table.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                         wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    if get_table(None, ctypes.byref(size), False, 2, 3, 0) not in (0, 122):
        raise RuntimeError('无法核验本机网易云连接，未执行')
    buffer = ctypes.create_string_buffer(size.value)
    if get_table(buffer, ctypes.byref(size), False, 2, 3, 0) != 0:
        raise RuntimeError('无法核验本机网易云连接，未执行')
    count = wintypes.DWORD.from_buffer(buffer).value
    rows = (Row * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD))
    matches = [row for row in rows if socket.ntohs(row.port & 65535) == PORT]
    if not matches:
        raise _MissingListener('网易云本机端口尚未监听')
    if len(matches) != 1 or socket.inet_ntoa(struct.pack('<I', matches[0].address)) != '127.0.0.1':
        raise RuntimeError('端口 9223 的监听地址无法核验，已拒绝连接')
    expected = os.path.normcase(os.path.realpath(ops._netease_executable()))
    if _process_path(matches[0].pid) != expected:
        raise RuntimeError('端口 9223 被其他进程占用，已拒绝连接')


def _process_path(pid: int) -> str:
    from ctypes import wintypes

    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    path, capacity = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
    try:
        if not handle or not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(capacity)):
            raise RuntimeError('无法确认本机连接所属进程，未执行')
    finally:
        if handle:
            kernel.CloseHandle(handle)
    return os.path.normcase(os.path.realpath(path.value))


def foreground() -> dict:
    """Restore and verify the existing official main window, including from the tray."""
    if os.name != 'nt':
        raise RuntimeError('网易云桌面窗口仅支持 Windows')
    from ctypes import wintypes

    expected = os.path.normcase(os.path.realpath(ops._netease_executable()))
    user = ctypes.windll.user32
    user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowExW.restype = wintypes.HWND
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = None
    while hwnd := user.FindWindowExW(None, hwnd, 'OrpheusBrowserHost', None):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            actual = _process_path(pid.value)
        except RuntimeError:
            continue
        if actual != expected:
            continue
        if user.IsIconic(hwnd) or not user.IsWindowVisible(hwnd):
            user.ShowWindow(hwnd, ops._SW_RESTORE)
        if user.GetForegroundWindow() != hwnd:
            message = wintypes.MSG()
            user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
            previous = user.GetForegroundWindow()
            thread = user.GetWindowThreadProcessId(previous, None) if previous else 0
            current = ctypes.windll.kernel32.GetCurrentThreadId()
            attached = thread and thread != current and user.AttachThreadInput(current, thread, True)
            try:
                if attached:
                    user.BringWindowToTop(hwnd)
                user.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    user.AttachThreadInput(current, thread, False)
        return {'window_found': True, 'foreground': user.GetForegroundWindow() == hwnd}
    return {'window_found': False, 'foreground': False}


def _checked_socket(url: str) -> str:
    u = urlparse(url)
    if (u.scheme != 'ws' or u.hostname != '127.0.0.1' or u.port != PORT
            or not u.path.startswith('/devtools/page/') or u.username or u.password or u.query or u.fragment):
        raise RuntimeError('拒绝非本机网易云状态连接')
    return url


async def state() -> dict:
    url = await _client_socket()
    if url is None:
        return {'source':'client_closed', 'song_id':'', 'name':'', 'status':'closed'}
    async with _connection(url) as ws:
        await ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate',
                                 'params': {'expression': _CURRENT, 'returnByValue': True}}))
        async with asyncio.timeout(3):
            while True:
                reply = json.loads(await ws.recv())
                if reply.get('id') == 1:
                    break
    result = reply.get('result') or {}
    if reply.get('error') or result.get('exceptionDetails'):
        raise RuntimeError('当前网易云版本的歌曲状态不兼容，未执行播放')
    value = result.get('result', {}).get('value')
    if not isinstance(value, dict) or value.get('source') != 'client_store':
        raise RuntimeError('无法核验网易云当前歌曲，未执行播放')
    return value


def _running() -> bool:
    p = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq cloudmusic.exe', '/FO', 'CSV', '/NH'],
                       capture_output=True, encoding='utf-8', errors='replace', timeout=5,
                       creationflags=ops._CREATE_NO_WINDOW)
    if p.returncode:
        raise RuntimeError('无法确认网易云是否退出，未启动另一个播放器')
    return 'cloudmusic.exe' in p.stdout.casefold()


def launch_if_closed() -> None:
    """只有用户显式选择官方客户端时调用；已有进程不重启、不接管。"""
    if _running():
        raise RuntimeError('请先退出网易云，再选择“网易云客户端”连接；不会自动重启正在使用的客户端。')
    executable = ops._netease_executable()
    process = subprocess.Popen([executable, '--remote-debugging-address=127.0.0.1',
                      f'--remote-debugging-port={PORT}'], cwd=os.path.dirname(executable),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(.3)
    if process.poll() is not None and not _running():
        raise RuntimeError(f'网易云启动后退出（code={process.returncode}），未开始播放')


async def favorite(song_id: str, desired: bool | None = None) -> dict:
    """仅操作当前 ID；目标状态幂等，最多点击一次。超时未知不得重试 toggle。"""
    if not __import__('re').fullmatch(r'[1-9][0-9]{0,19}', song_id):
        raise ValueError('需要明确的数字歌曲 ID')
    if desired is not None and type(desired) is not bool:
        raise ValueError('喜欢状态必须是布尔值')
    async with _search_lock:
        current = await state()
        if current.get('song_id') != song_id or type(current.get('liked')) is not bool:
            raise RuntimeError('当前歌曲 ID 或喜欢状态无法核验，未修改收藏')
        if desired is None or current['liked'] == desired:
            return current
        # ID 和图标在同一个 JS 回合再次核验，避免两次 RPC 间人工切歌。
        expression = "(()=>{const t=" + _CURRENT + ";if(t.song_id!==" + json.dumps(song_id) + ")throw Error('changed track');const a=[...document.querySelectorAll('[aria-label=like_number],[aria-label=likenumber_red]')].filter(e=>e.getClientRects().length);if(a.length!==1||!a[0].closest('button'))throw Error('unknown like');const desired=" + json.dumps(desired) + ";if(t.liked!==desired)a[0].click();return true})()"
        async with _connection() as ws:
            await _rpc(ws, 'Runtime.evaluate', {'expression':expression,'returnByValue':True})
        deadline = time.monotonic() + 60
        stable = 0
        while time.monotonic() < deadline:
            await asyncio.sleep(.5)
            try:
                current = await state()
            except (OSError, websockets.exceptions.ConnectionClosed):
                continue  # 只重读，不重复写入。
            if current.get('song_id') != song_id:
                raise RuntimeError('歌曲已变化，收藏结果未确认；未操作新歌曲')
            stable = stable + 1 if current.get('liked') is desired else 0
            if stable >= 2:
                return current
        raise RuntimeError('喜欢状态写入未确认；未重复点击或回退 API，请在客户端核对')


_OPEN_DAILY = r"""(()=>{
const cards=[...document.querySelectorAll('[id="dailyRecommendCard"][data-log]')];
const titles=cards.flatMap(card=>{
 let data;
 try{data=JSON.parse(card.getAttribute('data-log'))}catch{return []}
 if(data?.oid!=='cell_pc_daily_recommend_mix'||data.params?.s_cid!=='dailyRecommend'
    ||data.params?.s_ctype!=='dailySong')return [];
 return [...card.querySelectorAll('.title')].filter(title=>title.getClientRects().length);
});
if(titles.length!==1)return false;
titles[0].click();
return true;})()"""

_DAILY_ROWS = r"""(()=>{
const read=e=>{try{return JSON.parse(e.getAttribute('data-log')||'{}')}catch{return {}}};
const page=[...document.querySelectorAll('[data-log]')].find(e=>read(e).oid==='page_pc_daily_recommend');
if(!page)return [];
const items=[],seen=new Set();
for(const e of page.querySelectorAll('[data-log]')){
 const d=read(e),p=d.params||{},id=String(p.s_cid||'');
 if(d.oid!=='cell_pc_songlist_song'||p.s_ctype!=='song'||!(/^[1-9]\d{0,19}$/).test(id)||seen.has(id))continue;
 const name=e.querySelector('.td-title .title')?.getAttribute('title');
 const artist=e.querySelector('[data-testid=tid_tracktitlecell_artist]')?.textContent?.trim();
 if(!name||!artist)continue;seen.add(id);items.push({song_id:id,name:name.slice(0,200),artist:artist.slice(0,200),source:'netease_client_daily'});
}return items.slice(0,40)})()"""

async def recommend(limit: int = 6) -> dict:
    """打开官方日推详情，读取已加载候选后随机抽样；不启动播放/随机模式。"""
    async with _search_lock:
        async with _connection() as ws:
            await _rpc(ws,'Runtime.evaluate',{'expression':"(()=>{const e=document.querySelector('#left_nav_recommend');if(!e)throw Error('missing recommend');e.click();return true})()",'returnByValue':True})
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            async with _connection() as ws:
                ready=await _rpc(ws,'Runtime.evaluate',{'expression':_OPEN_DAILY,'returnByValue':True})
            if ready.get('result',{}).get('value'):break
            await asyncio.sleep(.3)
        else:raise RuntimeError('客户端日推入口不可核验，未回退 API')
        previous=None
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            async with _connection() as ws:
                result=await _rpc(ws,'Runtime.evaluate',{'expression':_DAILY_ROWS,'returnByValue':True})
            items=result.get('result',{}).get('value')
            if items and items==previous:
                import random
                return {'status':'ok','source':'netease_client_daily','items':random.sample(items,min(len(items),max(1,min(6,limit)))),'played':False,'message':'从客户端当前加载的日推歌曲中随机抽取，点击后才播放'}
            previous=items
            await asyncio.sleep(.4)
        raise RuntimeError('客户端未返回可核验的日推单曲，未自动播放或回退 API')


_PLAYLIST_NAV = r"""(()=>{
const read=e=>{try{return JSON.parse(e.dataset.log)}catch{return {}}};
const visible=e=>e.getClientRects().length>0;
const id=v=>/^[1-9]\d{0,19}$/.test(String(v??''));
const rows=[...document.querySelectorAll('[data-log]')].filter(e=>{
 const d=read(e), p=read(e.parentElement?.closest('[data-log]'));
 return visible(e)&&d.oid==='cell_pc_common_maintab_playlist'&&d.params?.s_ctype==='list'&&id(d.params?.s_cid)&&
 ['mod_pc_maintab_create_list','mod_pc_maintab_collect_list'].includes(p.oid);
});
const group=[...document.querySelectorAll('[data-log]')].find(e=>read(e).oid==='mod_pc_maintab_create_list');
let scroll=group?.parentElement;
while(scroll&&!['auto','scroll'].includes(getComputedStyle(scroll).overflowY))scroll=scroll.parentElement;
"""


async def _scan_playlist_sidebar(ws, query: str, *, find_one: bool = False):
    """The sidebar virtualizes rows. Visit its viewport and restore the scroll position."""
    async def evaluate(body: str):
        reply = await _rpc(ws, 'Runtime.evaluate', {
            'expression': _PLAYLIST_NAV + body + '})()', 'returnByValue': True,
        })
        return reply.get('result', {}).get('value')

    origin = await evaluate('return scroll?.scrollTop??null')
    found = {}
    try:
        top = 0
        for _ in range(48):
            if origin is not None:
                await evaluate(f'if(scroll)scroll.scrollTop={top};return null')
                await asyncio.sleep(.16)
            result = await evaluate(query)
            if find_one and result:
                return True
            if not find_one:
                found.update((item['playlist_id'], item) for item in result or [])
            following = await evaluate('return scroll&&scroll.scrollTop<scroll.scrollHeight-scroll.clientHeight-2'
                                       '?Math.round(scroll.scrollTop+scroll.clientHeight*.8):null')
            if following is None or following <= top:
                break
            top = following
    finally:
        if origin is not None:
            try:
                await evaluate(f'if(scroll)scroll.scrollTop={int(origin)};return null')
            except (RuntimeError, OSError, TimeoutError, websockets.exceptions.ConnectionClosed):
                pass
    return False if find_one else list(found.values())


async def playlists() -> dict:
    """Read the account playlists currently exposed by the desktop sidebar."""
    query = """
const favorite=document.querySelector('#left_nav_myFavoriteMusic');
const items=rows.map(e=>({playlist_id:String(read(e).params.s_cid),name:e.textContent.trim().slice(0,150)}));
if(favorite&&visible(favorite))items.unshift({playlist_id:'liked',name:'我喜欢的音乐'});
return items.filter(e=>e.name);"""
    async with _search_lock, _connection() as ws:
        items = await _scan_playlist_sidebar(ws, query)
    if not items:
        raise RuntimeError('没有读取到账号歌单，请确认网易云已登录并展开歌单分组')
    return {'items': items}


async def play_playlist(playlist_id: str, expected_id: str = '') -> dict:
    import re

    if playlist_id != 'liked' and not re.fullmatch(r'[1-9][0-9]{0,19}', playlist_id):
        raise ValueError('歌单 ID 无效')
    target = json.dumps(playlist_id)
    open_page = f"""
const target={target};
const matches=target==='liked'?[document.querySelector('#left_nav_myFavoriteMusic')].filter(e=>e&&visible(e)):
 rows.filter(e=>String(read(e).params.s_cid)===target);
if(matches.length!==1)return false;
matches[0].click();return true;"""
    start = _PLAYLIST_NAV + f"""
const target={target};
const liked=document.querySelector('#page_mine_like_music');
const buttons=[...document.querySelectorAll('button[data-testid=tid_playlist_playall_btn]')].filter(e=>visible(e)&&
 (target==='liked'?liked?.contains(e):String(read(e.closest('[data-log]')).params?.s_playlistId)===target));
if(buttons.length!==1)return null;
const key=String(read(buttons[0].closest('[data-log]')).params?.s_playlistId??'');
if(!id(key)||({json.dumps(expected_id)}&&key!=={json.dumps(expected_id)}))return null;
buttons[0].click();return key;}})()"""
    async with _search_lock, _connection() as ws:
        async def value(expression: str):
            reply = await _rpc(ws, 'Runtime.evaluate', {'expression': expression, 'returnByValue': True})
            return reply.get('result', {}).get('value')

        if not await _scan_playlist_sidebar(ws, open_page, find_one=True):
            raise RuntimeError('客户端侧栏未找到该歌单，请重新同步')
        for _ in range(24):
            if actual := await value(start):
                return {'playlist_id': actual}
            await asyncio.sleep(.25)
    raise RuntimeError('歌单页面未就绪，未发起播放')


async def set_queue_mode(song_id: str, playlist_id: str, queue_key: str, mode: str) -> dict:
    if mode not in ('playRandom', 'playCycle'):
        raise ValueError('不支持此歌单播放模式')
    async with _search_lock, _connection() as ws:
        for step in range(12):
            expression = """(()=>{
const t=""" + _CURRENT + """;
const [song,playlist,key,desired,started]=""" + json.dumps([song_id, playlist_id, queue_key, mode, step > 0]) + """;
if(t.song_id!==song||t.playlist_id!==playlist||(!started&&t.queue_key!==key))return 'changed';
if(t.mode===desired)return t.queue_key?{mode:t.mode,queue_key:t.queue_key}:'waiting';
const controls=[...document.querySelectorAll('[data-log]')].filter(e=>{
 try{return e.getClientRects().length&&JSON.parse(e.dataset.log).oid==='btn_pc_playmode'}catch{return false}
}).map(e=>e.querySelector('button')).filter(Boolean);
if(controls.length!==1)return 'missing';
controls[0].click();return 'clicked';})()"""
            reply = await _rpc(ws, 'Runtime.evaluate', {'expression': expression, 'returnByValue': True})
            outcome = reply.get('result', {}).get('value')
            if isinstance(outcome, dict) and outcome.get('mode') == mode:
                return outcome
            if outcome not in ('clicked', 'waiting'):
                break
            await asyncio.sleep(.2)
    raise RuntimeError('客户端歌单或播放模式未能核验，请在网易云确认')
