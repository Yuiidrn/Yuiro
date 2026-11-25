import pytest

from yuiro.audio.sentence_emotion import sentence_emotion


@pytest.mark.parametrize(('text', 'expected'), [
    ('我很开心！', 'happy'), ('嬉しい！', 'happy'), ('我很难过。', 'sad'),
    ('悲しい。', 'sad'), ('びっくりした！', 'excited'),
    ('我不开心。', None), ('嬉しくない。', None),
    ('她说：“我很开心！”', None), ('今天去上班。', None), ('', None),
])
def test_conservative_sentence_emotion(text, expected):
    assert sentence_emotion(text) == expected
