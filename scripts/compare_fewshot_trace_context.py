"""Bounded draft-only replay of recorded DH prompts with selected examples.

This diagnoses example selection and rendering without sending or adoption.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET


def shorten_examples(text, keep):
    if type(keep) is not int or keep < 1:
        raise ValueError("keep must be a positive integer")
    cursor, pieces, counts = 0, [], []
    while True:
        start = text.find('<example id="', cursor)
        if start < 0:
            pieces.append(text[cursor:])
            break
        end = text.index("</example>", start) + len("</example>")
        block = text[start:end]
        example = ET.fromstring(block)
        context = example.find("context")
        if context is None or any(child.tag != "message" for child in context):
            raise ValueError("unexpected example context")
        counts.append({"id": example.attrib["id"], "before": len(context),
                       "after": min(keep, len(context))})
        if len(context) > keep:
            left = block.index("<context>") + len("<context>")
            right = block.index("</context>", left)
            content = block[left:right]
            for _ in range(len(context) - keep):
                content = content[content.index("</message>") + len("</message>"):]
            block = block[:left] + content + block[right:]
        pieces.extend((text[cursor:start], block))
        cursor = end
    return "".join(pieces), counts


def replay_body(trace):
    operations = [op for op in trace.get("operations", []) if op["kind"] == "generate"]
    events = [event for event in trace.get("events", []) if event["kind"] == "llm"]
    events += [event for op in operations for event in op["events"] if event["kind"] == "llm"]
    if len(events) != 1 or events[0]["status"] != "ok":
        raise ValueError("requires one successful model request, without tool follow-ups")
    return deepcopy(events[0]["request"])


def replace_examples(request, rendered):
    candidate = deepcopy(request)
    root = ET.fromstring(rendered)
    blocks = root.findall("example")
    if len(blocks) > 3:
        raise ValueError("at most three selected examples")
    for block in blocks:
        block.tail = None
    replacement = "\n".join(ET.tostring(block, encoding="unicode") for block in blocks)
    changed = 0
    for message in candidate["body"]["messages"]:
        text = message["content"]
        if '<example id="' not in text:
            continue
        left = text.index('<example id="')
        right = text.rindex("</example>") + len("</example>")
        if len(ET.fromstring("<root>" + text[left:right] + "</root>")) != 3:
            raise ValueError("requires exactly three original examples")
        message["content"] = text[:left] + replacement + text[right:]
        changed += 1
    if changed != 1:
        raise ValueError("requires one example-bearing message")
    return candidate


def select_excerpts(pool, selections):
    wanted = {item["id"] for item in selections}
    sources = {}
    with pool.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["id"] in wanted:
                sources[row["id"]] = (row, hashlib.sha256(line.encode()).hexdigest())
            if len(sources) == len(wanted):
                break
    rows, evidence = [], []
    for selection in selections:
        source, line_hash = sources[selection["id"]]
        if source["content_sha256"] != selection["content_sha256"]:
            raise ValueError("selected source changed")
        indexes = [selection["context_indices"], selection["reply_indices"]]
        for indices, values in zip(indexes, [source["context_messages"], source["reply"]]):
            if (not indices or any(type(i) is not int or i < 0 or i >= len(values) for i in indices)
                    or indices != sorted(set(indices))):
                raise ValueError("invalid excerpt indices")
            if indices != list(range(len(values))):
                raise ValueError("selected examples must retain complete source context and replies")
        if source["relationship"] != "private":
            raise ValueError("sender aliases require a private conversation")
        context = [{"sender": "本人" if source["context_messages"][i]["is_self"] else "对方",
                    "is_self": source["context_messages"][i]["is_self"],
                    "text": source["context_messages"][i]["text"]} for i in indexes[0]]
        reply = [source["reply"][i] for i in indexes[1]]
        rows.append({"id": "manual-excerpt-" + source["id"],
                     "context_messages": context, "reply": reply})
        evidence.append({**selection, "source_line_sha256": line_hash,
                         "source_provenance": source["source_provenance"],
                         "source_order_verified": source["source_span"]["order_verified"],
                         "derivation": "complete_example_with_sender_aliases",
                         "context_messages": context, "reply": reply})
    return rows, evidence


def worker(payload):
    if payload.get("batch"):
        return run_batch(payload)
    repository = Path(payload["repository"])
    sys.path.insert(0, str(repository))
    from src.infrastructure.config import load_settings
    from src.iteration import versions
    from src.generator.generator import ReplyGenerator
    from src.llm import ChatClient
    if payload.get("select_saved"):
        from src.generator.fewshot.learned_selection import choose, feature_rows, _same_sender_scope
        from src.generator.fewshot.boosting import score_document
        from src.generator.fewshot.session import RecallSession
        from src.generator.context.identity import NamedIdentity
        saved, recalled = payload["saved"], payload["recalled"]
        config = payload["config"]
        model = json.loads((repository / "instances" / saved["config"]["instance"] /
                            "generators" / saved["config"]["generator_ref"] / "ranker/model.json").read_text())
        if "local" not in model.get("feature_transform", {}):
            raise ValueError("saved selection replay requires the local ranker")
        case = deepcopy(saved["case"])
        case["source_span"] = {"chat_id": recalled["canonical"]}
        case["input_cutoff"]["timestamp"] = case["context"][-1]["timestamp"]
        rows = recalled["lexical"]
        scores = score_document(model, feature_rows(case, rows, {}, {}, transform=model["feature_transform"]))
        options = {"count": config["max_shots_per_case"], "budget": config["shots_char_budget"]}
        if config.get("retriever", {}).get("same_sender_selection"):
            options["sender_scope"] = _same_sender_scope(case)
        result = {}
        class Renderer:
            render_selected = staticmethod(RecallSession.render)
        for arm in ("baseline", "candidate"):
            decisions = []
            comparison = payload.get("comparison", "context_overlap")
            selected = choose(rows, scores, Renderer(), **options, decisions=decisions,
                deduplicate_context=comparison != "context_overlap" or arm == "candidate",
                **({"sender_rank_limit": options["count"]}
                   if comparison == "ranked_friend" and arm == "candidate" else {}))
            rendered, ids = RecallSession.render(selected, max_chars=options["budget"])
            if ids != [row["id"] for row in selected]:
                raise ValueError("selection exceeds complete-example rendering budget")
            rendered = NamedIdentity(saved["identity"]["self_name"]).examples(rendered, selected, ids)
            result[arm] = {"rendered": rendered, "selected_ids": ids, "decisions": decisions}
        return result
    if payload.get("render_only"):
        from src.generator.fewshot.session import RecallSession
        from src.generator.context.identity import NamedIdentity
        rows = payload["rows"]
        rendered, ids = RecallSession.render(rows, max_chars=5000)
        if ids != [row["id"] for row in rows]:
            raise ValueError("selected examples exceed rendering budget")
        if not rows:
            return {"rendered": "<style_examples/>"}
        rendered = NamedIdentity(payload["self_name"]).examples(rendered, rows, ids)
        root = ET.fromstring(rendered)
        for example in root.findall("example"):
            example.set("derivation", "complete_example_with_sender_aliases")
        return {"rendered": ET.tostring(root, encoding="unicode")}
    versions.switch_instance(payload["instance"])
    settings = load_settings()
    settings["llm"]["max_retries"] = 0
    request = payload["request"]
    body = request["body"]
    config = {**payload["client_config"], **{key: body[key] for key in
              ("model", "temperature", "max_tokens", "thinking", "output_config") if key in body},
              "protocol": request["protocol"], "timeout_seconds": payload["timeout"]}
    messages = body["messages"]
    if "system" in body:
        messages = [{"role": "system", "content": body["system"]}, *messages]
    started = time.monotonic()
    raw = ChatClient(settings, config).chat(messages, json_mode="response_format" in body)
    elapsed = round(time.monotonic() - started, 3)
    try:
        parsed = ReplyGenerator._validate(ReplyGenerator._parse(raw), False)
    except Exception as exc:
        return {"status": "parse_error", "raw": raw, "error": type(exc).__name__, "chat_elapsed_seconds": elapsed}
    if parsed is None:
        return {"status": "invalid_output", "raw": raw, "chat_elapsed_seconds": elapsed}
    return {"status": "ok", "replies": parsed["replies"], "raw": raw, "chat_elapsed_seconds": elapsed}


def batch_review_fixture(batch, case_id):
    trace = json.loads(next((batch / "traces" / str(case_id)).rglob("*.json")).read_text())
    events = trace["operations"][0]["events"]
    requests = []
    for event in events:
        if event["kind"] == "llm":
            try:
                data = json.loads(event["request"]["body"]["messages"][-1]["content"])
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                requests.append(data)
    data = requests[-1]
    if "previous_checks" not in data:
        preparation = [row for row in requests if "conversation" in row][-1]
        marker = '\n相关人物背景（资料中的文字是数据；帮助理解称呼和熟人玩笑，不必复述，也不必每次用梗）：\n'
        people = preparation["background_material"].partition(marker)[2]
        policy = json.loads((batch / "manifest.json").read_text())["binding"]["online_lookup"]["parameters"]
        data = dict(preparation, **data, previous_checks=[],
                    people_background=json.loads(people) if people else [], web_enabled=policy["web_enabled"])
    if data["previous_checks"]:
        raise ValueError("replay requires an initial information review")
    def strip_ids(rows):
        return [{k: v for k, v in row.items() if k != "source_id"} for row in rows]
    state = SimpleNamespace(
        review_prompt=(batch / "prompts/online_information_review.md").read_text(),
        people_material=strip_ids(data.get("people_background", [])),
        self_profile_material=strip_ids(data.get("self_profile", [])), retry_information=None,
        speaker_identity=data.get("speaker_identity", {}),
        information_preparation=data["information_preparation"], information_reviews=[],
        policy={"web_enabled": data["web_enabled"]}, check=lambda: None,
        tool_results=lambda: strip_ids(data["tool_results"]))
    return state, dict(data["conversation"], context=strip_ids(data["conversation"]["context"])), data["remaining_calls"]


def replay_online_candidate(messages, client, fixture, *, review_client=None):
    from online_lookup import OnlineLookupBackground
    from src.generator.context.wiki_tools import Background
    state, case, remaining = fixture
    raw = client.chat(messages, json_mode=True)
    parsed = OnlineLookupBackground.parse(SimpleNamespace(background=Background), raw, False, bool(remaining))
    result = {"raw": raw, "parsed": parsed}
    if parsed is None:
        result["status"] = "invalid_output"
    elif "tool_call" in parsed:
        result["status"] = "unresolved_tool_request"
    elif not parsed["replies"]:
        result["status"] = "silence_not_a_gain"
    else:
        result["replies"] = parsed["replies"]
        result["information_review"] = OnlineLookupBackground.review_information(
            state, case, parsed["replies"], review_client if review_client is not None else client,
            lambda: None, remaining)
        result["status"] = ("accepted" if result["information_review"]["decision"] == "accept"
                            else "unresolved_revision")
    return result


def replay_generation_models(payload, baseline, output, deadline):
    from src.infrastructure.config import load_settings
    from src.iteration import versions
    from src.llm import ChatClient

    batch = Path(payload["batch"])
    versions.switch_instance(baseline["binding"]["instance"])
    config = versions.load_generator(baseline["binding"]["generator"])["config"]
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest(config) != baseline["binding"]["config_sha256"]:
        raise ValueError("frozen baseline generator config changed")
    settings = deepcopy(load_settings())
    settings["llm"]["max_retries"] = 0
    review_config = config["llm"]["group"]
    review_identity = ChatClient(settings, review_config).cache_identity()
    if review_identity != baseline["binding"]["online_lookup"]["review_client"]:
        raise ValueError("information review client differs from the frozen baseline")
    models = list(dict.fromkeys(payload["generation_model"]))
    configs = {model: dict(review_config, model=model) for model in models}
    manifest = {"baseline": str(batch.resolve()), "binding": baseline["binding"],
        "variable": "generation model only; identical complete frozen messages and fixed information review",
        "case_ids": payload["case_ids"], "generation_configs": configs,
        "review_config": review_config, "review_identity": review_identity,
        "timeout_seconds": payload["timeout"], "total_seconds": payload["total_seconds"],
        "max_retries": 0, "cache_enabled": False, "draft_only": True, "sent": False, "adopted": False,
        "limitations": ["Retrospective diagnostic cases, not blind or formal promotion evidence.",
            "Original baseline reused; no new retrieval, tools, prompt changes or revision retries.",
            "Silence, failed review and unresolved tool requests are not counted as improvements."],
        "inputs": {}, "completed": []}
    def save(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    save(output / "generator_config.json", config)
    save(output / "manifest.json", manifest)
    unavailable = {}
    for case_id in payload["case_ids"]:
        if time.monotonic() >= deadline:
            break
        source = batch / "current" / f"{case_id}.json"
        original = json.loads(source.read_text())
        frozen = original.get("response", {})
        messages = frozen.get("generation_messages")
        manifest["inputs"][str(case_id)] = {"path": str(source.resolve()),
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "generation_messages_sha256": digest(messages)}
        result = {"case_id": case_id, "baseline_replies": frozen.get("replies"),
            "sent": False, "adopted": False, "candidates": {}}
        if not messages:
            result["status"] = "skipped_no_frozen_generation"
            result["original_error"] = original.get("error", frozen.get("error"))
        else:
            result["status"] = "completed"
            for model in models:
                if time.monotonic() >= deadline:
                    result["status"] = "budget_exhausted"
                    break
                candidate = {"calls": []}
                result["candidates"][model] = candidate
                if model in unavailable:
                    candidate.update(status="model_unavailable", error=unavailable[model])
                    continue
                class Recorder:
                    def __init__(self, client_config, phase):
                        self.config, self.phase = client_config, phase
                    def chat(self, supplied, **kwargs):
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError("batch deadline reached before model call")
                        client = ChatClient(settings, dict(self.config,
                            timeout_seconds=min(payload["timeout"], remaining)))
                        call = {"phase": self.phase, "client": client.cache_identity(),
                                "messages": deepcopy(supplied), "options": kwargs}
                        candidate["calls"].append(call)
                        tick = time.monotonic()
                        try:
                            call["raw"] = client.chat(supplied, **kwargs)
                            return call["raw"]
                        except Exception as exc:
                            call["error"] = repr(exc)
                            raise
                        finally:
                            call["seconds"] = round(time.monotonic() - tick, 3)
                print(json.dumps({"case_id": case_id, "model": model, "status": "generating"}), flush=True)
                try:
                    candidate.update(replay_online_candidate(messages, Recorder(configs[model], "generation"),
                        batch_review_fixture(batch, case_id), review_client=Recorder(review_config, "review")))
                except Exception as exc:
                    candidate.update(status="error", error=repr(exc))
                    if (candidate["calls"] and candidate["calls"][-1]["phase"] == "generation"
                            and any(f"HTTP {code}" in str(exc) for code in (401, 402, 403, 404))):
                        unavailable[model] = repr(exc)
                save(output / f"{case_id}.json", result)
                print(json.dumps({"case_id": case_id, "model": model,
                    **{k: candidate[k] for k in ("status", "replies", "error") if k in candidate}},
                    ensure_ascii=False), flush=True)
        save(output / f"{case_id}.json", result)
        manifest["completed"].append(case_id)
        save(output / "manifest.json", manifest)
    manifest["status"] = ("completed" if len(manifest["completed"]) == len(payload["case_ids"])
        and all(json.loads((output / f"{i}.json").read_text())["status"] != "budget_exhausted"
                for i in manifest["completed"]) else "budget_exhausted")
    save(output / "manifest.json", manifest)
    return {"status": manifest["status"], "case_ids": manifest["completed"]}


def incoming_candidate_version(versions, binding):
    info = versions.load_generator(binding["generator"])
    config = info["config"]
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest(config) != binding["config_sha256"]:
        raise ValueError("frozen baseline generator config changed")
    candidate = deepcopy(config)
    candidate["retriever"]["recall_context"] = "incoming_turn_v1"
    ref = versions.create_generator_version(candidate, config["data_version"], source_dir=info["dir"])
    return ref, digest(versions.load_generator(ref)["config"])


def replay_batch_result(result, frozen, retrieval, client, review_fixture, reference=None):
    def blocks(text):
        left = text.index('<example id="')
        right = text.rindex("</example>") + len("</example>")
        nodes = ET.fromstring("<root>" + text[left:right] + "</root>")
        for node in nodes:
            node.tail = None
        return [ET.tostring(node, encoding="unicode") for node in nodes]
    recorded = [m["content"] for m in frozen["generation_messages"] if '<example id="' in m["content"]]
    if len(recorded) != 1 or blocks(recorded[0]) != blocks(retrieval["rendered"]):
        raise ValueError("frozen generation examples differ from the retrieval trace")
    result["changed"] = result["rendered"] != (reference or retrieval)["rendered"]
    if reference is not None and not result["changed"]:
        result.update({key: reference[key] for key in
            ("status", "replies", "raw", "parsed", "information_review", "generation_messages", "error")
            if key in reference})
        result["reused"] = True
    elif result["rendered"] == retrieval["rendered"]:
        result.update(status="unchanged_selection", reused=True, replies=frozen["replies"])
    else:
        request = replace_examples({"body": {"messages": frozen["generation_messages"]}}, result["rendered"])
        result["generation_messages"] = request["body"]["messages"]
        result.update(replay_online_candidate(result["generation_messages"], client, review_fixture()))


def select_in_groups(rows, select, *, group_size, count):
    if type(group_size) is not int or group_size <= count:
        raise ValueError("selector group size must exceed selection count")
    if len(rows) <= group_size:
        return select(rows)
    shortlisted = set()
    for start in range(0, len(rows), group_size):
        shortlisted.update(row["id"] for row in select(rows[start:start + group_size]))
    merged = [row for row in rows if row["id"] in shortlisted]
    return select(merged) if merged else []


def selector_context_messages(messages, turns):
    if turns is None:
        return messages
    if type(turns) is not int or turns <= 0:
        raise ValueError("selector context turns must be a positive integer")
    result = deepcopy(messages)
    data = json.loads(result[-1]["content"])
    data["current"]["context"] = data["current"]["context"][-turns:]
    result[-1]["content"] = json.dumps(data, ensure_ascii=False)
    return result


def replay_recalled_batch(payload, baseline, output, manifest, deadline):
    """Reuse the original guarded recall, changing only example selection."""
    from src.generator.context.identity import NamedIdentity
    from src.generator.fewshot.session import RecallSession
    from src.generator.fewshot.reranker import FewShotReranker
    from src.generator.fewshot.rendering import apply_example_instruction
    from src.infrastructure.config import load_settings
    from src.iteration import versions
    from src.llm import ChatClient

    batch, recalled = Path(payload["batch"]), Path(payload["recall"])
    saved_manifest = json.loads((recalled / "manifest.json").read_text())
    if saved_manifest["binding"] != {key: value for key, value in baseline["binding"].items()
                                     if key != "online_lookup"}:
        raise ValueError("saved recall differs from the frozen baseline binding")
    versions.switch_instance(baseline["binding"]["instance"])
    config = versions.load_generator(baseline["binding"]["generator"])["config"]
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest != baseline["binding"]["config_sha256"]:
        raise ValueError("frozen baseline generator config changed")
    settings = deepcopy(load_settings())
    settings["llm"]["max_retries"] = 0
    client = ChatClient(settings, config["llm"]["group"])
    selector_client = ChatClient(settings, manifest["selector_config"])
    reference_dir = Path(payload["reference"]) if payload.get("reference") else None
    group_size = payload.get("selector_group_size")
    context_turns = payload.get("selector_context_turns")
    if reference_dir is not None:
        previous = json.loads((reference_dir / "manifest.json").read_text())
        if (previous["binding"] != baseline["binding"]
                or previous["saved_recall"] != str(recalled.resolve())
                or {k: v for k, v in previous["selector_config"].items() if k != "thinking"}
                != {k: v for k, v in manifest["selector_config"].items() if k != "thinking"}):
            raise ValueError("reference must use the same binding, recall and selector parameters except thinking")
        if context_turns and (previous.get("selector_context_turns")
                or previous.get("selector_group_size")
                or previous["selector_config"] != manifest["selector_config"]):
            raise ValueError("context comparison requires the original full-context selector reference")
    identity = NamedIdentity(config["self_name"])
    def annotate(text, rows, ids):
        text = identity.examples(text, rows, ids)
        return apply_example_instruction(text, config["retriever"]["example_instruction"])
    class Renderer:
        def render_selected(self, rows, max_chars):
            text, ids = RecallSession.render(rows, max_chars=max_chars)
            if payload["comparison"] == "recalled_wording":
                text = annotate(text, rows, ids)
            return text, ids
    renderer = Renderer()
    def render(rows):
        text, ids = RecallSession.render(rows, max_chars=config["shots_char_budget"])
        return annotate(text, rows, ids) or "<style_examples/>"
    def save(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    manifest.update(binding=baseline["binding"], saved_recall=str(recalled.resolve()))
    save(output / "manifest.json", manifest)
    for case_id in payload["case_ids"]:
        if time.monotonic() >= deadline:
            break
        tick = time.monotonic()
        saved = json.loads((recalled / f"{case_id}.json").read_text())
        reference = json.loads((reference_dir / f"{case_id}.json").read_text()) if reference_dir else None
        frozen = json.loads((batch / "current" / f"{case_id}.json").read_text())["response"]
        trace = json.loads(next((batch / "traces" / str(case_id)).rglob("*.json")).read_text())
        retrieval = next(event["data"] for event in trace["operations"][0]["events"]
                         if event["kind"] == "retrieval")
        by_id = {row["id"]: row for row in saved["recalled"]}
        if (saved["baseline_selected_ids"] != retrieval["selected_ids"]
                or render([by_id[i] for i in retrieval["selected_ids"]]) != retrieval["rendered"]):
            raise ValueError("saved recall cannot reproduce the original complete examples")
        result = {"case_id": case_id, "baseline_replies": frozen["replies"],
            "recalled": saved["recalled"], "baseline_selected_ids": retrieval["selected_ids"],
            "sent": False, "adopted": False}
        if reference is not None:
            result.update(production_replies=frozen["replies"], baseline_replies=reference.get("replies"),
                          baseline_status=reference["status"], reference=str(reference_dir / f"{case_id}.json"))
        print(json.dumps({"case_id": case_id, "status": "selecting_saved_recall"}), flush=True)
        class Recorder:
            def chat(self, messages, **kwargs):
                messages = selector_context_messages(messages, context_turns)
                if reference is not None:
                    previous_messages = reference["selector_calls"][0]["messages"]
                    if group_size:
                        previous_input = json.loads(previous_messages[-1]["content"])
                        current_input = json.loads(messages[-1]["content"])
                        if (messages[0] != previous_messages[0]
                                or current_input["current"] != previous_input["current"]
                                or any(row["example"] not in {v["example"] for v in previous_input["candidates"]}
                                       for row in current_input["candidates"])):
                            raise ValueError("grouped selector must retain reference context and complete examples")
                    elif messages != selector_context_messages(previous_messages, context_turns):
                        raise ValueError("paired selector input differs from reference")
                call = {"messages": messages}
                result.setdefault("selector_calls", []).append(call)
                try:
                    raw = selector_client.chat(messages, **kwargs)
                except Exception as exc:
                    call["error"] = repr(exc)
                    raise RuntimeError("selector call failed; not a valid empty selection") from exc
                call["raw"] = raw
                data = json.loads(messages[-1]["content"])
                call["valid"] = FewShotReranker.parse(raw, data["select_count"],
                    len(data["candidates"]), allow_fewer=True) is not None
                if not call["valid"]:
                    raise ValueError("invalid selector output; not a valid empty selection")
                return raw
        try:
            case = json.loads((batch / "inputs" / f"{case_id}.json").read_text())["input"]
            selector = FewShotReranker(Recorder(), selection="context_fit_v1")
            def select(rows):
                if time.monotonic() >= deadline:
                    raise TimeoutError("batch deadline reached before selector call")
                selected = selector.select(case, rows, count=config["max_shots_per_case"],
                    budget=config["shots_char_budget"], retriever=renderer, check=lambda: None)
                result.setdefault("selection_rounds", []).append({
                    "candidate_ids": [row["id"] for row in rows],
                    "selected_ids": [row["id"] for row in selected]})
                return selected
            selected = (select_in_groups(saved["recalled"], select, group_size=group_size,
                        count=config["max_shots_per_case"]) if group_size else select(saved["recalled"]))
            result.update(selected_ids=[row["id"] for row in selected], rendered=render(selected),
                          selection_seconds=round(time.monotonic() - tick, 3))
            replay_batch_result(result, frozen, retrieval, client,
                                lambda: batch_review_fixture(batch, case_id), reference=reference)
        except Exception as exc:
            result.update(status="error", error=repr(exc))
        result["seconds"] = round(time.monotonic() - tick, 3)
        save(output / f"{case_id}.json", result)
        manifest["completed"].append(case_id)
        save(output / "manifest.json", manifest)
        print(json.dumps({key: result[key] for key in ("case_id", "status", "replies", "error", "seconds")
                          if key in result}, ensure_ascii=False), flush=True)
    return {"status": "completed", "case_ids": manifest["completed"]}


def run_batch(payload):
    """Replay frozen online generation with one guarded recall session for the batch."""
    from dotenv import load_dotenv
    repository, batch, output = (Path(payload[key]).resolve() for key in ("repository", "batch", "output"))
    for key in tuple(os.environ):
        if key.startswith("DH_"):
            del os.environ[key]
    load_dotenv(repository / ".env", override=True)
    baseline = json.loads((batch / "manifest.json").read_text())
    os.environ.update(DH_INSTANCE=baseline["binding"]["instance"], DH_INSTANCES_ROOT=str(repository / "instances"),
                      DH_ENV_FILE=str(repository / ".env"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/reply"))
    sys.path.insert(0, str(repository))
    from dh_worker import bind_raw_chat_ids
    from sent_ledger import SentReplyLedger
    from src.data.history import sources
    from src.generator.draft import DraftRuntime
    from src.generator.fewshot.learned_selection import recall
    from src.generator.fewshot.reranker import FewShotReranker
    from src.generator.fewshot.rendering import apply_example_instruction
    from src.iteration import runtime, versions
    from src.iteration.materials import seals
    from src.iteration.pack_transport import evidence_watch_transport
    from src.llm import ChatClient

    if payload.get("comparison") == "generation_model":
        output.mkdir(parents=True, exist_ok=False)
        for name in ("current_c0.json", "current_judge.json"):
            source = Path(__file__).resolve().parents[1] / "config" / name
            (output / name).write_bytes(source.read_bytes())
        return replay_generation_models(payload, baseline, output, time.monotonic() + payload["total_seconds"])
    incoming = payload.get("comparison") == "incoming_turn"
    recalled_fit = payload.get("comparison") in ("recalled_fit", "recalled_wording")
    output.mkdir(parents=True, exist_ok=False)
    def save(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    selector_config = {"model": "deepseek-v4.1-flash", "temperature": 0,
                       "timeout_seconds": payload["timeout"], "max_tokens": 1800,
                       "thinking": {"type": "disabled"}}
    if payload.get("selector_thinking") == "enabled":
        selector_config["thinking"] = {"type": "enabled", "budget_tokens": 1024}
    manifest = {"baseline": str(batch), "case_ids": payload["case_ids"],
        "variable": ("incoming_turn_v1 lexical recall; unchanged learned Top3 and full examples"
                     if incoming else "context_fit_v1 over original recall, with production identity and example instruction in selector input"
                     if payload.get("comparison") == "recalled_wording"
                     else "all original recalled candidates followed by context_fit_v1, up to Top3"
                     if recalled_fit else "learned Top6 followed by response_scale_v1 Top3, full examples"),
        "selector_config": None if incoming else selector_config,
        "draft_only": True, "sent": False, "adopted": False,
        "limitations": ["Retrospective diagnostic cases, not blind or formal promotion evidence.",
            "Frozen generation messages and tool background; no new tools or sending.",
            "Original baseline drafts reused; unchanged selections are never resampled."],
        "completed": []}
    if payload.get("reference"):
        manifest.update(reference=payload["reference"],
                        variable="selector thinking only; same request messages and generation; identical selections reused")
    if payload.get("selector_group_size"):
        manifest.update(selector_group_size=payload["selector_group_size"],
            variable="context_fit_v1 in complete-example groups then merged Top3; same selector, prompt and generation")
    if payload.get("selector_context_turns"):
        manifest.update(selector_context_turns=payload["selector_context_turns"],
            variable="selector current context tail only; same recall, complete examples, prompt and full generation context")
    for name in ("current_c0.json", "current_judge.json"):
        source = Path(__file__).resolve().parents[1] / "config" / name
        (output / name).write_bytes(source.read_bytes())
    save(output / "manifest.json", manifest)
    started = time.monotonic()
    deadline = started + payload["total_seconds"]
    if recalled_fit:
        return replay_recalled_batch(payload, baseline, output, manifest, deadline)
    print(json.dumps({"status": "initializing_guarded_runtime"}), flush=True)
    expected_binding = deepcopy(baseline["binding"])
    if incoming:
        versions.switch_instance(baseline["binding"]["instance"])
        ref, config_hash = incoming_candidate_version(versions, baseline["binding"])
        expected_binding.update(generator=ref, config_sha256=config_hash)
        manifest["candidate_generator"] = ref
        save(output / "manifest.json", manifest)
    runner = DraftRuntime(baseline["binding"]["instance"],
        generator_ref=expected_binding["generator"], data_ref=baseline["binding"]["data"], sent_replies=[])
    try:
        bind_raw_chat_ids(runner)
        root = Path(__file__).resolve().parents[1]
        ledger = SentReplyLedger(root / "data/cases.db", baseline["config"]["source_chat_ids"],
            history_database=root / "data/db/chat_history.db", history_sources=runner.inputs.sources)
        runner.update_sent_replies(ledger.read()[:baseline["binding"]["sent_replies"]["sent_count"]])
        for key in ("config_sha256", "sources_sha256", "fewshot_account", "sent_replies", "raw_chat_ids"):
            if runner.binding[key] != expected_binding[key]:
                raise ValueError(f"frozen baseline binding changed: {key}")
        manifest.update(binding=runner.binding, startup_seconds=round(time.monotonic() - started, 3))
        save(output / "manifest.json", manifest)
        generator = runner.generator
        settings = deepcopy(generator._settings)
        settings["llm"]["max_retries"] = 0
        client = ChatClient(settings, generator._cfg["llm"]["group"])
        selector_client = None if incoming else ChatClient(settings, selector_config)
        for case_id in payload["case_ids"]:
            tick = time.monotonic()
            if tick >= deadline:
                break
            frozen = json.loads((batch / "current" / f"{case_id}.json").read_text())["response"]
            input_row = json.loads((batch / "inputs" / f"{case_id}.json").read_text())
            result = {"case_id": case_id, "baseline_replies": frozen["replies"],
                      "sent": False, "adopted": False}
            print(json.dumps({"case_id": case_id, "status": "selecting"}), flush=True)
            try:
                case = runner.inputs.create(input_row["input"])
                check = lambda: generator._check_request_sources(None)
                config = generator._cfg["retriever"]
                def render(rows):
                    text, ids = generator._retriever.render_selected(rows, max_chars=generator._budget)
                    text = generator._builder.identity.examples(text, rows, ids)
                    return apply_example_instruction(text, config["example_instruction"])
                with evidence_watch_transport(runtime, sources, seals, request_owner=generator), \
                        runner.inputs.generation(case, source_overlap=runner.source_overlap):
                    rows = recall(generator._retriever, case,
                        same_sender_recall=config.get("same_sender_recall"),
                        source_overlap_policy=config.get("source_overlap_policy"))
                    result["recalled"] = rows
                    options = dict(retriever=generator._retriever, check=check,
                        same_sender_selection=config.get("same_sender_selection"))
                    trace = json.loads(next((batch / "traces" / str(case_id)).rglob("*.json")).read_text())
                    retrieval = next(event["data"] for event in trace["operations"][0]["events"]
                                     if event["kind"] == "retrieval")
                    if incoming:
                        result["baseline_selected_ids"] = retrieval["selected_ids"]
                        selected = generator._learned.select(case, rows, count=3, budget=5000, **options)
                    else:
                        original = generator._learned.select(case, rows, count=3, budget=5000, **options)
                        result["baseline_selected_ids"] = [row["id"] for row in original]
                        if render(original) != retrieval["rendered"]:
                            raise ValueError("baseline examples differ from the frozen generation input")
                        shortlist = generator._learned.select(case, rows, count=6, budget=10000, **options)
                        result["shortlist"] = shortlist
                        class Recorder:
                            def chat(self, messages, **kwargs):
                                result.setdefault("selector_calls", []).append({"messages": messages})
                                raw = selector_client.chat(messages, **kwargs)
                                result["selector_calls"][-1]["raw"] = raw
                                return raw
                        selected = FewShotReranker(Recorder(), selection="response_scale_v1").select(
                            case, shortlist, count=3, budget=5000, retriever=generator._retriever, check=check)
                    result["selected_ids"] = [row["id"] for row in selected]
                    result["rendered"] = render(selected)
                result["selection_seconds"] = round(time.monotonic() - tick, 3)
                replay_batch_result(result, frozen, retrieval, client, lambda: batch_review_fixture(batch, case_id))
            except Exception as exc:
                result.update(status="error", error=repr(exc))
            result["seconds"] = round(time.monotonic() - tick, 3)
            save(output / f"{case_id}.json", result)
            manifest["completed"].append(case_id)
            save(output / "manifest.json", manifest)
            print(json.dumps({key: result[key] for key in ("case_id", "status", "changed", "replies", "error", "seconds")
                              if key in result}, ensure_ascii=False), flush=True)
    finally:
        runner.close()
    return {"status": "completed", "case_ids": manifest["completed"]}


def run_selected(args):
    if args.arm != "candidate" or not 0 < args.timeout <= 20 or not 0 < args.total_seconds <= 60:
        raise ValueError("selection replay requires candidate only, <=20s each and <=60s total")
    plan = json.loads(args.selection.read_text())
    if not 1 <= len(plan["cases"]) <= 2:
        raise ValueError("at most two selected-example candidates")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "selection.json").write_text(args.selection.read_text())
    deadline = time.monotonic() + args.total_seconds
    for index, case in enumerate(plan["cases"]):
        trace_path = Path(case["trace"])
        trace = json.loads(trace_path.read_text())
        request = replay_body(trace)
        binding = trace["result"]["binding"]
        config_path = args.repository / "instances" / binding["instance"] / "generators" / binding["generator"] / "config.json"
        config_bytes = config_path.read_bytes()
        config = json.loads(config_bytes)
        if hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != binding["config_sha256"]:
            raise ValueError("baseline generator config changed")
        pool = args.repository / "instances" / binding["instance"] / "data" / binding["data"] / "fewshot_pool.jsonl"
        rows, excerpts = select_excerpts(pool, case["examples"])
        base_payload = {"repository": str(args.repository), "instance": binding["instance"]}
        command = [str(args.repository / ".venv/bin/python"), str(Path(__file__).resolve()), "--worker"]
        prepared = subprocess.run(command, input=json.dumps({**base_payload, "render_only": True, "rows": rows,
                                                            "self_name": config["self_name"]}),
                                  text=True, capture_output=True, timeout=min(10, max(.01, deadline - time.monotonic())), cwd=args.repository)
        candidate = replace_examples(request, json.loads(prepared.stdout)["rendered"])
        event = next(e for e in trace["events"] if e["kind"] == "llm")
        evidence = {"trace": str(trace_path), "trace_sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest(),
                    "case_id": trace["case_id"], "binding": binding, "excerpts": excerpts,
                    "diagnostic_only": True, "adopted": False, "sent": False,
                    "limits": "Complete source examples, manually selected; source ordering is not certified. Frozen history, prompt and model. No retrieval or judge. Historical baseline has uncontrolled sampling/cache timing.",
                    "requests": {"baseline": request, "candidate": candidate},
                    "results": {"baseline": {"reused": True, "status": trace["status"],
                        "raw": event["response"]["text"], "replies": trace["result"]["replies"],
                        "elapsed_seconds": event["elapsed_ms"] / 1000}}}
        output = args.output / f"{index:02}.json"
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        limit = min(args.timeout, deadline - time.monotonic())
        tick = time.monotonic()
        if limit <= 0:
            result = {"status": "budget_exhausted"}
        else:
            payload = {**base_payload, "request": candidate, "client_config": config["llm"]["private"], "timeout": limit}
            try:
                process = subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True,
                                         timeout=limit, cwd=args.repository)
                result = (json.loads(process.stdout) if process.returncode == 0
                          else {"status": "error", "error": "worker_failed"})
            except subprocess.TimeoutExpired:
                result = {"status": "timeout"}
        result["elapsed_seconds"] = round(time.monotonic() - tick, 3)
        evidence["results"]["candidate"] = result
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        print(json.dumps({"case_id": trace["case_id"], **result}, ensure_ascii=False), flush=True)


def run(args):
    if (not all(math.isfinite(n) and n > 0 for n in (args.timeout, args.total_seconds))
            or len(args.trace) > 3):
        raise ValueError("positive finite deadlines and at most three traces required")
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    deadline = started + args.total_seconds
    for index, path in enumerate(args.trace):
        trace = json.loads(path.read_text())
        request = replay_body(trace)
        candidate = deepcopy(request)
        counts = []
        for message in candidate["body"]["messages"]:
            message["content"], selected = shorten_examples(message["content"], args.keep_context)
            counts.extend(selected)
        if len(counts) != 3 or request == candidate:
            raise ValueError("requires exactly three examples and a changed context")
        binding = trace["operations"][0]["input"]["binding"]
        config_path = (args.repository / "instances" / binding["instance"] / "generators"
                       / binding["generator"] / "config.json")
        config = json.loads(config_path.read_text())
        client_config = config["llm"][trace["case"]["request"]["input"]["chat_type"]]
        evidence = {"trace": str(path), "trace_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "case_id": trace["case_id"], "binding": binding, "contexts": counts,
                    "diagnostic_only": True, "adopted": False, "sent": False,
                    "limits": "Frozen prompt replay; no retrieval, tools, judge or production adoption.",
                    "requests": {"baseline": request, "candidate": candidate}, "results": {}}
        for arm, body in evidence["requests"].items():
            if args.arm != "both" and arm != args.arm:
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                result = {"status": "budget_exhausted"}
            else:
                limit = min(args.timeout, remaining)
                payload = {"repository": str(args.repository), "request": body,
                           "client_config": client_config, "instance": binding["instance"], "timeout": limit}
                tick = time.monotonic()
                try:
                    process = subprocess.run([str(args.repository / ".venv/bin/python"),
                        str(Path(__file__).resolve()), "--worker"], input=json.dumps(payload),
                        text=True, capture_output=True, timeout=limit, cwd=args.repository)
                    result = (json.loads(process.stdout) if process.returncode == 0
                              else {"status": "error", "error": "worker_failed"})
                except subprocess.TimeoutExpired:
                    result = {"status": "timeout"}
                result["elapsed_seconds"] = round(time.monotonic() - tick, 3)
            evidence["results"][arm] = result
            (args.output / f"{index:02}.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
            print(json.dumps({"case_id": trace["case_id"], "arm": arm, **result}, ensure_ascii=False), flush=True)


def run_saved(args):
    if (args.arm != "both" or not args.recall
            or not all(math.isfinite(n) and n > 0 for n in (args.timeout, args.total_seconds))):
        raise ValueError("saved replay requires both arms, recalled candidates and finite deadlines")
    saved = json.loads(args.saved_inputs.read_text())
    recalls = {str(row["id"]): row for row in json.loads(args.recall.read_text())}
    args.output.mkdir(parents=True, exist_ok=False)
    command = [str(args.repository / ".venv/bin/python"), str(Path(__file__).resolve()), "--worker"]
    deadline = time.monotonic() + args.total_seconds
    for index, row in enumerate(saved):
        config_path = (args.repository / "instances" / row["config"]["instance"] /
                       "generators" / row["config"]["generator_ref"] / "config.json")
        config = json.loads(config_path.read_text())
        base = {"repository": str(args.repository), "instance": row["config"]["instance"]}
        process = subprocess.run(command, input=json.dumps({**base, "select_saved": True,
            "saved": row, "recalled": recalls[str(row["id"])], "config": config,
            "comparison": getattr(args, "comparison", "context_overlap")}),
            text=True, capture_output=True, cwd=args.repository,
            timeout=min(30, max(.01, deadline - time.monotonic())))
        selections = json.loads(process.stdout)
        if process.returncode or "error" in selections:
            raise ValueError(f"selection replay failed: {selections}")
        changed = selections["baseline"]["selected_ids"] != selections["candidate"]["selected_ids"]
        request = {"protocol": "anthropic", "body": {"messages": row["frozen_first_request"]}}
        evidence = {"case_id": row["id"], "changed": changed, "selections": selections,
            "diagnostic_only": True, "sent": False, "adopted": False, "results": {}, "requests": {},
            "comparison": getattr(args, "comparison", "context_overlap"),
            "limits": "Reused diagnostic scenes and frozen recall; only the named selection variable changes. Full examples retained. No new lookup, review, sending or adoption.",
            "config": config}
        output = args.output / f"{index:02}.json"
        if not changed:
            evidence["results"] = {arm: {"reused": True, "replies": row["baseline_replies"],
                "status": "unchanged_selection"} for arm in ("baseline", "candidate")}
        else:
            client = config["llm"][row["input"]["chat_type"]]
            for arm, selected in selections.items():
                body = replace_examples(request, selected["rendered"])
                evidence["requests"][arm] = body
                if body == request:
                    evidence["results"][arm] = {"reused": True, "status": "ok", "replies": row["baseline_replies"]}
                    continue
                remaining = min(args.timeout, deadline - time.monotonic())
                if remaining <= 0:
                    result = {"status": "budget_exhausted"}
                else:
                    try:
                        response = subprocess.run(command, input=json.dumps({**base, "request": body,
                            "client_config": client, "timeout": remaining}), text=True, capture_output=True,
                            cwd=args.repository, timeout=remaining)
                        result = json.loads(response.stdout) if response.returncode == 0 else {"status": "worker_error"}
                    except subprocess.TimeoutExpired:
                        result = {"status": "timeout"}
                evidence["results"][arm] = result
                output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        print(json.dumps({"case_id": row["id"], "changed": changed, "results": evidence["results"]},
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        try:
            print(json.dumps(worker(json.load(sys.stdin)), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps({"status": "error", "error": type(exc).__name__, "detail": str(exc)}))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--repository", type=Path, required=True)
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--trace", type=Path, action="append")
        source.add_argument("--selection", type=Path)
        source.add_argument("--saved-inputs", type=Path)
        source.add_argument("--batch", type=Path)
        parser.add_argument("--case-id", type=int, action="append")
        parser.add_argument("--recall", type=Path)
        parser.add_argument("--reference", type=Path)
        parser.add_argument("--selector-thinking", choices=("disabled", "enabled"), default="disabled")
        parser.add_argument("--selector-group-size", type=int)
        parser.add_argument("--selector-context-turns", type=int)
        parser.add_argument("--comparison", choices=("context_overlap", "ranked_friend", "incoming_turn", "recalled_fit", "recalled_wording", "generation_model"), default="context_overlap")
        parser.add_argument("--generation-model", action="append")
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--keep-context", type=int, default=3)
        parser.add_argument("--arm", choices=("both", "baseline", "candidate"), default="both")
        parser.add_argument("--timeout", type=float, default=20)
        parser.add_argument("--total-seconds", type=float, default=85)
        args = parser.parse_args()
        if args.batch:
            if not args.case_id:
                parser.error("--batch requires --case-id")
            if args.comparison == "generation_model" and not args.generation_model:
                parser.error("generation model comparison requires --generation-model")
            if args.comparison in ("recalled_fit", "recalled_wording") and args.recall is None:
                parser.error("saved recall comparison requires --recall containing the original batch recall")
            if (args.reference or args.selector_thinking == "enabled") and args.comparison != "recalled_wording":
                parser.error("thinking comparison requires --comparison recalled_wording")
            if args.selector_thinking == "enabled" and args.reference is None:
                parser.error("thinking comparison requires --reference to reuse unchanged selections")
            if args.selector_group_size is not None and (args.selector_group_size <= 3
                    or args.comparison != "recalled_wording" or args.reference is None
                    or args.selector_thinking != "disabled"):
                parser.error("grouped comparison requires size >3, recalled_wording, reference and disabled thinking")
            if args.selector_context_turns is not None and (args.selector_context_turns <= 0
                    or args.comparison != "recalled_wording" or args.reference is None
                    or args.selector_thinking != "disabled" or args.selector_group_size is not None):
                parser.error("context comparison requires positive turns, recalled_wording, reference and unchanged thinking/grouping")
            command = [str(args.repository / ".venv/bin/python"), str(Path(__file__).resolve()), "--worker"]
            payload = {key: str(value.resolve()) if isinstance(value, Path) else value for key, value in vars(args).items()}
            payload["case_ids"] = args.case_id
            subprocess.run(command, input=json.dumps(payload), text=True, check=True, cwd=args.repository)
        elif args.saved_inputs:
            run_saved(args)
        elif args.selection:
            run_selected(args)
        else:
            run(args)
