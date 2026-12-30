"""Run DH under its own src package; stdout is reserved for the bridge."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from copy import copy
from functools import partial
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import time
import traceback

from dotenv import load_dotenv

import dh_profile
import pipeline_log
from exposure_guard import _RecordingClient, capture_generation
from sent_ledger import SentReplyLedger


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def bind_raw_chat_ids(runtime):
    inputs = getattr(runtime, 'inputs', None)
    binding = getattr(inputs, 'self_account_binding', None)
    if binding is None:
        return
    mapping = inputs._source_chats
    aliases = {}
    for canonicals in mapping.values():
        for canonical in canonicals:
            kind, account, raw = canonical.split(':', 2)
            if (kind in ('group', 'private') and account == binding['account']
                    and raw and raw not in mapping):
                aliases.setdefault(raw, set()).add(canonical)
    inputs._source_chats = {**mapping, **aliases}
    encoded = json.dumps({key: sorted(value) for key, value in aliases.items()}, sort_keys=True)
    runtime.binding = {**runtime.binding, 'raw_chat_ids': dict(
        policy='bound_account_raw_chat_id_v1', account=binding['account'], count=len(aliases),
        sha256=hashlib.sha256(encoded.encode()).hexdigest())}


@contextmanager
def request_trace(directory, runtime, request, *, kind="draft"):
    if directory is None:
        yield None
        return
    from src.infrastructure.tracing import CaseTrace
    trace = CaseTrace(Path(directory), {"case_id": request["request_id"]},
        dict(kind=kind, data_ref=runtime.binding["data"],
             candidate_ref=runtime.binding["generator"], cache={"enabled": False}))
    try:
        with trace.operation("generation" if kind == "draft" else kind, kind, 0, request), pipeline_log.capture_native():
            yield trace.ref
    except BaseException:
        trace.finish("failed")
        raise
    else:
        trace.finish("complete")


def review_client(runtime, request, prefetch, config_key="review_model_config"):
    config = request.get(config_key)
    if config is None:
        return runtime.generator._llm[request["client"]]
    if not request.get("trace_dir") or request["review"].get("parallel", True) or prefetch is not None:
        raise ValueError("模型配置覆盖仅支持独立的串行审查追踪")
    if config_key == "context_model_config" and (request.get("review_model_config") is not None
            or request["review"].get("direct_context")):
        raise ValueError("上下文模型覆盖不能与整次模型覆盖或直接原文审查混用")
    from src.infrastructure.config import load_settings
    from src.llm import ChatClient
    return ChatClient(load_settings(), config)


def truncated_review_client(client, deadline, error):
    from src.llm import LLMError
    if type(error) is not LLMError:
        return None
    if isinstance(client, _RecordingClient):
        client = client._client
    limit = f"max_tokens={client._max_tokens}"
    if str(error) not in (f"{client.model_name} 输出被 {limit} 截断",
                          f"{client.model_name} 思考已用满 {limit}，未生成回复"):
        return None
    remaining = deadline - time.monotonic() - 2
    if remaining <= 0:
        return None
    retry = copy(client)
    retry._timeout = min(client._timeout, remaining)
    retry._max_retries = 0
    return retry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    runtime = None
    ledger = None
    snapshot = None
    lookup = None
    judges = {}
    pool = ThreadPoolExecutor(max_workers=2)
    pending = active = None
    pending_review = None
    pending_local = None
    outstanding = ()
    try:
        line = sys.stdin.buffer.readline(16 * 1024 * 1024 + 1)
        if len(line) > 16 * 1024 * 1024 or not line.endswith(b"\n"):
            raise ValueError("DH worker 初始化输入超过协议限制或不完整")
        initialization = json.loads(line)
        if (not isinstance(initialization, dict) or initialization.get("operation") != "initialize"
                or initialization.get("protocol") != 1 or not isinstance(initialization.get("config"), dict)):
            raise ValueError("DH worker 初始化协议不符")
        config = initialization["config"]
        fields = {"instance", "instances_root", "env_file", "settings_file", "generator", "data",
                  "sent_replies_db", "sent_replies_history_db", "source_chat_ids", "online_lookup", "review_client"}
        if set(config) != fields or any(not isinstance(config[key], str) or not config[key].strip()
                for key in ("instance", "instances_root", "env_file")):
            raise ValueError("DH worker 初始化配置不符")
        if config["review_client"] is not None and config["review_client"] not in ("private", "group"):
            raise ValueError("DH worker 审核客户端不符")
        vars(args).update(config)
        for key in ("sent_replies_db", "sent_replies_history_db"):
            if getattr(args, key) is not None:
                setattr(args, key, Path(getattr(args, key)))
        for key in tuple(os.environ):
            if key.startswith("DH_"):
                del os.environ[key]
        load_dotenv(args.env_file, override=True)
        os.environ.update(DH_INSTANCE=args.instance, DH_INSTANCES_ROOT=args.instances_root,
                          DH_ENV_FILE=args.env_file)
        if args.settings_file is not None:
            os.environ["DH_SETTINGS_FILE"] = args.settings_file
        sys.path.insert(0, str(args.repository.resolve()))
        with redirect_stdout(sys.stderr):
            from src.generator.draft import DraftRuntime
            from src.review import ContextPrefetch, ReviewPrefetch, review_replies
            from online_lookup import OnlineLookupBackground
            options = {}
            if args.generator is not None:
                options['generator_ref'] = args.generator
            if args.data is not None:
                options['data_ref'] = args.data
            if args.sent_replies_db is not None:
                options['sent_replies'] = []
            runtime = DraftRuntime(args.instance, **options)
            bind_raw_chat_ids(runtime)
            if args.sent_replies_db is not None:
                ledger = SentReplyLedger(args.sent_replies_db, args.source_chat_ids,
                    history_database=args.sent_replies_history_db, history_sources=runtime.inputs.sources)
                runtime.update_sent_replies(ledger.read())
            bound_pipeline = "reply_pipeline" in runtime.binding
            legacy_wiki = None
            wiki_config = (args.online_lookup or {}).pop("legacy_wiki", None)
            if bound_pipeline:
                aliases = {}
                mapping = ledger.mapping if ledger is not None else args.source_chat_ids
                for local, raw in (mapping or {}).items():
                    aliases.setdefault(raw, []).append(local)
                database = args.sent_replies_history_db
                if "online_snapshot" in runtime.binding:
                    from snapshot_history import SnapshotHistory
                    snapshot = SnapshotHistory(runtime.inputs.sources.directory / "search.sqlite",
                                               database, runtime.binding["online_snapshot"]["source_id"])
                    database = snapshot.path
                providers = {}
                if wiki_config:
                    from legacy_wiki import LegacyWiki
                    background = runtime.generator.pipeline.background
                    legacy_wiki = LegacyWiki(background.library, **wiki_config)
                    background.library = legacy_wiki
                    if "peer_profiles" in legacy_wiki.binding:
                        providers["peer_lookup"] = legacy_wiki.peer_context
                    runtime.binding = dict(runtime.binding, legacy_wiki=legacy_wiki.binding)
                    logging.info("旧 Wiki 已载入，页数=%s", legacy_wiki.binding["pages"])
                runtime.generator.pipeline.bind_sources(database=database,
                    aliases=aliases, sent_index=runtime.inputs._sent_reply_index, **providers)
            elif args.online_lookup is not None:
                if wiki_config:
                    logging.warning("当前生成器无绑定回复流水线，未加载 legacy_wiki")
                if args.sent_replies_history_db is None:
                    raise ValueError("线上检索要求明确聊天记录数据库")
                identity = getattr(getattr(runtime.generator, '_builder', None), 'identity', None)
                lookup = OnlineLookupBackground(runtime.generator._background,
                    args.sent_replies_history_db, args.online_lookup,
                    self_name=identity.name if identity is not None else None,
                    review_client=runtime.generator._llm[args.review_client] if args.review_client else None,
                    sent_reply_index=getattr(getattr(runtime, 'inputs', None), '_sent_reply_index', None),
                    source_chat_ids=ledger.mapping if ledger is not None else args.source_chat_ids)
                runtime.generator._background = lookup
                runtime.binding = {**runtime.binding, 'online_lookup': lookup.binding}
            try:
                dh_profile.install(namespace="src")
            except (ModuleNotFoundError, AttributeError):
                logging.getLogger(__name__).warning("DH 计时模块与当前源码不兼容，跳过埋点", exc_info=True)
        emit(dict(type="ready", protocol=1, binding=runtime.binding,
                  source=str(Path(sys.modules[DraftRuntime.__module__].__file__).resolve()),
                  client_identity={key: client.cache_identity() for key, client in runtime.generator._llm.items()
                                   if hasattr(client, "cache_identity")},
                  models={key: client.model_name for key, client in runtime.generator._llm.items()}))
        # JEV 单稿审核常驻预热：模型在后台加载，避免首条草稿冷启动超时
        try:
            if bound_pipeline:
                runtime.generator.pipeline.guard.warm()
            else:
                from src.review.pointwise import preheat
                preheat()
        except Exception:
            logging.getLogger(__name__).warning("JEV 预热失败，首条草稿可能走兜底审核", exc_info=True)
        while line := sys.stdin.buffer.readline(16 * 1024 * 1024 + 1):
            request = None
            try:
                if len(line) > 16 * 1024 * 1024 or not line.endswith(b"\n"):
                    # 消费掉本行剩余字节直到换行符，重新对齐协议流，
                    # 避免后续 readline 读到半行垃圾而连锁失败
                    while True:
                        chunk = sys.stdin.buffer.readline(16 * 1024 * 1024 + 1)
                        if not chunk or chunk.endswith(b"\n"):
                            break
                    raise ValueError("DH worker 输入超过协议限制")
                request = json.loads(line)
                if bound_pipeline and request.get("operation") == "draft":
                    if legacy_wiki is not None:
                        legacy_wiki.room_id = (request.get("review") or {}).get("legacy_wiki_id")
                    live = (request.get("review") or {}).get("live_review")
                    if live is not None and live != runtime.binding.get("live_review"):
                        pipeline = runtime.generator.pipeline
                        pipeline.guard = copy(pipeline.guard)
                        pipeline.guard.threshold = live["threshold"]
                        runtime.binding = dict(runtime.binding, live_review=live)
                early_review, pending_review = pending_review, None
                local_review, pending_local = pending_local, None
                with pipeline_log.bind(request.get("pipeline_context")), \
                        pipeline_log.step("worker." + request["operation"],
                                          dict(request=request, binding=runtime.binding)) as record, \
                        pipeline_log.capture_native(), redirect_stdout(sys.stderr):
                    if request["operation"] == "draft":
                        if snapshot is not None:
                            snapshot.refresh()
                        if ledger is not None:
                            evidence = ledger.read()
                            if evidence:
                                runtime.update_sent_replies(evidence)
                        pending = None
                        review = None if bound_pipeline else request.get("review")
                        candidate = None
                        reviewer = None
                        if review is not None and review.get("overlap"):
                            if (lookup is not None and not request.get("trace_dir")
                                    and request["request"]["input"].get("kind") == "observed"
                                    and all(task.done() for task in outstanding)):
                                if review.get("production_review"):
                                    try:
                                        from src.review.pointwise import select
                                    except ImportError:
                                        logging.warning("DH 单稿审核不可用，沿用双审")
                                    else:
                                        reviewer = select(trace=pipeline_log)
                                if reviewer is None:
                                    candidate = ReviewPrefetch(pool, runtime.generator._llm[review["client"]],
                                        request["request"]["input"], review["target_indices"], trace=pipeline_log)
                                    lookup.start_review = candidate.start
                        elif review is not None and (active is None or active.future is None or active.future.done()):
                            pending = active = ContextPrefetch(pool, runtime.generator._llm[review["client"]],
                                request["request"]["input"], review["target_indices"], trace=pipeline_log)
                        dh_profile.begin(request["request"]["request_id"])
                        try:
                            if lookup is not None and "draft_deadline" in request and not request.get("trace_dir"):
                                lookup.retry_information = partial(
                                    truncated_review_client, deadline=request["draft_deadline"])
                            with request_trace(request.get("trace_dir"), runtime, request["request"]) as trace_ref:
                                if bound_pipeline:
                                    result = runtime.draft(request["request"])
                                    messages = []
                                else:
                                    with capture_generation(runtime.generator._llm,
                                            on_messages=pending.start if pending is not None else None) as messages:
                                        result = runtime.draft(request["request"])
                            if trace_ref is not None:
                                result["trace_ref"] = trace_ref
                            result["generation_messages"] = messages
                            if lookup is not None and lookup.generation_messages:
                                result["generation_messages"] = lookup.generation_messages
                                result["lookup_calls"] = lookup.calls
                                result["recalled_lookup_calls"] = lookup.recalled_calls
                                result["information_reviews"] = lookup.information_reviews
                                result["selected_reply_scene"] = lookup.selected_reply_scene
                                if (reviewer is not None and lookup.information_reviews
                                        and lookup.information_reviews[-1]["decision"] == "accept"):
                                    pending_local = (reviewer, request["request"]["input"], result["replies"])
                                if (candidate is not None and candidate.started is not None
                                        and len(lookup.information_reviews) == 1
                                        and lookup.information_reviews[0]["decision"] == "accept"
                                        and lookup.information_reviews[0]["replies"] == result["replies"]):
                                    pending_review = candidate
                                    result["review_started"] = candidate.started
                        except Exception:
                            # draft 失败：取消预取并清空引用，避免陈旧 future 占住单线程池
                            if pending is not None and pending.future is not None:
                                pending.future.cancel()
                            pending = active = None
                            raise
                        finally:
                            if lookup is not None:
                                lookup.retry_information = None
                            if candidate is not None:
                                lookup.start_review = None
                                outstanding = candidate.futures
                                if pending_review is None:
                                    for task in outstanding:
                                        task.cancel()
                            dh_profile.finish()
                    elif request["operation"] == "chat":
                        result = runtime.generator._llm[request["client"]].chat(
                            request["messages"], **request["kwargs"])
                    elif request["operation"] == "review":
                        if bound_pipeline:
                            raise ValueError("已绑定生成器内审核，禁止额外审核覆盖结果")
                        prefetch, pending = pending, None
                        client = review_client(runtime, request, prefetch)
                        review_options = {"early_review": early_review}
                        if "review_deadline" in request:
                            review_options["retry_client"] = partial(
                                truncated_review_client, client, request["review_deadline"])
                        if request.get("context_model_config") is not None:
                            review_options["context_client"] = review_client(
                                runtime, request, prefetch, "context_model_config")
                        with request_trace(request.get("trace_dir"), runtime,
                                dict(request_id=request.get("trace_case_id", request["id"]),
                                     review=request["review"]), kind="review") as trace_ref:
                            body = request["review"]
                            result = None
                            if (local_review is not None and trace_ref is None and body.get("direct_context")
                                    and body.get("parallel") and body.get("generation_messages")
                                    and not body.get("prompt_overrides")
                                    and local_review[1:] == (body["online_input"], body["replies"])):
                                result = local_review[0].review(body["online_input"], body["replies"], trace=pipeline_log)
                            if result is None:
                                result = review_replies(client, **body, prefetch=prefetch,
                                                        trace=pipeline_log, **review_options)
                        if trace_ref is not None:
                            result["trace_ref"] = trace_ref
                        if request.get("review_model_config") is not None:
                            result["client_identity"] = client.cache_identity()
                        if "context_client" in review_options:
                            result["context_review"]["client_identity"] = review_options["context_client"].cache_identity()
                    elif request["operation"] == "score":
                        from src.infrastructure.config import load_settings, sha256_file, valid_name
                        from src.iteration.versions import judge_dir
                        from src.judge.judge import build_judge

                        if "judge_ref" in request:
                            info = judge_dir(valid_name(request["judge_ref"]))
                        else:
                            from src.iteration.versions import current_judge
                            info = current_judge("production")
                        judge_ref = info["id"]
                        config_sha256 = sha256_file(info["dir"] / "config.json")
                        result = record.result = dict(judge_ref=judge_ref, config_sha256=config_sha256)
                        if judge_ref not in judges:
                            judges[judge_ref] = (config_sha256, build_judge(load_settings(), info))
                        loaded_sha256, judge = judges[judge_ref]
                        if loaded_sha256 != config_sha256:
                            raise ValueError("Judge 配置在评分期间变化")
                        result["identified_ai"] = judge.is_ai(request["case"], request["replies"])
                        result["last_verdict"] = getattr(judge, "last_verdict", None)
                    else:
                        raise ValueError("未知 DH worker 操作")
                    record.result = result
                emit(dict(id=request["id"], result=result))
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                emit(dict(type="error", id=request.get("id") if isinstance(request, dict) else None,
                          error=type(exc).__name__))
        return 0
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        emit(dict(type="error", error=type(exc).__name__))
        return 1
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        if snapshot is not None:
            snapshot.close()
        if runtime is not None:
            with redirect_stdout(sys.stderr):
                runtime.close()


if __name__ == "__main__":
    raise SystemExit(main())
