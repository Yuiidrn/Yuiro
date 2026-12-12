"""下载可选嘴部测量模型，校验后才供本机推理加载。"""
import hashlib
import urllib.request

from yuiro.vision_face import model_dir
from yuiro.vision_speaker import MODEL_NAME

URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
SIZE = 3758596
SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"


def main():
    target = model_dir() / MODEL_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    if (target.is_file() and target.stat().st_size == SIZE
            and hashlib.sha256(target.read_bytes()).hexdigest() == SHA256):
        print(f"已校验 {MODEL_NAME}")
        return
    with urllib.request.urlopen(URL, timeout=90) as response:
        data = response.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("嘴部测量模型大小或校验和不匹配")
    temporary = target.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.replace(target)
    print(f"已校验并保存 {MODEL_NAME}")


if __name__ == "__main__":
    main()
