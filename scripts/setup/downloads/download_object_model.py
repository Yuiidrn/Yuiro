"""下载 YOLOX 实物模型。默认安装 Nano，--model tiny 另装 Tiny，不改变运行选择。

模型与 Apache 2.0 许可见 https://github.com/Megvii-BaseDetection/YOLOX 。
"""
import argparse
import http.client
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from yuiro.vision_face import model_dir
from yuiro.vision_objects import MODELS, valid_weights

RELEASE = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0"
SOURCES = (f"https://ghfast.top/{RELEASE}", RELEASE)


def install(model: str) -> None:
    spec = MODELS[model]
    target = model_dir() / spec.filename
    if (target.is_file() and target.stat().st_size == spec.size
            and valid_weights(target.read_bytes(), model)):
        print(f"已校验 {spec.filename}")
        return
    for source in SOURCES:
        try:
            with urllib.request.urlopen(f"{source}/{spec.filename}", timeout=20) as response:
                data = response.read(spec.size + 1)
        except (OSError, http.client.HTTPException):
            continue
        if valid_weights(data, model):
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                temporary = Path(folder) / spec.filename
                temporary.write_bytes(data)
                temporary.replace(target)
            print(f"已校验并保存 {spec.filename}")
            return
    raise SystemExit(f"实物模型下载或校验失败：{spec.filename}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, default="nano", help="安装哪一款实物模型")
    install(parser.parse_args().model)


if __name__ == "__main__":
    main()
