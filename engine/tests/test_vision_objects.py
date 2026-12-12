"""实物识别的输入边界、证据门槛与低频触发。测试无需模型、摄像头或用户数据。"""

import hashlib
import io
import runpy
import sys
import urllib.request
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image, UnidentifiedImageError

from yuiro import vision_objects as objects
from yuiro.vision_objects import ObjectTrack


def _jpeg(width, height):
    stream = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(stream, "JPEG")
    return stream.getvalue()


def test_frame_layout_and_guards():
    tensor = objects._input(_jpeg(320, 240))
    assert tensor.shape == (1, 3, 416, 416)
    assert tensor.dtype == np.float32 and tensor.flags.c_contiguous
    assert tensor[0, 2, 208, 208] > 250 and tensor[0, 0, 208, 208] < 3
    assert (tensor[0, :, -1, -1] == 114).all()  # 等比填充，实物不能拉伸
    with pytest.raises(ValueError, match="100 KB"):
        objects._input(b" " * 100_001)
    with pytest.raises(ValueError, match="尺寸"):
        objects._input(_jpeg(641, 480))
    with pytest.raises(UnidentifiedImageError):
        objects._input(b"not a jpeg")


def test_missing_or_corrupt_weights(monkeypatch, tmp_path):
    monkeypatch.setattr(objects, "model_dir", lambda: tmp_path)
    assert not objects.objects_ready()
    target = tmp_path / objects.MODEL_NAME
    target.write_bytes(b"bad")
    assert not objects.objects_ready()
    pytest.importorskip("onnxruntime")
    target.write_bytes(bytes(objects.MODEL_SIZE))
    with pytest.raises(ValueError, match="校验"):
        objects.ObjectDetector()


def test_unknown_model_cannot_select_an_arbitrary_path(monkeypatch):
    lookup = Mock()
    monkeypatch.setattr(objects, "model_dir", lookup)
    name = "../yolox_tiny.onnx"
    assert not objects.objects_ready(name)
    assert not objects.valid_weights(b"", name)
    with pytest.raises(ValueError, match="未知"):
        objects.ObjectDetector(name)
    lookup.assert_not_called()


@pytest.fixture
def toy_weights(monkeypatch, tmp_path):
    # 同样大小、不同摘要，便于检查安装与加载都按所选模型校验。
    monkeypatch.setattr(objects, "model_dir", lambda: tmp_path)
    for key, spec in objects.MODELS.items():
        data = key.encode()
        small = replace(spec, size=len(data), sha256=hashlib.sha256(data).hexdigest())
        monkeypatch.setitem(objects.MODELS, key, small)
    return {key: tmp_path / spec.filename for key, spec in objects.MODELS.items()}


def test_model_selection_is_local_to_each_detector(monkeypatch, toy_weights):
    ort = pytest.importorskip("onnxruntime")
    output = np.zeros((1, 3549, 85), dtype=np.float32)
    session = SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="images", shape=[1, 3, 416, 416])],
        get_outputs=lambda: [SimpleNamespace(shape=[1, 3549, 85])],
        run=Mock(return_value=[output]),
    )
    load = Mock(return_value=session)
    monkeypatch.setattr(ort, "InferenceSession", load)
    toy_weights["nano"].write_bytes(b"nano")
    assert objects.objects_ready() and not objects.objects_ready("tiny")
    nano = objects.ObjectDetector()
    toy_weights["tiny"].write_bytes(b"nano")
    with pytest.raises(ValueError, match="校验"):
        objects.ObjectDetector("tiny")
    toy_weights["tiny"].write_bytes(b"tiny")
    assert objects.objects_ready("tiny")
    tiny = objects.ObjectDetector("tiny")
    assert [call.args[0] for call in load.call_args_list] == [b"nano", b"tiny"]
    for call in load.call_args_list:
        assert call.kwargs["providers"] == ["CPUExecutionProvider"]
        assert call.args[1].intra_op_num_threads == call.args[1].inter_op_num_threads == 1

    jpeg = _jpeg(320, 240)
    output[0, 0, [4, 72]] = [.65, 1]
    assert tiny.detect(jpeg) is None
    assert nano.detect(jpeg) == "phone"
    output[0, 0, 4] = .71
    assert tiny.detect(jpeg) == "phone"
    output[0, 0, [4, 72, 78]] = [.42, 0, 1]
    assert tiny.detect(jpeg) == nano.detect(jpeg) == "book"
    output[0, 1, [4, 72]] = [.38, 1]
    assert tiny.detect(jpeg) is None
    assert session.run.call_count == 6


