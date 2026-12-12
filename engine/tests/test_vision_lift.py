"""单人手部和物品共同上移。无需相机或本机模型。"""

import math

import pytest

from yuiro.vision_lift import HandSample, LiftTrack, hand_sample
from yuiro.vision_objects import ObjectDetection


def hand(y):
    return HandSample((.5, y+.1), ((.42, y), (.58, y), (.9, y), (.9, y), (.9, y)))


@pytest.mark.parametrize("label", ["cup", "phone", "book"])
def test_only_once_and_after_two_consistent_steps(label):
    track = LiftTrack()
    for i in range(6):
        y = .7 - .05*i
        item = ObjectDetection(label, 0, 2*y-1, .8, .2, .2)
        assert track.observe(item, hand(y), -.5, i*.125) == (i == 2)
    assert track.previous is track.start is None


@pytest.mark.parametrize("case", [
    "cat", "dog", "hand_only", "item_only", "nearby", "drift", "pan", "slow", "drop", "pause",
    "down", "too_fast", "tiny", "nan", "face_lost", "hand_lost",
])
def test_ambiguous_lifts_rejected(case):
    track = LiftTrack()
    for i in range(3):
        y = .6 - i*({"down": -.06, "slow": .02}.get(case, .06))
        palm = hand(.6 if case == "item_only" else y)
        face = {"pan": 2*y-1, "nan": math.nan, "face_lost": None}.get(case, .1)
        if case == "nearby":
            palm = HandSample((.5, y), ((.4, y), (.8, y)))
        if case == "drift":
            palm = HandSample((.5+.08*i, y), palm.tips)
        label = case if case in ("cat", "dog") else "cup"
        item = ObjectDetection(label, 0, .2 if case == "hand_only" else 2*y-1,
                               .9, .01 if case == "tiny" else .2, .2)
        if i == 1 and case == "drop":
            item = None
        if i == 1 and case == "hand_lost":
            palm = None
        at = {"pause": .25, "too_fast": .01}.get(case, .12)*i
        assert not track.observe(item, palm, face, at)


def test_invalid_points_never_form_a_hand():
    assert hand_sample(None) is None
    assert hand_sample([[.1, .2]]*20) is None
    points = [[.1, .2]]*21
    assert hand_sample(points) is None
    points[17] = [.24, .3]
    assert len(hand_sample(points).tips) == 5
    points[8] = [float("nan"), .2]
    assert hand_sample(points) is None


def test_only_a_recent_joint_rise_earns_one_retry():
    track = LiftTrack()

    def sample(y, at):
        return track.observe(ObjectDetection("phone", 0, 2*y-1, .9, .2, .2), hand(y), 0, at)

    assert not track.claim_retry(0)
    assert not sample(.7, 0)
    assert not sample(.7, .125)
    assert not track.claim_retry(.25)
    assert not sample(.64, .25)
    for at in (.26, .5, math.nan):
        assert not track.claim_retry(at)
    assert track.claim_retry(.375)
    assert not track.claim_retry(.375)
    assert not track.observe(ObjectDetection("phone", 0, .16, .9, .2, .2), None, 0, .375)
    assert not sample(.52, .5) and not track.raised
    assert not sample(.46, .625)
    assert not track.claim_retry(.75)


def test_mirror_restores_hand_geometry_without_palm_or_guides():
    from types import SimpleNamespace

    from yuiro.vision_gesture import WaveClassifier

    model = WaveClassifier.__new__(WaveClassifier)
    model._landmarks_only = False
    points = [SimpleNamespace(x=.22, y=.3) for _ in range(21)]
    points[17] = SimpleNamespace(x=.31, y=.3)
    hands = []
    seen = []
    result = SimpleNamespace(hand_landmarks=hands, handedness=[])

    def recognize(jpeg, *, mirror):
        seen.append(mirror)
        return result

    model._recognize = recognize
    assert model.grip(b"")[1].empty
    hands.append(points)
    lines = {}
    palm, reading = model.grip(b"", lines=lines, mirror=True)
    assert not palm and not lines and not reading.empty
    assert reading.sample.tips[0] == pytest.approx((.78, .3))
    assert reading.sample.center == pytest.approx((.762, .3))
    assert model.grip(b"", lines=lines)[1].sample.center == pytest.approx((.238, .3))
    assert lines["hand"][17] == [.31, .3]
    points[8].x = math.nan
    invalid = model.grip(b"")[1]
    assert not invalid.empty and invalid.sample is None
    hands.append(points)
    pair = model.grip(b"")[1]
    assert not pair.empty and pair.sample is None
    assert seen == [False, True, False, False, False]


def test_landmark_member_requires_verified_bundle(tmp_path, monkeypatch):
    import hashlib
    import zipfile

    from yuiro import vision_gesture as gesture

    monkeypatch.setattr(gesture, "model_dir", lambda: tmp_path)
    bundle = tmp_path / gesture.MODEL_NAME
    with zipfile.ZipFile(bundle, "w") as package:
        package.writestr("hand_landmarker.task", b"only")
        package.writestr("other", b"not needed")
    data = bundle.read_bytes()
    monkeypatch.setattr(gesture, "MODEL_SIZE", len(data))
    with pytest.raises(ValueError):
        gesture._landmark_model()
    monkeypatch.setattr(gesture, "MODEL_SHA256", hashlib.sha256(data).hexdigest())
    assert gesture._landmark_model() == b"only"
    bundle.write_bytes(data+b"x")
    with pytest.raises(ValueError):
        gesture._landmark_model()
