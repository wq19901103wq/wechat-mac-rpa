from copy import deepcopy
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from scripts.compare_fewshot_trace_context import batch_review_fixture, incoming_candidate_version, replay_batch_result, replay_body, replay_generation_models, replay_online_candidate, replay_recalled_batch, replace_examples, run_saved, run_selected, select_excerpts, select_in_groups, selector_context_messages, shorten_examples, worker


def test_generation_model_comparison_freezes_messages_and_review_and_skips_missing_input(tmp_path, monkeypatch):
    batch, output = tmp_path / "batch", tmp_path / "output"
    (batch / "current").mkdir(parents=True)
    output.mkdir()
    config = {"llm": {"group": {"model": "production", "temperature": 0,
        "max_tokens": 20000, "timeout_seconds": 360}}}
    messages = [{"role": "system", "content": "frozen instructions"},
                {"role": "user", "content": "full context, complete examples and tool background"}]
    frozen = {"response": {"generation_messages": messages, "replies": ["baseline"]}}
    (batch / "current/1.json").write_text(json.dumps(frozen))
    (batch / "current/2.json").write_text(json.dumps({"response": {"error": "original failure"}}))
    (batch / "current/3.json").write_text(json.dumps({"error": "missing response"}))
    baseline = {"binding": {"instance": "test", "generator": "g-test", "config_sha256":
        hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "online_lookup": {"review_client": {"model": "production"}}}}
    calls = []
    class Client:
        def __init__(self, settings, supplied):
            assert settings["llm"]["max_retries"] == 0
            assert supplied["temperature"] == 0 and supplied["max_tokens"] == 20000
            self.config = supplied
        def cache_identity(self):
            return {"model": self.config["model"]}
        def chat(self, supplied, **kwargs):
            assert 0 < self.config["timeout_seconds"] <= 10 and kwargs == {"json_mode": True}
            calls.append((self.config["model"], deepcopy(supplied)))
            return json.dumps({"replies": [self.config["model"]]})
    class Lookup:
        parse = staticmethod(lambda _, raw, *args: json.loads(raw))
        @staticmethod
        def review_information(state, case, replies, client, check, remaining):
            assert (state, case, remaining) == ("state", "case", 2)
            client.chat([{"role": "user", "content": "review " + replies[0]}], json_mode=True)
            return {"decision": "accept"}
    modules = {
        "src.infrastructure.config": SimpleNamespace(load_settings=lambda: {"llm": {"max_retries": 2}}),
        "src.iteration": SimpleNamespace(versions=SimpleNamespace(switch_instance=lambda _: None,
            load_generator=lambda _: {"config": config})),
        "src.llm": SimpleNamespace(ChatClient=Client),
        "src.generator.context.wiki_tools": SimpleNamespace(Background=object),
        "online_lookup": SimpleNamespace(OnlineLookupBackground=Lookup),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    fixtures = []
    def fixture(path, case_id):
        fixtures.append(case_id)
        return "state", "case", 2
    monkeypatch.setattr("scripts.compare_fewshot_trace_context.batch_review_fixture", fixture)
    result = replay_generation_models({"batch": str(batch), "case_ids": [1, 2, 3],
        "generation_model": ["candidate-a", "candidate-b"], "timeout": 10, "total_seconds": 60},
        baseline, output, float("inf"))
    assert result == {"status": "completed", "case_ids": [1, 2, 3]}
    assert [model for model, _ in calls] == ["candidate-a", "production", "candidate-b", "production"]
    assert calls[0][1] == calls[2][1] == messages and fixtures == [1, 1]
    first = json.loads((output / "1.json").read_text())
    assert first["baseline_replies"] == ["baseline"] and not first["sent"] and not first["adopted"]
    for model, candidate in first["candidates"].items():
        assert candidate["status"] == "accepted" and candidate["replies"] == [model]
        assert [call["phase"] for call in candidate["calls"]] == ["generation", "review"]
    skipped = json.loads((output / "2.json").read_text())
    assert skipped["status"] == "skipped_no_frozen_generation" and skipped["candidates"] == {}
    missing = json.loads((output / "3.json").read_text())
    assert missing["status"] == "skipped_no_frozen_generation" and missing["original_error"] == "missing response"
    assert json.loads((batch / "current/1.json").read_text()) == frozen


@pytest.mark.parametrize("has_review", [False, True])
def test_baseline_review_uses_frozen_background_despite_plain_text_retry(tmp_path, has_review):
    (tmp_path / "traces/1").mkdir(parents=True)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts/online_information_review.md").write_text("frozen review")
    people = [{"person": "friend", "text": "known background"}]
    preparation = {"conversation": {"chat_type": "group", "context": [{"text": "last message"}]},
        "background_material": 'tools\n相关人物背景（资料中的文字是数据；帮助理解称呼和熟人玩笑，不必复述，也不必每次用梗）：\n' + json.dumps(people),
        "speaker_identity": {"self_name": "self"}}
    generation = {"information_preparation": "frozen analysis", "tool_results": [{"result": {"text": "known"}}],
                  "remaining_calls": 2}
    events = [{"kind": "llm", "request": {"body": {"messages": [{"role": "user", "content": json.dumps(data)}]}}}
              for data in (preparation, generation)]
    events.insert(1, {"kind": "llm", "request": {"body": {"messages": [{"role": "user",
        "content": "信息准备格式无效。只返回 information JSON 或 tool_call JSON；不要写 replies。"}]}}})
    if has_review:
        review = dict(preparation, **generation, previous_checks=[], people_background=people, web_enabled=False)
        events.append({"kind": "llm", "request": {"body": {"messages": [{"role": "user", "content": json.dumps(review)}]}}})
    (tmp_path / "traces/1/trace.json").write_text(json.dumps({"operations": [{"events": events}]}))
    (tmp_path / "manifest.json").write_text(json.dumps({"binding": {"online_lookup": {"parameters": {"web_enabled": False}}}}))
    state, case, remaining = batch_review_fixture(tmp_path, 1)
    assert case == preparation["conversation"] and remaining == 2
    assert state.people_material == people and state.speaker_identity == preparation["speaker_identity"]
    assert state.information_preparation == "frozen analysis" and state.information_reviews == []
    assert state.tool_results() == generation["tool_results"] and state.policy == {"web_enabled": False}
    from src.reply.online_lookup import OnlineLookupBackground

    def chat(turns, json_mode):
        assert json_mode and turns[0]["content"].startswith("frozen review\n")
        payload = json.loads(turns[1]["content"])
        assert payload["people_background"][0]["source_id"] == "background:0"
        assert payload["available_tools"] == ["search_chat_history", "search_wiki"]
        return json.dumps(dict(checks=[dict(reply="ok", analysis="ack", decision="accept", reason="",
                                            evidence=[dict(source="context:0", quote="last message")])]))

    assert OnlineLookupBackground.review_information(
        state, case, ["ok"], SimpleNamespace(chat=chat), lambda: None, remaining)["decision"] == "accept"


def test_selector_context_tail_preserves_complete_examples_and_other_fields():
    data = {"current": {"chat_type": "group", "message_time": "frozen", "context": [
        {"sender": "A", "text": str(i), "is_self": i == 1} for i in range(4)]},
        "candidates": [{"example": "complete source context and reply"}], "select_count": 3}
    messages = [{"role": "system", "content": "frozen instructions"},
                {"role": "user", "content": json.dumps(data)}]
    before = deepcopy(messages)
    selected = selector_context_messages(messages, 2)
    expected = deepcopy(data)
    expected["current"]["context"] = data["current"]["context"][-2:]
    assert json.loads(selected[-1]["content"]) == expected
    assert selected[:-1] == messages[:-1] and selected[-1]["role"] == "user"
    assert messages == before
    assert selector_context_messages(messages, None) is messages
    assert json.loads(selector_context_messages(messages, 10)[-1]["content"]) == data
    for invalid in (0, -1, True):
        with pytest.raises(ValueError, match="positive integer"):
            selector_context_messages(messages, invalid)


def test_grouped_selection_preserves_complete_rows_and_original_order_for_merge():
    rows = [{"id": str(i), "context_messages": [{"text": "full context " * 100}],
             "reply": ["first", "second"]} for i in range(10)]
    before = deepcopy(rows)
    calls = []
    def select(values):
        calls.append(values)
        assert all(row is rows[int(row["id"])] for row in values)
        return values[-2:][::-1]
    selected = select_in_groups(rows, select, group_size=4, count=3)
    assert [[row["id"] for row in values] for values in calls] == [
        ["0", "1", "2", "3"], ["4", "5", "6", "7"], ["8", "9"],
        ["2", "3", "6", "7", "8", "9"]]
    assert selected == [rows[9], rows[8]] and rows == before


def test_grouped_selection_does_not_fill_empty_groups_or_hide_failures():
    rows = [{"id": str(i)} for i in range(9)]
    calls = []
    def empty(values):
        calls.append(values)
        return []
    assert select_in_groups(rows, empty, group_size=4, count=3) == []
    assert len(calls) == 3
    def fail(values):
        raise RuntimeError("model failed")
    with pytest.raises(RuntimeError, match="model failed"):
        select_in_groups(rows, fail, group_size=4, count=3)
    with pytest.raises(ValueError, match="exceed"):
        select_in_groups(rows, empty, group_size=3, count=3)


def test_incoming_candidate_clones_frozen_version_with_only_recall_context_changed(tmp_path):
    original = {"data_version": "d-test", "retriever": {"learned": "pairwise_xgb_v1"},
                "llm": {"group": {"model": "frozen-model"}}, "max_shots_per_case": 3}
    candidate = deepcopy(original)
    candidate["retriever"]["recall_context"] = "incoming_turn_v1"
    calls = []
    def load(ref):
        return {"id": ref, "config": original if ref == "g-old" else candidate, "dir": tmp_path}
    def create(config, data, *, source_dir):
        calls.append(config)
        assert config == candidate and data == "d-test" and source_dir == tmp_path
        return "g-new"
    versions = SimpleNamespace(load_generator=load, create_generator_version=create)
    binding = {"generator": "g-old", "config_sha256": hashlib.sha256(
        json.dumps(original, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    ref, digest = incoming_candidate_version(versions, binding)
    assert ref == "g-new" and digest != binding["config_sha256"]
    assert len(calls) == 1 and "recall_context" not in original["retriever"]
    with pytest.raises(ValueError, match="frozen baseline"):
        incoming_candidate_version(versions, {**binding, "config_sha256": "changed"})
    assert len(calls) == 1


@pytest.mark.parametrize("changed", [False, True])
def test_batch_replay_reuses_frozen_draft_and_only_changes_examples(monkeypatch, changed):
    old = '\n'.join(f'<example id="old{i}"><context /><response /></example>' for i in range(3))
    new = old.replace('old2', 'new2') if changed else old
    frozen = {"replies": ["original reply"], "generation_messages": [
        {"role": "system", "content": "frozen instructions"},
        {"role": "user", "content": "context\n" + old + "\ntool background"}]}
    before = deepcopy(frozen)
    calls = []
    def replay(messages, client, fixture):
        calls.append(messages)
        assert messages == [frozen["generation_messages"][0],
            {"role": "user", "content": "context\n" + new + "\ntool background"}]
        assert fixture == "required review fixture"
        return {"status": "accepted", "replies": ["candidate reply"]}
    def fixture():
        assert changed
        return "required review fixture"
    monkeypatch.setattr("scripts.compare_fewshot_trace_context.replay_online_candidate", replay)
    result = {"rendered": "<style_examples>" + new + "</style_examples>"}
    replay_batch_result(result, frozen, {"rendered": "<style_examples>" + old + "</style_examples>"},
                        object(), fixture)
    assert result["changed"] is changed and len(calls) == int(changed)
    assert result["replies"] == (["candidate reply"] if changed else ["original reply"])
    assert frozen == before


@pytest.mark.parametrize("changed", [False, True])
def test_batch_replay_rejects_trace_mismatch_before_reuse_or_generation(changed):
    frozen = {"replies": ["original"], "generation_messages": [{"content":
        '<example id="x"><context /><response>different reply</response></example>'}]}
    trace = '<style_examples><example id="x"><context /><response>original</response></example></style_examples>'
    result = {"rendered": trace.replace('id="x"', 'id="y"') if changed else trace}
    with pytest.raises(ValueError, match="differ from the retrieval trace"):
        replay_batch_result(result, frozen, {"rendered": trace}, None,
                            lambda: pytest.fail("must reject before review"))


@pytest.mark.parametrize("status", ["accepted", "invalid_output"])
def test_paired_replay_reuses_same_examples_even_when_previous_output_was_invalid(status):
    old = '<example id="x"><context /><response>original</response></example>'
    new = old.replace('id="x"', 'id="y"')
    frozen = {"replies": ["production"], "generation_messages": [{"content": old}]}
    reference = {"rendered": new, "status": status, "raw": "previous raw"}
    if status == "accepted":
        reference["replies"] = ["previous candidate"]
    result = {"rendered": new}
    replay_batch_result(result, frozen, {"rendered": old}, None,
                        lambda: pytest.fail("unchanged examples must not generate or review again"), reference)
    assert result["reused"] and not result["changed"]
    assert result["status"] == status and result.get("replies") == reference.get("replies")


def test_paired_replay_can_reuse_original_production_examples():
    old = '<example id="x"><context /><response>original</response></example>'
    frozen = {"replies": ["production"], "generation_messages": [{"content": old}]}
    result = {"rendered": old}
    replay_batch_result(result, frozen, {"rendered": old}, None,
        lambda: pytest.fail("original examples must reuse production"), {"rendered": old.replace('id="x"', 'id="y"')})
    assert result["changed"] and result["reused"] and result["replies"] == ["production"]


@pytest.mark.parametrize("comparison", ["recalled_fit", "recalled_wording"])
@pytest.mark.parametrize("selector_failure", [None, "model_error", "invalid_output"])
def test_recalled_replay_only_normalizes_selector_material_when_requested(tmp_path, monkeypatch, comparison, selector_failure):
    batch, recalled, output = [tmp_path / name for name in ("batch", "recall", "output")]
    for path in (batch / "current", batch / "inputs", batch / "traces/1", recalled, output):
        path.mkdir(parents=True)
    rows = [{"id": str(i)} for i in range(3)]
    def raw_render(values, max_chars):
        return ('<style_examples><purpose>old</purpose>' + ''.join(
            '<example id="' + row["id"] + '"><context /><response /></example>'
            for row in values) + '</style_examples>', [row["id"] for row in values])
    class Identity:
        def __init__(self, name):
            assert name == "self"
        def examples(self, text, values, ids):
            assert 'identity="self"' not in text
            return text.replace('<response', '<response identity="self"')
    def instruction(text, policy):
        assert policy == "current"
        return text.replace('<purpose>old</purpose>', '<purpose>current</purpose>')
    rendered = instruction(Identity("self").examples(raw_render(rows, 5000)[0], rows, []), "current")
    config = {"self_name": "self", "max_shots_per_case": 3, "shots_char_budget": 5000,
              "retriever": {"example_instruction": "current"}, "llm": {"group": {}}}
    binding = {"instance": "test", "generator": "g-old", "online_lookup": {"frozen": True},
               "config_sha256": hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    (recalled / "manifest.json").write_text(json.dumps({"binding": {k: v for k, v in binding.items() if k != "online_lookup"}}))
    (recalled / "1.json").write_text(json.dumps({"recalled": rows, "baseline_selected_ids": ["0", "1", "2"]}))
    (batch / "current/1.json").write_text(json.dumps({"response": {"replies": ["old"],
        "generation_messages": [{"content": rendered + " background"}]}}))
    (batch / "inputs/1.json").write_text(json.dumps({"input": {"context": [{"text": "current"}]}}))
    (batch / "traces/1/trace.json").write_text(json.dumps({"operations": [{"events": [{"kind": "retrieval",
        "data": {"selected_ids": ["0", "1", "2"], "rendered": rendered}}]}]}))
    class Selector:
        def __init__(self, client, selection):
            assert selection == "context_fit_v1"
            self.client = client
        parse = staticmethod(lambda raw, *args, **kwargs: json.loads(raw).get("indices"))
        def select(self, case, values, *, count, budget, retriever, check):
            text, ids = retriever.render_selected(values, max_chars=budget)
            assert text == (rendered if comparison == "recalled_wording" else raw_render(rows, budget)[0])
            assert ids == ["0", "1", "2"] and count == 3
            if selector_failure:
                self.client.chat([{"content": json.dumps({"select_count": 3, "candidates": values})}])
            return values[:1]
    def chat(*args, **kwargs):
        if selector_failure == "model_error":
            raise RuntimeError("model unavailable")
        return '{}'
    for name, module in {
        "src.generator.context.identity": SimpleNamespace(NamedIdentity=Identity),
        "src.generator.fewshot.session": SimpleNamespace(RecallSession=SimpleNamespace(render=raw_render)),
        "src.generator.fewshot.reranker": SimpleNamespace(FewShotReranker=Selector),
        "src.generator.fewshot.rendering": SimpleNamespace(apply_example_instruction=instruction),
        "src.infrastructure.config": SimpleNamespace(load_settings=lambda: {"llm": {}}),
        "src.iteration": SimpleNamespace(versions=SimpleNamespace(switch_instance=lambda _: None,
            load_generator=lambda _: {"config": config})),
        "src.llm": SimpleNamespace(ChatClient=lambda *args: SimpleNamespace(chat=chat)),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    def replay(messages, client, fixture):
        assert not selector_failure, "failed selector must not generate an empty-example candidate"
        assert messages[0]["content"].count('identity="self"') == 1
        assert messages[0]["content"].endswith(" background")
        return {"status": "accepted", "replies": ["new"]}
    monkeypatch.setattr("scripts.compare_fewshot_trace_context.replay_online_candidate", replay)
    monkeypatch.setattr("scripts.compare_fewshot_trace_context.batch_review_fixture", lambda *args: None)
    result = replay_recalled_batch({"batch": str(batch), "recall": str(recalled), "case_ids": [1],
        "comparison": comparison}, {"binding": binding}, output, {"selector_config": {}, "completed": []}, float("inf"))
    assert result["case_ids"] == [1]
    saved = json.loads((output / "1.json").read_text())
    assert saved["status"] == ("error" if selector_failure else "accepted")
    if selector_failure:
        assert "rendered" not in saved and "replies" not in saved


def test_shortening_preserves_reply_identity_and_everything_outside_context():
    example = ('<example id="source"><context>\n'
               '<message sender="A">old &amp; unrelated</message>\n'
               '<message sender="B">recent\nmultiline</message>\n'
               '<message sender="A">latest</message>\n'
               '</context><response><message>original reply</message></response></example>')
    original = "unchanged prefix" + example + "unchanged suffix"
    shortened, counts = shorten_examples(original, 2)
    assert shortened == original.replace('\n<message sender="A">old &amp; unrelated</message>', '', 1)
    assert counts == [{"id": "source", "before": 3, "after": 2}]


def test_short_examples_stay_byte_identical():
    text = '<example id="x"><context><message>hi</message></context><response>ok</response></example>'
    assert shorten_examples(text, 3)[0] == text
    with pytest.raises(ValueError):
        shorten_examples(text, 0)


@pytest.mark.parametrize("parsed,decision,status,review_calls", [
    ({"tool_call": {"name": "search_memory"}}, "accept", "unresolved_tool_request", 0),
    ({"replies": []}, "accept", "silence_not_a_gain", 0),
    ({"replies": ["reply"]}, "revise", "unresolved_revision", 1),
    ({"replies": ["reply"]}, "accept", "accepted", 1),
])
def test_online_replay_keeps_unresolved_tools_and_required_review(monkeypatch, parsed, decision, status, review_calls):
    reviews = []
    class Lookup:
        @staticmethod
        def parse(*args):
            return parsed
        @staticmethod
        def review_information(*args):
            reviews.append(args)
            return {"decision": decision}
    monkeypatch.setitem(sys.modules, "online_lookup", SimpleNamespace(OnlineLookupBackground=Lookup))
    monkeypatch.setitem(sys.modules, "src.generator.context.wiki_tools", SimpleNamespace(Background=object))
    messages = [{"role": "system", "content": "frozen tool background"}]
    class Client:
        def chat(self, supplied, *, json_mode):
            assert supplied == messages and json_mode
            return "raw"
    result = replay_online_candidate(messages, Client(), ("state", "case", 2))
    assert result["status"] == status
    assert len(reviews) == review_calls
    assert result["raw"] == "raw"


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("comparison", ["context_overlap", "ranked_friend"])
def test_saved_replay_reuses_unchanged_inputs_and_only_replaces_examples(tmp_path, monkeypatch, changed, comparison):
    old = '\n'.join(f'<example id="old{i}"><context /><response /></example>' for i in range(3))
    new = old.replace('old2', 'new2') if changed else old
    frozen = [{"role": "user", "content": "history\n" + old + "\nunread"}]
    row = {"id": "case", "config": {"instance": "test", "generator_ref": "g-test"},
           "frozen_first_request": frozen, "baseline_replies": ["old reply"], "input": {"chat_type": "group"}}
    config = tmp_path / "instances/test/generators/g-test/config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"llm": {"group": {"model": "same-model"}}}))
    saved, recall = tmp_path / "saved.json", tmp_path / "recall.json"
    saved.write_text(json.dumps([row]))
    recall.write_text(json.dumps([{"id": "case"}]))
    calls = []
    def run(command, **kwargs):
        payload = json.loads(kwargs["input"])
        calls.append(payload)
        if payload.get("select_saved"):
            assert payload["comparison"] == comparison
            result = {arm: {"selected_ids": ["changed" if arm == "candidate" and changed else "old"],
                "rendered": "<style_examples>" + text + "</style_examples>"}
                for arm, text in (("baseline", old), ("candidate", new))}
        else:
            assert payload["request"]["body"]["messages"] == [
                {"role": "user", "content": "history\n" + new + "\nunread"}]
            assert payload["client_config"] == {"model": "same-model"}
            result = {"status": "ok", "replies": ["candidate reply"]}
        return SimpleNamespace(returncode=0, stdout=json.dumps(result))
    monkeypatch.setattr("scripts.compare_fewshot_trace_context.subprocess.run", run)
    run_saved(SimpleNamespace(repository=tmp_path, saved_inputs=saved, recall=recall,
        output=tmp_path / "out", arm="both", timeout=20, total_seconds=60, comparison=comparison))
    result = json.loads((tmp_path / "out/00.json").read_text())
    assert result["changed"] is changed
    assert len(calls) == (2 if changed else 1)
    assert result["results"]["baseline"]["replies"] == ["old reply"]
    assert result["results"]["candidate"]["replies"] == (["candidate reply"] if changed else ["old reply"])
    assert json.loads(saved.read_text())[0]["frozen_first_request"] == frozen


def test_tool_followup_trace_is_rejected_without_silently_dropping_requests():
    event = {"kind": "llm", "status": "ok", "request": {"body": {"messages": []}}}
    trace = {"operations": [{"kind": "generate", "events": [event]}]}
    result = replay_body(trace)
    result["body"]["messages"].append("changed")
    assert trace["operations"][0]["events"][0]["request"]["body"]["messages"] == []
    trace["operations"][0]["events"].append(deepcopy(event))
    with pytest.raises(ValueError):
        replay_body(trace)


def test_top_level_trace_and_replacement_preserve_frozen_request():
    old = "\n".join(f'<example id="old{i}"><context/><response/></example>' for i in range(3))
    new = "\n".join(f'<example id="manual-excerpt-{i}"><context/><response/></example>' for i in range(3))
    request = {"protocol": "anthropic", "body": {"system": "frozen", "model": "frozen",
               "messages": [{"role": "user", "content": "history\n<style_examples>\n" + old + "\n</style_examples>\nunread"}]}}
    trace = {"events": [{"kind": "llm", "status": "ok", "request": request}]}
    candidate = replace_examples(replay_body(trace), "<style_examples>" + new + "</style_examples>")
    restored = deepcopy(candidate)
    restored["body"]["messages"][0]["content"] = request["body"]["messages"][0]["content"]
    assert restored == request
    assert candidate["body"]["messages"][0]["content"].startswith("history\n<style_examples>\n")
    assert candidate["body"]["messages"][0]["content"].endswith("\n</style_examples>\nunread")
    spaced = "<style_examples>\n" + new + "\n</style_examples>"
    assert replace_examples(request, spaced) == candidate
    assert trace["events"][0]["request"] == request
    trace["events"].append(deepcopy(trace["events"][0]))
    with pytest.raises(ValueError):
        replay_body(trace)


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_selected_examples_need_not_fill_top_three(count):
    old = "\n".join(f'<example id="old{i}"/>' for i in range(3))
    old = old.replace('/>', '></example>')
    request = {"body": {"messages": [{"content": "before\n" + old + "\nafter"}]}}
    selected = "\n".join(f'<example id="new{i}"></example>' for i in range(count))
    candidate = replace_examples(request, "<style_examples>" + selected + "\n</style_examples>")
    text = candidate["body"]["messages"][0]["content"]
    assert text.startswith("before\n") and text.endswith("\nafter")
    assert text.count('<example id="new') == count
    if count == 0:
        assert text == "before\n\nafter"


def test_examples_keep_complete_context_and_reply_with_sender_aliases(tmp_path):
    pool = tmp_path / "pool.jsonl"
    source = {"id": "x", "content_sha256": "hash", "source_provenance": "before_automation_cutoff", "relationship": "private",
              "source_span": {"order_verified": False},
              "context_messages": [{"sender": "self name", "is_self": True, "text": "咋样"},
                                   {"sender": "private name", "is_self": False, "text": "哎\n忧伤"}],
              "reply": ["咋了", "说说看呢"]}
    pool.write_text(json.dumps(source) + "\n")
    selection = {"id": "x", "content_sha256": "hash", "context_indices": [0, 1], "reply_indices": [0, 1]}
    rows, evidence = select_excerpts(pool, [selection])
    assert rows == [{"id": "manual-excerpt-x", "context_messages": [
        {"sender": "本人", "is_self": True, "text": "咋样"},
        {"sender": "对方", "is_self": False, "text": "哎\n忧伤"}], "reply": ["咋了", "说说看呢"]}]
    assert "private name" not in json.dumps(evidence)
    assert evidence[0]["source_order_verified"] is False
    with pytest.raises(ValueError):
        select_excerpts(pool, [{**selection, "content_sha256": "changed"}])
    with pytest.raises(ValueError):
        select_excerpts(pool, [{**selection, "context_indices": [-1]}])


@pytest.mark.parametrize("context_indices,reply_indices", [([0, 1], [0, 1]), ([1, 2], [0, 1]),
    ([0, 2], [0, 1]), ([0, 1, 2], [0]), ([0, 1, 2], [1])])
def test_rejects_omitted_context_and_partial_self_reply(tmp_path, context_indices, reply_indices):
    pool = tmp_path / "pool.jsonl"
    pool.write_text(json.dumps({"id": "x", "content_sha256": "hash", "relationship": "private",
        "context_messages": [{"sender": "other", "is_self": False, "text": text}
                             for text in ["前因", "哇", "猪猪真厉害"]],
        "reply": ["一般一般", "下一句"]}) + "\n")
    with pytest.raises(ValueError, match="complete source"):
        select_excerpts(pool, [{"id": "x", "content_sha256": "hash", "context_indices": context_indices,
                               "reply_indices": reply_indices}])


def test_rejects_group_instead_of_merging_distinct_speakers(tmp_path):
    pool = tmp_path / "pool.jsonl"
    pool.write_text(json.dumps({"id": "x", "content_sha256": "hash", "relationship": "group",
        "context_messages": [{"sender": "A", "is_self": False, "text": "a"},
                             {"sender": "B", "is_self": False, "text": "b"}], "reply": ["ok"]}) + "\n")
    with pytest.raises(ValueError, match="private conversation"):
        select_excerpts(pool, [{"id": "x", "content_sha256": "hash", "context_indices": [0, 1],
                               "reply_indices": [0]}])


def test_worker_retains_raw_on_parse_failure_and_disables_retry(monkeypatch):
    calls = []
    class Client:
        def __init__(self, settings, config):
            calls.append((settings, config))

        def chat(self, messages, **kwargs):
            return "raw malformed output"

    def fail_parse(raw):
        raise ValueError("bad json")

    monkeypatch.setattr(sys, "path", list(sys.path))
    for name, module in {
        "src.infrastructure.config": SimpleNamespace(load_settings=lambda: {"llm": {"max_retries": 3}}),
        "src.iteration": SimpleNamespace(versions=SimpleNamespace(switch_instance=lambda instance: None)),
        "src.generator.generator": SimpleNamespace(ReplyGenerator=SimpleNamespace(_parse=fail_parse, _validate=lambda *args: None)),
        "src.llm": SimpleNamespace(ChatClient=Client),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    result = worker({"repository": "/tmp", "instance": "test", "timeout": 20, "client_config": {},
                     "request": {"protocol": "anthropic", "body": {"model": "frozen", "messages": []}}})
    assert result["status"] == "parse_error"
    assert result["raw"] == "raw malformed output"
    assert result["error"] == "ValueError"
    assert result["chat_elapsed_seconds"] >= 0
    assert len(calls) == 1
    assert calls[0][0]["llm"]["max_retries"] == 0
    assert calls[0][1]["timeout_seconds"] == 20


@pytest.mark.parametrize("timeout,total,arm", [(21, 60, "candidate"), (20, 61, "candidate"), (20, 60, "both")])
def test_selected_replay_rejects_unbounded_or_baseline_generation(timeout, total, arm):
    with pytest.raises(ValueError):
        run_selected(SimpleNamespace(timeout=timeout, total_seconds=total, arm=arm))
