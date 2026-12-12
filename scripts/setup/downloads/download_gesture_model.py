"""下载可选手势模型，校验后才供本机推理加载。"""
import hashlib
import urllib.request

from yuiro.vision_face import model_dir
from yuiro.vision_gesture import MODEL_NAME, MODEL_SHA256, MODEL_SIZE

URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"
)


def main():
    target = model_dir() / MODEL_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    if (target.is_file() and target.stat().st_size == MODEL_SIZE
            and hashlib.sha256(target.read_bytes()).hexdigest() == MODEL_SHA256):
        print(f"已校验 {MODEL_NAME}")
        return
    with urllib.request.urlopen(URL, timeout=25) as response:
        data = response.read(MODEL_SIZE + 1)
    if len(data) != MODEL_SIZE or hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise SystemExit("手势模型大小或校验和不匹配")
    temporary = target.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.replace(target)
    print(f"已校验并保存 {MODEL_NAME}")


if __name__ == "__main__":
    main()
