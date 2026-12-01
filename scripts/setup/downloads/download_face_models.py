"""下载并校验可选的人脸模型。也可从镜像手动放入同一目录。"""
import hashlib
import sys
import urllib.error
import urllib.request

from yuiro.vision_face import MODEL_FILES, model_dir

MODELS = zip(
    MODEL_FILES,
    ("face_detection_yunet", "face_recognition_sface"),
    (232589, 9896933),
    ("8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
     "2b0e941e6f16cc048c20aee0c8e31f569118f65d702914540f7bfdc14048d78a"),
)
SOURCES = (
    "https://modelscope.cn/models/opencv/opencv_zoo/resolve/master/models",
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models",
)


def main():
    directory = model_dir()
    directory.mkdir(parents=True, exist_ok=True)
    for filename, folder, size, checksum in MODELS:
        target = directory / filename
        if target.is_file() and target.stat().st_size == size:
            if hashlib.sha256(target.read_bytes()).hexdigest() == checksum:
                print(f"已校验 {filename}")
                continue
        for source in SOURCES:
            try:
                with urllib.request.urlopen(f"{source}/{folder}/{filename}", timeout=15) as response:
                    data = response.read(size + 1)
            except (OSError, urllib.error.URLError):
                continue
            if len(data) == size and hashlib.sha256(data).hexdigest() == checksum:
                temporary = target.with_suffix(".part")
                temporary.write_bytes(data)
                temporary.replace(target)
                print(f"已校验并保存 {filename}")
                break
        else:
            sys.exit(f"下载或校验失败：{filename}")


if __name__ == "__main__":
    main()