def test_download_is_verified_and_never_replaces_another_model(monkeypatch, toy_weights):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr("yuiro.vision_face.model_dir", lambda: toy_weights["nano"].parent)
    script = runpy.run_path(str(root / "scripts/setup/downloads/download_object_model.py"))
    install = script["install"]
    toy_weights["nano"].write_bytes(b"nano")
    toy_weights["tiny"].write_bytes(b"old")
    fetch = Mock(side_effect=[OSError(), io.BytesIO(b"nano")])
    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    with pytest.raises(SystemExit, match="校验失败"):
        install("tiny")
    assert toy_weights["tiny"].read_bytes() == b"old"
    fetch.side_effect = [io.BytesIO(b"tiny")]
    install("tiny")
    install("nano")
    install("tiny")
    assert [call.args[0] for call in fetch.call_args_list] == [
        source + "/yolox_tiny.onnx" for source in (*script["SOURCES"], script["SOURCES"][0])
    ]
    assert toy_weights["nano"].read_bytes() == b"nano"
    assert toy_weights["tiny"].read_bytes() == b"tiny"


@pytest.mark.parametrize("category, name", [
    (15, "cat"), (16, "dog"), (41, "cup"), (67, "phone"), (73, "book"),
])
def test_label_across_scales(category, name):
    small = np.zeros((1, 3, 80), dtype=np.float32)
    large = np.zeros((1, 1, 80), dtype=np.float32)
    small[0, 0, 0] = .99  # 另一位置的人
    small[0, 2, category] = .6
    large[0, 0, category] = .61
    assert objects._label([small, large]) == name


def test_weak_ambiguous_or_background_evidence_abstains():
    rows = np.zeros((1, 6, 80), dtype=np.float32)
    rows[0, 0, 15] = .49
    rows[0, 1, 15:17] = [.73, .71]
    rows[0, 2, [0, 67]] = [.87, .68]
    rows[0, 3, 41] = np.nan
    rows[0, 4, 73] = np.inf
    assert objects._label([rows]) is None
    rows[0, 0, 15] = .73
    rows[0, 5, 41] = .75
    assert objects._label([rows]) is None
    rows[0, 0, 15] = .61
    rows[0, 5, 41] = .58
    assert objects._label([rows]) is None
    rows[0, 0, 15] = 0
    assert objects._label([rows]) is None


@pytest.mark.parametrize("base, side, stride", [(0, 52, 8), (2704, 26, 16), (3380, 13, 32)])
@pytest.mark.parametrize("size", [(416, 312), (312, 416)])
def test_location_uses_the_winning_row_and_removes_padding(base, side, stride, size):
    rows = np.zeros((3549, 85), dtype=np.float32)
    # 第一行是人的次选类别，第二行猫狗分数过近，第三行猫的分数较低。
    rows[0, [4, 5, 20]] = [1, .99, .85]
    rows[1, [4, 20, 21]] = [1, .98, .94]
    rows[2, [4, 20]] = [1, .61]
    rows[base + side * 3 + 7, [0, 1, 4, 20]] = [.25, .5, .8, .9]
    found = objects._locate(rows, size)
    assert found.label == "cat"
    assert found.confidence == pytest.approx(.72)
    assert found.x == pytest.approx(2 * 7.25 * stride / size[0] - 1)
    assert found.y == pytest.approx(2 * 3.5 * stride / size[1] - 1)
    assert found.width == pytest.approx(stride / size[0])
    assert found.height == pytest.approx(stride / size[1])
    with pytest.raises(FrozenInstanceError):
        found.x = 0


def test_locate_abstains_for_invalid_centers_or_ambiguous_classes():
    rows = np.zeros((3549, 85), dtype=np.float32)
    assert objects._locate(rows, (416, 312)) is None
    rows[-1, [0, 1, 4, 72]] = [.25, .5, .8, .9]
    assert objects._locate(rows, (416, 416)).label == "phone"
    assert objects._locate(rows, (416, 312)) is None
    assert objects._locate(rows, (312, 416)) is None
    for value in (np.nan, np.inf, -13):
        rows[-1, 0] = value
        assert objects._locate(rows, (416, 416)) is None
    rows[-1, 0] = .25
    rows[1, [4, 46]] = [.70, 1]
    assert objects._locate(rows, (416, 416)) is None


