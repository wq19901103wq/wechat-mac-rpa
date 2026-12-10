import json
import sys
from types import ModuleType

import pytest

from src.reply.online_rules import OnlinePromptRules


@pytest.fixture
def rules_and_timeline(monkeypatch):
    rules = OnlinePromptRules()
    timeline = ModuleType('src.generator.context.timeline')
    timeline.INSTRUCTION = rules.replacements['message_time'][0][0]
    monkeypatch.setitem(sys.modules, timeline.__name__, timeline)
    return rules, timeline.INSTRUCTION


class Builder:
    def __init__(self, rules, timeline):
        self._persona = '\n'.join(old for old, _ in rules.replacements['persona'])
        self._group_participation = '\n'.join(old for old, _ in rules.replacements['participation'])
        self.scenarios = {kind: rules.replacements[kind + '_scenario'][0][0]
                          for kind in ('private', 'group')}
        self.timeline = timeline
        self.identity = object()

    def scenario_layer(self, case):
        return self.scenarios[case['chat_type']] + '\n动态反馈保留'

    def build_messages(self, case, style_block, forced_reply, **options):
        return [dict(role='system', content=self._persona + self._group_participation),
                dict(role='user', content=(self.timeline if options.get('online_time') else '')
                     + self.scenario_layer(case) + style_block + case['text'])]


@pytest.mark.parametrize('kind', ['private', 'group'])
def test_online_rules_merge_instructions_without_changing_examples_or_chat(rules_and_timeline, kind):
    rules, timeline = rules_and_timeline
    builder = Builder(rules, timeline)
    wrapper = rules.wrap(builder)
    # The same old instructions in source data must remain literal data.
    protected = '\n'.join(old for pairs in rules.replacements.values() for old, _ in pairs)
    example = '<example id="1">' + protected + '</example>'
    style = rules.replacements['style_header'][0][0] + example
    case = dict(chat_type=kind, text=protected)
    before = builder.build_messages(case, style, False, online_time=True)
    merged = wrapper.build_messages(case, style, False, online_time=True)
    system, user = (message['content'] for message in merged)
    assert rules.replacements['persona'][0][0] not in system
    assert rules.replacements['persona'][0][1] in system
    assert rules.replacements['participation'][0][1] in system
    assert rules.replacements[kind + '_scenario'][0][1] in user
    assert rules.replacements['message_time'][0][1] in user
    assert rules.replacements['style_header'][0][1] in user
    assert '动态反馈保留' in user
    assert user.endswith(example + protected)
    assert wrapper.identity is builder.identity
    assert builder.build_messages(case, style, False, online_time=True) == before
    assert wrapper.build_messages(case, style, False, online_time=True) == merged
    assert json.loads(json.dumps(case)) == case


def test_offline_build_is_unmodified(rules_and_timeline):
    rules, timeline = rules_and_timeline
    builder = Builder(rules, timeline)
    case = dict(chat_type='group', text='原始消息')
    assert rules.wrap(builder).build_messages(case, '', True) == builder.build_messages(case, '', True)


def test_background_only_merges_leading_protocol_and_preserves_private_data():
    rules = OnlinePromptRules()
    old, new = rules.replacements['wiki_protocol'][0]
    material = '\n人物资料和工具原话：\n' + old
    assert rules.background(old + material) == new + material
    assert rules.background(material) == material
    assert len(rules.binding['rules_sha256']) == 64
    assert len(rules.binding['renderer_sha256']) == 64
