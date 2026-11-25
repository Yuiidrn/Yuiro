"""旧问候候选复用真实Presence策略，不新建主动语音旁路。"""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import pytest
from yuiro.presence import PresenceRuntime, AttentionPolicy

def callback(presence):
    path=Path(__file__).parents[1]/'yuiro/main.py'
    tree=ast.parse(path.read_text(encoding='utf-8'))
    node=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='_greet_push')
    scope={'app':SimpleNamespace(state=SimpleNamespace(presence=presence)),'vlog':lambda *args:None}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),scope)
    return scope['_greet_push']

@pytest.mark.asyncio
async def test_legacy_greeting_obeys_existing_cooldown_and_stays_bubble():
    frames=[]
    async def broadcast(frame):frames.append(frame)
    presence=PresenceRuntime(policy=AttentionPolicy(cooldown_s=60,suppress_if_active_s=0),broadcast=broadcast)
    greet=callback(presence)
    await greet('休息一下吧。');await greet('又来一句。')
    assert len(frames)==1
    assert frames[0]['type']=='proactive:intent' and frames[0]['channel']=='bubble'
    assert frames[0]['text']=='休息一下吧。'

@pytest.mark.asyncio
async def test_missing_presence_does_not_restore_bypass():
    await callback(None)('休息一下吧。')

@pytest.mark.asyncio
async def test_proactive_cancellation_propagates():
    class Cancelled:
        async def submit(self,*args,**kwargs):raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await callback(Cancelled())('休息一下吧。')