def test_locate_matches_legacy_scores_and_detect_remains_single_pass():
    detector = objects.ObjectDetector.__new__(objects.ObjectDetector)
    detector._input_name = "image"
    output = np.zeros((1, 3549, 85), dtype=np.float32)
    detector._session = SimpleNamespace(run=Mock(return_value=[output]))
    jpeg = _jpeg(320, 240)
    for presence, other, expected in ((.6, .58, None), (.39, 0, None), (.75, .6, "book")):
        output[0, 0, [0, 1, 4, 78]] = [1, 1, presence, 1]
        output[0, 1, [4, 20]] = [other, 1]
        assert objects._label([output[:, :, 4:5] * output[:, :, 5:]]) == expected
        assert detector.detect(jpeg) == expected
    assert detector._session.run.call_count == 3
    found = detector.locate(jpeg)
    assert found.label == "book" and found.confidence == .75
    assert found.y == pytest.approx(2 * 8 / 312 - 1)
    assert detector._session.run.call_count == 4


def test_book_threshold_is_local_and_keeps_competing_low_score():
    rows = np.zeros((3549, 85), dtype=np.float32)
    rows[0, [4, 78]] = [.42, 1]
    assert objects._locate(rows, (416, 312)).label == "book"
    rows[1, [4, 72]] = [.38, 1]
    assert objects._locate(rows, (416, 312)) is None
    rows[0, 4] = 0
    rows[1, 4] = .59
    assert objects._locate(rows, (416, 312)) is None


def test_only_two_fresh_consecutive_samples_trigger():
    track = ObjectTrack()
    for label, now in [("cat", 0), ("cat", 0), ("cat", 3), ("cat", 2), ("dog", 3.3),
                       ("unknown", 3.8), ("dog", 4.3), ("dog", float("nan"))]:
        assert track.observe(label, now) is None
    assert track.observe("dog", 4.8) == "dog"
    assert track.observe("book", 5.3) is None
    assert track.observe("book", 5.8) == "book"
    # 不同身份、不同租约不能共享确认次数。
    assert ObjectTrack().observe("book", 6.3) is None


def test_brief_occlusion_and_a_sampling_pause_do_not_rearm():
    track = ObjectTrack()
    assert track.observe("cat", 0) is None
    assert track.observe("cat", .5) == "cat"
    for now in range(1, 20):
        assert track.observe("cat", now) is None
    for now in (20, 20.5, 40):
        assert track.observe(None, now) is None
    for now in (40.5, 41, 41.5):
        assert track.observe("cat", now) is None
    for now in (42, 42.5, 43, 43.5):
        assert track.observe(None, now) is None
    assert track.observe("cat", 44) is None
    assert track.observe("cat", 44.5) == "cat"


def test_cooldown_is_per_category_and_never_replays():
    track = ObjectTrack()
    assert track.observe("phone", 0) is None
    assert track.observe("phone", .5) == "phone"
    assert track.observe("cup", 1) is None
    assert track.observe("cup", 1.5) == "cup"
    for now in range(2, 20):
        assert track.observe("phone", now) is None


def test_phone_crop_is_single_pass_and_restores_original_coordinates():
    detector = objects.ObjectDetector.__new__(objects.ObjectDetector)
    detector._input_name = "image"
    output = np.zeros((1, 3549, 85), dtype=np.float32)
    detector._session = SimpleNamespace(run=Mock(return_value=[output]))
    photo = _jpeg(416, 312)

    def target(col, row, score, category=72):
        output.fill(0)
        output[0, row*52+col, [2, 3, 4, category]] = [2, 2, score, 1]

    target(47, 34, .25)
    found, hint = detector.scan_phone(photo, None)
    assert found is None and hint.label == "phone"
    assert detector._session.run.call_count == 1
    target(43, 43, .82)
    item, following = detector.scan_phone(photo, hint)
    assert following == item
    assert detector._session.run.call_count == 2
    # 右下角受边界限制，裁切实际原点为 (191, 87)。
    assert item.x == pytest.approx((191 + 43/52*225)/208-1)
    assert item.y == pytest.approx((87 + 43/52*225)/156-1)
    assert item.width == pytest.approx(np.exp(2)*225/52/416)
    assert item.height == pytest.approx(np.exp(2)*225/52/312)
    for col, row, score, category in [(43, 43, .59, 72), (2, 2, .9, 72), (43, 43, .9, 46)]:
        target(col, row, score, category)
        assert detector.scan_phone(photo, hint) == (None, None)
    target(40, 30, .3)
    output[0, 30*52+40, 46] = .95
    assert detector.scan_phone(photo, None) == (None, None)
    target(40, 30, .3, 46)
    assert detector.scan_phone(photo, None) == (None, None)
    target(40, 30, .9, 46)
    cup, hint = detector.scan_phone(photo, None)
    assert cup.label == "cup" and hint is None
    with pytest.raises(ValueError, match="100 KB"):
        detector.scan_phone(b"x"*100_001, item)
