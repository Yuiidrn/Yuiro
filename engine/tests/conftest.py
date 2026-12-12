"""跨模块集成测试共享的运行态隔离。"""

import pytest
from starlette.datastructures import State


@pytest.fixture
def isolated_app_state(monkeypatch) -> State:
    """仅替换本用例的组件绑定，保留会话等运行对象的原始引用。

    Starlette 把动态属性存到 _state，pytest 9.2 逐项撤销 setattr 会误删旧值。
    整体替换后即使中途多次切换同一租约，退出用例时也只还原一次。
    """
    from yuiro.main import app

    state = State(app.state._state.copy())
    monkeypatch.setattr(app, "state", state)
    return state
