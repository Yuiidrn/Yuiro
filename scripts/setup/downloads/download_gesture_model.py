"""下载可选手势模型，校验后才供本机推理加载。"""
import hashlib
import urllib.request

from yuiro.vision_face import model_dir
from yuiro.vision_gesture import MODEL_NAME

URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"
)
SIZE = 8373440
SHA256 = "97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482"


def main():
    target = model_dir() / MODEL_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == SIZE:
        if hashlib.sha256(target.read_bytes()).hexdigest() == SHA256:
            print(f"已校验 {MODEL_NAME}")
            return
    with urllib.request.urlopen(URL, timeout=25) as response:
        data = response.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("手势模型大小或校验和不匹配")
    temporary = target.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.replace(target)
    print(f"已校验并保存 {MODEL_NAME}")


if __name__ == "__main__":
    main()
