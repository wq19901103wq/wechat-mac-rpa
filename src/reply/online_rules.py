"""Merge online instructions before conversation and example data are rendered."""

from copy import copy
import hashlib
import json
from pathlib import Path


_RULES = Path(__file__).resolve().parents[2] / 'prompts/online_rules.json'


class OnlinePromptRules:
    def __init__(self):
        source = _RULES.read_bytes()
        self.replacements = json.loads(source)
        self.binding = dict(rules_sha256=hashlib.sha256(source).hexdigest(),
            renderer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

    def merge(self, text, region):
        for old, new in self.replacements[region]:
            text = text.replace(old, new)
        return text

    def background(self, text):
        for old, new in self.replacements['wiki_protocol']:
            if text.startswith(old):
                return new + text[len(old):]
        return text

    def wrap(self, builder):
        return OnlinePromptBuilder(builder, self)


class OnlinePromptBuilder:
    def __init__(self, builder, rules):
        self.builder, self.rules = builder, rules

    def __getattr__(self, name):
        return getattr(self.builder, name)

    def build_messages(self, case, style_block, forced_reply, **options):
        if not options.get('online_time'):
            return self.builder.build_messages(case, style_block, forced_reply, **options)
        builder = copy(self.builder)
        builder._persona = self.rules.merge(builder._persona, 'persona')
        builder._group_participation = self.rules.merge(builder._group_participation, 'participation')
        builder.scenario_layer = lambda case: self.rules.merge(self.builder.scenario_layer(case),
            'group_scenario' if case.get('chat_type') == 'group' else 'private_scenario')
        header, separator, examples = style_block.partition('<example ')
        style_block = self.rules.merge(header, 'style_header') + separator + examples
        messages = builder.build_messages(case, style_block, forced_reply, **options)
        from src.generator.context.timeline import INSTRUCTION
        for message in messages:
            if message['role'] == 'user':
                message['content'] = message['content'].replace(INSTRUCTION,
                    self.rules.merge(INSTRUCTION, 'message_time'), 1)
                break
        return messages
