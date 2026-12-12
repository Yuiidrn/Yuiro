"""专用多语种分类候选；仅在现有隔离进程内加载，不控制模型或对话。"""
from __future__ import annotations

import json
from pathlib import Path

THRESHOLD = .55
REACTIONS = {
    'success1': 'joy', 'laughing2': 'joy', 'grateful1': 'warm', 'loving1': 'warm',
    'downcast1': 'concern', 'fear1': 'concern', 'irritated1': 'concern',
    'thoughtful2': 'reflect',
}
DELIVERIES = {
    'success1': 'happy', 'success2': 'happy', 'laughing2': 'happy', 'grateful1': 'happy',
    'relief1': 'happy', 'loving1': 'shy', 'surprised1': 'surprised', 'amazed1': 'surprised',
    'downcast1': 'sad', 'resigned1': 'sad', 'irritated1': 'angry', 'rage1': 'angry',
    'thoughtful2': 'thinking', 'uncertain1': 'thinking',
}


def delivery_emotion(label: str, score: float) -> str | None:
    # 不将yes/no/helpful等交互功能强行解释成角色情绪。
    return DELIVERIES.get(label) if score >= THRESHOLD else None
MODEL_FILES = ('model_qint8.onnx', 'gesture_heads.npz', 'gesture_labels.json', 'tokenizer.json')


class GestureClassifier:
    def __init__(self, path: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(path / 'model_qint8.onnx'), options,
                                         providers=['CPUExecutionProvider'])
        self.tokenizer = Tokenizer.from_file(str(path / 'tokenizer.json'))
        self.labels = json.loads((path / 'gesture_labels.json').read_text(encoding='utf-8'))
        with np.load(path / 'gesture_heads.npz', allow_pickle=False) as heads:
            self.heads = {kind: (heads[kind + '_weight'].copy(), heads[kind + '_bias'].copy())
                          for kind in ('say', 'react')}
        for kind, (weight, bias) in self.heads.items():
            labels = self.labels[kind]
            if (len(set(labels)) != len(labels) or 'none' not in labels
                    or weight.shape != (len(labels), 384) or bias.shape != (len(labels),)
                    or not np.isfinite(weight).all() or not np.isfinite(bias).all()):
                raise ValueError('gesture head/label contract')

    def classify(self, text: str, kind: str = 'react') -> dict:
        if kind not in self.heads:
            raise ValueError('unknown gesture direction')
        np = self.np
        # tokenizer已经输出模型词ID，不再次套SentencePiece的+1映射。
        tokens = self.tokenizer.encode(text, add_special_tokens=False).ids[-62:]
        ids = np.asarray([[0, *tokens, 2]], dtype=np.int64)
        feed = {'input_ids': ids, 'attention_mask': np.ones_like(ids),
                'token_type_ids': np.zeros_like(ids)}
        output = self.model.run(None, {item.name: feed[item.name] for item in self.model.get_inputs()})[0]
        embedding = output[0].mean(axis=0)
        embedding /= max(float(np.linalg.norm(embedding)), 1e-8)
        weight, bias = self.heads[kind]
        logits = weight @ (embedding * 10) + bias
        probability = np.exp(logits - logits.max())
        probability /= probability.sum()
        index = int(probability.argmax())
        label = self.labels[kind][index]
        score = float(probability[index])
        if not np.isfinite(score):
            raise ValueError('nonfinite gesture score')
        return {'label': label, 'score': score,
                'category': REACTIONS.get(label, 'neutral') if score >= THRESHOLD else 'neutral'}

    def choose(self, text: str, kind: str = 'react') -> dict:
        from yuiro.avatar.semantics import reaction_eligible

        if kind not in ('say', 'react'):
            raise ValueError('unknown gesture direction')
        if not reaction_eligible(text):
            return {'status': 'skipped', 'reason': 'context-guard'}
        result = self.classify(text, kind)
        if kind == 'say':
            emotion = delivery_emotion(result['label'], result['score'])
            return {'status': 'selected' if emotion else 'skipped',
                    'reason': 'local-trained-delivery' if emotion else 'no-confident-supported-delivery',
                    'model': 'reachy-gestures', 'emotion': emotion,
                    'label': result['label'], 'score': result['score']}
        if result['category'] == 'neutral':
            return {'status': 'skipped', 'reason': 'no-confident-supported-reaction',
                    'model': 'reachy-gestures', 'label': result['label'], 'score': result['score']}
        return {'status': 'selected', 'reason': 'local-trained-reaction',
                'model': 'reachy-gestures', **result}
