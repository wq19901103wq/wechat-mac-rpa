"""Local, private scene references for online group reply generation."""

import hashlib
import json
import math
from pathlib import Path


_SKILL = Path(__file__).resolve().parents[2] / 'skills/personal-chat-scenes/SKILL.md'


class SceneFewshots:
    def __init__(self, path):
        self.path = Path(path)
        self.raw = self.path.read_bytes()
        self.skill = _SKILL.read_text(encoding='utf-8')
        value = json.loads(self.raw)
        if not isinstance(value, dict) or value.get('version') != 1 or not isinstance(value.get('scenes'), list):
            raise ValueError('聊天场景示例文件无效')
        self.scenes = {}
        for scene in value['scenes']:
            if (not isinstance(scene, dict) or not isinstance(scene.get('id'), str) or not scene['id']
                    or '/' in scene['id'] or scene['id'] in self.scenes
                    or not isinstance(scene.get('when'), str) or not scene['when']
                    or not isinstance(scene.get('examples'), list) or not scene['examples']):
                raise ValueError('聊天场景定义无效')
            example_ids = set()
            for example in scene['examples']:
                if (not isinstance(example, dict) or not isinstance(example.get('id'), str) or not example['id']
                        or '/' in example['id'] or example['id'] in example_ids
                        or example.get('source_kind') not in ('historical_self', 'user_demo')
                        or (example.get('source_kind') == 'historical_self'
                            and not example.get('source_chat_ids'))
                        or not isinstance(example.get('source_chat_ids', []), list)
                        or any(not isinstance(chat, str) or not chat.strip()
                               for chat in example.get('source_chat_ids', []))
                        or type(example.get('available_at')) not in (int, float)
                        or not math.isfinite(example['available_at']) or example['available_at'] <= 0
                        or not isinstance(example.get('context'), list) or not example['context']
                        or any(not isinstance(row, dict) or not isinstance(row.get('text'), str)
                               for row in example['context'])
                        or not isinstance(example.get('replies'), list) or not example['replies']
                        or any(not isinstance(text, str) or not text.strip() for text in example['replies'])):
                    raise ValueError('聊天场景本人示例无效')
                example_ids.add(example['id'])
            self.scenes[scene['id']] = scene
        self.binding = dict(sha256=hashlib.sha256(self.raw + self.skill.encode()
            + Path(__file__).read_bytes()).hexdigest(), scene_ids=list(self.scenes))

    def check(self):
        if self.path.read_bytes() != self.raw or _SKILL.read_text(encoding='utf-8') != self.skill:
            raise RuntimeError('聊天场景示例已变化，须重新加载 worker')

    def examples(self, scene_id, case):
        if case.get('chat_type') != 'group' or not case.get('context'):
            return []
        cutoff = case['context'][-1]['timestamp']
        return [example for example in self.scenes[scene_id]['examples'] if example['available_at'] <= cutoff
                and (not example.get('source_chat_ids')
                     or case.get('source_chat_id') in example['source_chat_ids'])]

    def catalog(self, case):
        return [dict(id=f'{key}/{example["id"]}', scene_id=key, when=scene['when'], context=example['context'])
                for key, scene in self.scenes.items() for example in self.examples(key, case)]

    def reference(self, selection_id, case):
        scene_id, _, example_id = selection_id.partition('/')
        examples = ([example for example in self.examples(scene_id, case) if example['id'] == example_id]
                    if scene_id in self.scenes else [])
        if not examples:
            raise ValueError('选用的聊天示例不可用')
        return dict(scene_id=scene_id, skill=self.skill, examples=examples,
            instruction='这些是旧场景中的本人表达或用户指定示范，只参考接法；不是当前聊天的事实。'
                        '根据当前对象和上文自然接话，不必照抄、不必逐条用完，也不复述选例过程。')
