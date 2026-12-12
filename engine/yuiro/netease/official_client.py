"""官方客户端适配与短生命周期归属，复用现有 NativeBackend/角色取消边界。"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from yuiro.logger import vlog

from yuiro.native.backend import NativeBackend

_lock = asyncio.Lock()
_epoch = 0
_owner: dict | None = None
_last_playlist: tuple[tuple, str, str] | None = None
_query_gate = asyncio.Lock()
_startup_gate = asyncio.Lock()


async def _ensure_ready(stamp: int, *, read_track: bool = False) -> None:
    probe = 'client_state' if read_track else 'client_ready'
    async with _startup_gate:
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧网易云请求已失效')
        if (await _call(probe)).get('source') != 'client_closed':
            return
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧网易云请求已失效')
        launch = asyncio.create_task(_call('client_launch'))
        try:
            await asyncio.shield(launch)
        except asyncio.CancelledError:
            # 等待启动投递收敛，再放行下一次预检。
            await asyncio.gather(launch, return_exceptions=True)
            raise
        last_error = '主页面尚未就绪'
        try:
            async with asyncio.timeout(12):
                while stamp == _epoch:
                    try:
                        if (await _call(probe)).get('source') != 'client_closed':
                            return
                    except RuntimeError as exc:
                        last_error = str(exc)
                    await asyncio.sleep(.3)
        except TimeoutError:
            raise RuntimeError(f'等待网易云客户端启动超时。最后一次检查：{last_error}') from None
        raise RuntimeError('角色已切换，旧网易云请求已失效')


async def connect() -> bool:
    """Show an existing window before CDP checks, or show it after a cold start."""
    stamp = _epoch
    window = await _call('client_foreground')
    if stamp != _epoch:
        raise RuntimeError('角色已切换，旧网易云请求已失效')
    await _ensure_ready(stamp, read_track=True)
    if stamp != _epoch:
        raise RuntimeError('角色已切换，旧网易云请求已失效')
    if not window.get('foreground'):
        window = await _call('client_foreground')
    return bool(window.get('foreground'))


async def library() -> dict:
    stamp = _epoch
    async with _query_gate:
        await _ensure_ready(stamp)
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧歌单请求已失效')
        return await _call('client_playlists')


async def search(keyword: str, identity: tuple, limit: int = 6, *, daily: bool = False) -> dict:
    stamp = _epoch
    if not identity[0] or not identity[2]:
        raise RuntimeError('当前角色会话未就绪，未搜索')
    async with _query_gate:
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧搜索未执行')
        await _ensure_ready(stamp)
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧搜索未执行')
        result = await _call('client_recommend', limit=limit) if daily else await _call('client_search', keyword=keyword, limit=limit)
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧搜索结果已丢弃')
    return result


async def control_text(text: str, identity: tuple) -> str | None:
    """仅明确的短控制句走已有归属；不触碰用户自己播放的曲目。"""
    action = {
        '暂停': 'pause', '暂停播放': 'pause', '停止播放': 'pause', '别放了': 'pause',
        '继续播放': 'resume', '继续放': 'resume', '接着放': 'resume',
        '下一首': 'unsupported', '上一首': 'unsupported', '随机播放': 'unsupported',
    }.get(text.strip().rstrip('。！!'))
    if action is None:
        return None
    if action == 'unsupported':
        return '当前网易云桥接仅支持指定歌曲、暂停和继续；请在官方客户端进行切歌或随机播放。'
    if not _owner or not _same(identity, _owner['playback_id']):
        return '当前角色没有可控制的网易云播放记录，未控制其他播放器。'
    try:
        state = await control(identity, _owner['playback_id'], action)
    except RuntimeError as exc:
        return str(exc)
    if not state:
        return '网易云曲目已由你更换，已解除桌宠归属，未控制新曲目。'
    expected = 'paused' if action == 'pause' else 'playing'
    if state.get('status') != expected:
        return '网易云客户端尚未确认目标播放状态，请查看客户端；未切换其他播放器。'
    return '网易云客户端已暂停（不支持 Stop）。' if action == 'pause' else '网易云客户端已继续播放。'


_CONTEXT_COMMANDS = {
    '暂停': 'pause', '暂停播放': 'pause', '停止播放': 'pause', '别放了': 'pause',
    '继续播放': 'resume', '继续放': 'resume', '接着放': 'resume',
    '继续刚才那个歌单': 'resume_playlist', '继续刚才的歌单': 'resume_playlist',
    '把这首加入收藏': 'like', '喜欢这首': 'like', '收藏这首': 'like',
    '取消喜欢这首': 'unlike', '取消收藏这首': 'unlike',
    '把这个歌单改成随机循环': 'shuffle_loop', '这个歌单随机循环': 'shuffle_loop', '随机循环': 'shuffle_loop',
    '把这个歌单改成列表循环': 'queue_loop', '这个歌单列表循环': 'queue_loop', '列表循环': 'queue_loop',
}


async def context_command(text: str, identity: tuple) -> dict | None:
    """Resolve an explicit music command against current native ownership."""
    command = text.strip().rstrip('。！!')
    if command.startswith('请'):
        command = command[1:].strip()
    action = _CONTEXT_COMMANDS.get(command)
    if action is None:
        return None
    owner = _owner
    if not owner or not _same(identity, owner['playback_id']):
        return {'note': '找不到当前角色可控制的播放。请从网易云歌单或候选中点选。', 'recovery': 'library'}
    if action == 'resume_playlist' and not owner.get('playlist_id') and _last_playlist:
        previous_identity, entry, actual = _last_playlist
        if identity == previous_identity:
            try:
                state = await play_playlist(entry, identity, expected_id=actual,
                                            after_playback_id=owner['playback_id'])
            except RuntimeError as exc:
                return music_error(exc)
            return music_receipt(state, action)
    if action in ('resume_playlist', 'shuffle_loop', 'queue_loop') and not owner.get('playlist_id'):
        return {'note': '当前播放的是单曲。请先从账号歌单选择要继续或循环的歌单。', 'recovery': 'library'}
    try:
        state = await control(identity, owner['playback_id'], 'resume' if action == 'resume_playlist' else action)
    except RuntimeError as exc:
        return music_error(exc)
    return music_receipt(state, action)


def music_receipt(state: dict | None, action: str) -> dict:
    if state is None:
        return {'state': None, 'note': '原播放队列已结束或已更换。请选择要播放的歌单。', 'recovery': 'library'}
    if action in ('pause', 'resume', 'resume_playlist'):
        expected = 'paused' if action == 'pause' else 'playing'
        if state['status'] != expected:
            return {'state': state, 'note': '网易云尚未确认目标播放状态。', 'recovery': 'connect'}
    if action in ('like', 'unlike'):
        if state.get('liked') is not (action == 'like'):
            return {'state': state, 'note': '网易云尚未确认收藏状态。', 'recovery': 'connect'}
        return {'state': state, 'note': '已喜欢这首歌' if action == 'like' else '已取消喜欢'}
    return {'state': state}


def music_error(exc: Exception) -> dict:
    note = str(exc) or '网易云操作未确认，请查看客户端。'
    library = any(term in note for term in ('归属已失效', '未确认收藏结果', '试听', '权益', '从账号歌单启动'))
    return {'note': note, 'recovery': 'library' if library else 'connect', 'preserve_state': True}


async def _call(action: str, **args) -> dict:
    result = await NativeBackend(txn_enabled=False).call(
        'media_control', {'action': action, 'target': 'cloudmusic.exe', **args})
    # 固定字段的诊断记录；不记录完整客户端状态、账号、URL 或凭证。
    vlog('media', f'[client-bridge] action={action} status={result.status}')
    if result.status != 'ok':
        raise RuntimeError(result.stdout)
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {}


async def _read() -> dict:
    track = await _call('client_state')
    if track.get('source') == 'client_closed':
        return track
    smtc = await _call('now_playing')
    vlog('media', f"[client-bridge] current_id={track.get('song_id')} status={smtc.get('status')} name_match={smtc.get('title') == track.get('name')}")
    if smtc.get('title') != track.get('name') or smtc.get('status') not in ('Playing', 'Paused'):
        raise RuntimeError('网易云当前曲目或播放状态未同步，未控制其他曲目')
    return {**track, 'status': smtc['status'].lower(), 'can_stop': False}


def invalidate() -> None:
    global _epoch, _last_playlist
    _epoch += 1
    _last_playlist = None


def _same(identity: tuple, playback_id: str) -> bool:
    return bool(_owner and _owner['identity'] == identity and _owner['playback_id'] == playback_id
                and _owner['epoch'] == _epoch)


def _view(state: dict) -> dict:
    return {**{k: state.get(k) for k in ('song_id', 'name', 'artist', 'status', 'liked', 'mode', 'playlist_name')},
            'playlist_id': _owner.get('playlist_id'),
            'backend': 'netease_client', 'playback_id': _owner['playback_id'], 'can_stop': False}


def _owns_track(state: dict) -> bool:
    if not _owner or not state.get('song_id'):
        return False
    if _owner.get('playlist_id'):
        return (state.get('playlist_id') == _owner['playlist_id']
                and state.get('queue_key') == _owner['queue_key'])
    return state['song_id'] == _owner['song_id']


async def _pause_owned() -> None:
    if not _owner:
        return
    current = await _read()
    if not _owns_track(current):
        return  # 用户已另选歌曲；不把他的歌曲当作桌宠所有物。
    if current['status'] == 'playing':
        await _call('pause', expected_title=current['name'])
        final = await _read()
        if _owns_track(final) and final['status'] != 'paused':
            raise RuntimeError('旧角色的网易云歌曲尚未确认暂停，暂不切换角色')


async def release() -> None:
    global _owner
    async with _lock:
        await _pause_owned()
        _owner = None


async def play_playlist(playlist_id: str, identity: tuple, *, expected_id: str = '',
                        after_playback_id: str = '') -> dict:
    """Delegate progression to the verified native queue, including at track boundaries."""
    global _owner, _last_playlist
    stamp = _epoch
    async with _lock:
        await _ensure_ready(stamp, read_track=True)
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧歌单请求已失效')
        before = await _call('client_state')
        if after_playback_id and (not _same(identity, after_playback_id) or not _owns_track(before)):
            raise RuntimeError('播放归属已失效，请重新选择歌单')
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧歌单请求已失效')
        async def confirm() -> dict:
            options = {'expected_id': expected_id} if expected_id else {}
            actual = (await _call('client_play_playlist', playlist_id=playlist_id, **options)).get('playlist_id')
            async with asyncio.timeout(8):
                while actual:
                    try:
                        track = await _read()
                    except RuntimeError:
                        await asyncio.sleep(.25)
                        continue
                    version = track.get('queue_version')
                    if (track.get('playlist_id') == actual and track.get('song_id') and track.get('queue_key')
                            and type(version) is int and track['status'] == 'playing'
                            and (before.get('playlist_id') != actual or before.get('queue_version') != version)):
                        return track
                    await asyncio.sleep(.25)
            raise RuntimeError('网易云未返回歌单 ID')

        def own(track: dict) -> None:
            global _owner
            _owner = {'identity': identity, 'epoch': stamp, 'playlist_id': track['playlist_id'],
                      'queue_key': track['queue_key'], 'song_id': track['song_id'],
                      'playback_id': uuid.uuid4().hex}

        pending = asyncio.create_task(confirm())
        try:
            track = await asyncio.shield(pending)
        except asyncio.CancelledError:
            result = (await asyncio.gather(pending, return_exceptions=True))[0]
            if isinstance(result, dict):
                own(result)
                await _pause_owned()
                _owner = None
            raise
        except TimeoutError:
            raise RuntimeError('已向网易云请求播放歌单，但未确认新队列') from None
        own(track)
        if stamp != _epoch:
            await _pause_owned()
            _owner = None
            raise RuntimeError('角色已切换，歌单已收敛')
        _last_playlist = (identity, playlist_id, track['playlist_id'])
        return _view(track)


async def play(song_id: str, identity: tuple) -> dict:
    global _owner
    if not re.fullmatch(r'[1-9][0-9]{0,19}', song_id):
        raise ValueError('官方客户端需要明确的数字歌曲 ID，不进行模糊搜索或版本替换')
    stamp = _epoch
    async with _lock:
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧选歌请求已失效')
        await _ensure_ready(stamp, read_track=True)
        if stamp != _epoch:
            raise RuntimeError('角色已切换，旧选歌请求已失效')
        previous = _owner
        issued = False
        dispatch = asyncio.create_task(_call('open_song', song_id=song_id))
        try:
            try:
                await asyncio.shield(dispatch)
            except asyncio.CancelledError:
                # OS 投递线程不能硬取消，先收敛其回执，再清理可能已起播的本曲。
                await dispatch
                issued = True
                raise
            issued = True
            _owner = {'identity': identity, 'epoch': stamp, 'song_id': song_id,
                      'playback_id': uuid.uuid4().hex}
            async with asyncio.timeout(10):
                while True:
                    if stamp != _epoch:
                        raise RuntimeError('角色已切换，旧播放结果已失效')
                    try:
                        current = await _read()
                    except RuntimeError:
                        await asyncio.sleep(.15)
                        continue
                    if current.get('song_id') == song_id:
                        if current.get('preview'):
                            raise RuntimeError('官方客户端返回试听状态，未报告完整原版播放成功')
                        if current['status'] == 'playing':
                            return _view(current)
                        if current['status'] == 'paused':
                            # 冷启动可能只完成定位。仅在独立 ID 已一致时启动同一首歌。
                            await _call('play', expected_title=current['name'])
                    await asyncio.sleep(.15)
        except BaseException:
            if issued:
                _owner = {'identity': identity, 'epoch': stamp, 'song_id': song_id,
                          'playback_id': uuid.uuid4().hex}
                try:
                    await _pause_owned()
                except Exception:
                    # 保留未收敛归属；角色 quiesce 会再核对，不能带着未知播放切换。
                    pass
                else:
                    _owner = None
            else:
                _owner = previous
            raise


async def control(identity: tuple, playback_id: str, action: str) -> dict | None:
    global _owner
    if action not in ('state', 'pause', 'resume', 'like', 'unlike', 'shuffle_loop', 'queue_loop'):
        raise ValueError('官方客户端仅提供暂停/继续；不将 Stop 静默映射为暂停')
    async with _lock:
        if not _same(identity, playback_id):
            raise RuntimeError('播放归属已失效，未控制任何播放器')
        current = await _read()
        if not _owns_track(current):
            _owner = None
            return None
        if not _same(identity, playback_id):
            raise RuntimeError('角色已切换，旧控制请求已失效')
        _owner['song_id'] = current['song_id']
        if ((action == 'pause' and current['status'] == 'paused')
                or (action == 'resume' and current['status'] == 'playing')):
            return _view(current)
        if action in ('shuffle_loop', 'queue_loop'):
            if not _owner.get('playlist_id'):
                raise RuntimeError('请先从账号歌单启动客户端队列')
            pending = asyncio.create_task(_call(
                'client_queue_mode', song_id=current['song_id'], playlist_id=_owner['playlist_id'],
                queue_key=_owner['queue_key'], mode='playRandom' if action == 'shuffle_loop' else 'playCycle'))
            try:
                mode = await asyncio.shield(pending)
            except asyncio.CancelledError:
                result = (await asyncio.gather(pending, return_exceptions=True))[0]
                if isinstance(result, dict):
                    _owner['queue_key'] = result['queue_key']
                raise
            _owner['queue_key'] = mode['queue_key']
            current = await _read()
        elif action in ('like', 'unlike'):
            pending = asyncio.create_task(_call('client_favorite', song_id=_owner['song_id'], desired=action == 'like'))
            try:
                await asyncio.shield(pending)
            except asyncio.CancelledError:
                await pending  # 收藏写入不可撤销取消；先完成读回，角色 release 随后收敛。
                raise
            current = await _read()
            if current.get('song_id') != _owner['song_id']:
                if not _owns_track(current):
                    _owner = None
                raise RuntimeError('歌曲已变化，未确认收藏结果')
        elif action != 'state':
            await _call('pause' if action == 'pause' else 'play', expected_title=current['name'])
            current = await _read()
        if not _same(identity, playback_id):
            raise RuntimeError('角色已切换，旧控制结果已失效')
        if not _owns_track(current):
            _owner = None
            return None
        return _view(current)


async def favorite_owned(song_id: str, desired: bool, identity: tuple) -> dict:
    if type(desired) is not bool:
        raise ValueError('需要明确的喜欢或取消喜欢目标状态')
    if not song_id and _owner:
        song_id = _owner['song_id']
    if not _owner or _owner['song_id'] != song_id or not _same(identity,_owner['playback_id']):
        raise RuntimeError('当前角色没有此歌曲的有效播放归属，未修改收藏')
    result = await control(identity,_owner['playback_id'],'like' if desired else 'unlike')
    if not result:
        raise RuntimeError('歌曲已由用户更换，未修改新曲目')
    return result
