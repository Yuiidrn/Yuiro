"""通过本机开发壳层读取启动状态，不发送聊天、不打开麦克风。"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
RENDERER_STATUS = """
(() => {
  const shell = document.querySelector('.shell-root')
  const canvas = shell?.querySelector('canvas.live2d-canvas')
  return {
    mounted: Boolean(shell),
    preload: Boolean(window.yuiro),
    engine_session: shell?.dataset.engineReady === 'true',
    model_ready: canvas?.dataset.modelReady === 'true',
    model_error: Boolean(shell?.querySelector('.debug-error')),
    page_started_ms: Math.round(performance.timeOrigin),
    character: shell?.dataset.character || null
  }
})()
"""


async def call(ws, request_id, method, params=None):
    await ws.send(json.dumps({"id": request_id, "method": method, "params": params or {}}))
    while True:
        result = json.loads(await ws.recv())
        if result.get("id") == request_id:
            if "error" in result:
                raise RuntimeError(method)
            return result["result"]


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int)
    parser.add_argument("--engine-pid", type=int)
    parser.add_argument("--shell-pid", type=int)
    parser.add_argument("--wait", type=float, default=0)
    parser.add_argument("--skip-engine", action="store_true")
    parser.add_argument("--reload-page", action="store_true")
    parser.add_argument("--screenshot", action="store_true")
    args = parser.parse_args()
    deadline = time.monotonic() + args.wait
    reload_requested = args.reload_page
    result = {
        "engine": {"launcher_pid": args.engine_pid, "healthy": False},
        "shell": {"launcher_pid": args.shell_pid, "inspection": bool(args.port)},
        "logs": [
            str(ROOT / ".env-local" / f"{name}.{stream}.log")
            for name in ("engine_start", "shell_dev")
            for stream in ("out", "err")
        ],
    }
    async with httpx.AsyncClient(timeout=2, trust_env=False) as http:
        while True:
            started = time.monotonic()
            if args.engine_pid:
                try:
                    response = await http.get("http://127.0.0.1:8200/health")
                    result["engine"]["healthy"] = response.is_success and response.json().get("status") == "ok"
                except (httpx.HTTPError, ValueError):
                    result["engine"]["healthy"] = False
            result["engine"]["health_ms"] = round((time.monotonic() - started) * 1000)
            ready = args.skip_engine or result["engine"]["healthy"]
            if args.port:
                result["renderer"] = None
                try:
                    response = await http.get(f"http://127.0.0.1:{args.port}/json/list")
                    target = next(
                        (
                            item for item in response.json()
                            if item.get("type") == "page" and item.get("title") == "Yuiro"
                        ),
                        None,
                    )
                    if target:
                        url = target["webSocketDebuggerUrl"]
                        address = urlsplit(url)
                        if address.scheme != "ws" or address.hostname != "127.0.0.1" or address.port != args.port:
                            raise ValueError("Unexpected CDP address")
                        async with asyncio.timeout(4), websockets.connect(
                            url, proxy=None, max_size=16 * 1024 * 1024,
                        ) as ws:
                            if reload_requested:
                                await call(ws, 1, "Page.reload", {"ignoreCache": True})
                                reload_requested = False
                                await asyncio.sleep(0.4)
                            value = await call(ws, 2, "Runtime.evaluate", {
                                "expression": RENDERER_STATUS, "returnByValue": True,
                            })
                            ui = value["result"].get("value")
                            result["renderer"] = ui
                            ready = bool(
                                ready and ui and ui["mounted"] and ui["preload"]
                                and ui["model_ready"] and not ui["model_error"]
                                and (args.skip_engine or ui["engine_session"])
                            )
                            if ready and args.screenshot:
                                shot = await call(ws, 3, "Page.captureScreenshot", {"format": "png"})
                                path = ROOT / ".env-local" / "run" / "renderer.png"
                                path.write_bytes(base64.b64decode(shot["data"]))
                                result["screenshot"] = str(path)
                except (httpx.HTTPError, websockets.WebSocketException, OSError, RuntimeError, ValueError, KeyError):
                    ready = False
                ready = ready and result["renderer"] is not None
            if ready or time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.4)
    result["ready"] = ready
    print(json.dumps(result, ensure_ascii=True))
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
