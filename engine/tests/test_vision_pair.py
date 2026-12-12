"""双人同框的几何、比对与转视规则。"""

import numpy as np
import pytest

from yuiro.vision_face import FaceModels
from yuiro.vision_pair import PairAttention, PairFace, separated


def face(x, size=.2):
    return PairFace((x - size / 2, .5 - size / 2, size, size), .95)


PAIR = face(.25), face(.75)


def test_pair_dwell_zoom_approach_and_rearm():
    p = PairAttention()
    assert p.step(PAIR, 0, "friend") is None
    assert p.step(PAIR, .1, "") == 0
    for i in range(2, 11):
        assert p.step(PAIR, i * .2, "") == (0 if i <= 6 else 1)
    assert p.step((face(.25, .28), face(.75, .28)), 2.4, "") == 1
    lean = face(.25, .29), face(.75)
    assert p.step(lean, 2.6, "") == 1
    assert p.step(PAIR, 2.8, "") == 1
    assert p.step(lean, 3, "") == 1
    assert p.step(lean, 3.2, "") == 0
    assert p.step(PAIR[::-1], 3.3, "") is None
    assert p.step(PAIR[::-1], 3.4, "") == 1
    assert p.step(PAIR[::-1], 4.1, "") is None
    assert p.step(PAIR, 4.2, "") is None
    assert p.step((face(.45), face(.55)), 4.3, "") is None
    assert p.last is None
    assert p.step(PAIR, 4.4, "") is None
    assert not separated((face(-.1), face(.75)))
    assert not separated((PairFace(PAIR[0].box, float("nan")), PAIR[1]))


@pytest.mark.parametrize("case", [
    "same", "unknown", "ambiguous", "nonfinite", "small", "dark", "overlap", "weak", "swap",
])
def test_pair_requires_two_independent_matches(case):
    model = FaceModels.__new__(FaceModels)
    a, b, unknown = np.eye(3)
    image = np.full((240, 320, 3), 10 if case == "dark" else 128, np.uint8)
    faces = np.array([[200, 60, 60, 60, .96], [40, 60, 60, 60, .92]])
    if case == "weak":
        faces[1, -1] = .8
    if case == "small":
        faces[0, 2] = 44
    if case == "overlap":
        faces[1, 0] = 185
    first = {"same": a, "unknown": unknown, "ambiguous": (a+b)/np.sqrt(2),
             "nonfinite": a*np.nan}.get(case, b)
    features = iter((first, a))
    model._parallel = False
    model._feature = lambda *_: next(features)
    result = model._pair(image, faces, ([a], [b]))
    if case == "swap":
        assert result[0].center[0] < result[1].center[0]
        assert result[0].attention()["x"] < 0 < result[1].attention()["x"]
    else:
        assert result is None


def test_detector_never_selects_two_from_a_group():
    import io
    from types import SimpleNamespace

    from PIL import Image

    model = FaceModels.__new__(FaceModels)
    jpeg = io.BytesIO()
    Image.new("RGB", (320, 240), "#808080").save(jpeg, "JPEG")
    model.cv = SimpleNamespace(cvtColor=lambda rgb, _: rgb, COLOR_RGB2BGR=1)
    model.detector = SimpleNamespace(setInputSize=lambda _: None,
                                     detect=lambda _: (None, np.ones((3, 15))))
    model._pair = lambda *_: pytest.fail("不允许从多人中挑两位")
    assert model.inspect(jpeg.getvalue(), match=True, pair_templates=([1], [2])) == ("multiple", None)


@pytest.mark.parametrize("enabled,low", [(True, False), (False, False), (True, True)])
def test_scene_change_only_measures_authorized_space_between_faces(enabled, low):
    import io
    from types import SimpleNamespace
    from unittest.mock import Mock

    from PIL import Image

    model = FaceModels.__new__(FaceModels)
    model.measure_scene = True
    model.measure_pair_scene = enabled
    model._measure_scene = Mock()
    model.cv = SimpleNamespace(cvtColor=lambda rgb, _: rgb, COLOR_RGB2BGR=1)
    model.detector = SimpleNamespace(setInputSize=lambda _: None,
                                     detect=lambda _: (None, np.ones((2, 15))))
    bottom = tuple(PairFace((x, .76, .2, .2), .95) for x in (.15, .65))
    model._pair = lambda *_: bottom if low else PAIR[::-1]
    jpeg = io.BytesIO()
    Image.new("RGB", (320, 240), "#808080").save(jpeg, "JPEG")
    assert model.inspect(jpeg.getvalue(), match=True, pair_templates=([1], [2]))[0] == "pair"
    if enabled and not low:
        assert model._measure_scene.call_args.args[0].shape == (96, 160, 3)
    else:
        model._measure_scene.assert_not_called()


@pytest.mark.parametrize("failure", ["none", "first", "second", "both", "cancel"])
def test_same_frame_pair_joins_independent_networks_and_releases_worker(monkeypatch, failure):
    import asyncio
    import gc
    import threading
    import weakref

    from yuiro import vision_face

    model = FaceModels.__new__(FaceModels)
    model.cv = object()
    model._parallel = True
    model._worker = None
    a, b = np.eye(2)
    frame = np.full((240, 320, 3), 128, np.uint8)
    faces = np.array([[200, 60, 60, 60, .96], [40, 60, 60, 60, .92]])
    sync = threading.Barrier(2, timeout=3)
    workers = set()
    closed = threading.Event()
    calls = []

    def first(image, box):
        assert image is frame and box[0] == 200
        sync.wait()
        if failure in {"first", "both"}:
            raise ValueError("first")
        if failure == "cancel":
            raise asyncio.CancelledError()
        return b

    def second(image, box):
        assert image is frame and box[0] == 40
        workers.add(threading.current_thread())
        sync.wait()
        try:
            if failure in {"second", "both"}:
                raise RuntimeError("second")
            return a
        finally:
            closed.set()

    model._feature = first

    def create(cv):
        calls.append(cv)
        return second

    monkeypatch.setattr(vision_face, "_FaceEncoder", create)
    assert model._pair(frame, faces[:1].repeat(2, axis=0), ([a], [b])) is None
    assert not calls
    if failure == "none":
        for _ in range(2):
            result = model._pair(frame, faces, ([a], [b]))
            assert result[0].center[0] < result[1].center[0]
    else:
        error = {"cancel": asyncio.CancelledError, "second": RuntimeError}.get(failure, ValueError)
        with pytest.raises(error):
            model._pair(frame, faces, ([a], [b]))
    assert closed.is_set()
    assert len(workers) == 1 and calls == [model.cv]
    ref = weakref.ref(model)
    del model
    gc.collect()
    assert ref() is None
    worker = workers.pop()
    worker.join(timeout=2)
    assert not worker.is_alive()
