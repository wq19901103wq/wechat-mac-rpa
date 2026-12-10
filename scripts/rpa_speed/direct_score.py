"""Offline draft scoring shared by formal comparisons and benchmarks."""

import logging
import time


def score_replies(runner, client, case, replies, judge_sha):
    scored = client._runtime.call("score", judge_ref=runner.JUDGE, case=case, replies=replies)
    if (scored["judge_ref"] != runner.JUDGE or scored["config_sha256"] != judge_sha
            or type(scored["identified_ai"]) is not bool or scored["last_verdict"] is None):
        raise ValueError("Judge 返回无效评分或版本不符")
    return scored


def score_draft(runner, client, case, number, judge_sha):
    online = runner.observed_input(case, client.source_chat_ids)
    result = dict(case_id=case["case_id"], number=number, chat_type=case["chat_type"], sent=False)
    stage = "draft"
    request_error = None
    log = runner.pipeline_log
    with log.step("fixed_replay", dict(case_id=case["case_id"], input=online,
            dataset_cutoff=case["input_cutoff"]["timestamp"], direct_score=True), tick_id=number) as trace:
        result["trace_id"] = trace.identity["trace_id"]
        started = time.monotonic()
        try:
            result["draft"] = client.draft(online, keep_worker_on_request_error=True)
            replies = result["draft"]["replies"]
            if replies:
                stage = "score"
                scored = score_replies(runner, client, case, replies, judge_sha)
                result.update(score=scored, status="scored")
            else:
                result["status"] = "silence"
        except Exception as exc:
            if isinstance(exc, runner.dh_runtime.WorkerRequestError):
                request_error = exc
            result.update(status=stage + "_error", error=dict(type=type(exc).__name__, message=str(exc)))
            logging.exception("Case %s failed at %s", case["case_id"], stage)
        if stage == "draft":
            log.note("score", dict(reason=result["status"]), status="skipped")
        result["seconds"] = round(time.monotonic() - started, 3)
        trace.result = {key: value for key, value in result.items() if key != "draft"}
    rows = runner.trace_steps(result["trace_id"])
    if result["status"].endswith("_error"):
        runtime = client._runtime
        process = runtime._process if runtime is not None else None
        reuse = (request_error is not None and process is not None and process.poll() is None
                 and runner.can_reuse_worker(rows, stage, request_error.remote_type, process.pid))
        result["worker_recovery"] = dict(action="keep" if reuse else "restart",
                                         pid=process.pid if process is not None else None)
        with log.bind(trace.identity):
            log.note("worker.recovery", dict(**result["worker_recovery"], stage=stage))
        rows = runner.trace_steps(result["trace_id"])
    runner.write(runner.OUT / "steps" / f"{number:04}-{result['trace_id']}.jsonl", rows, lines=True)
    web = [call for call in result.get("draft", {}).get("lookup_calls", [])
           if call["name"] in {"web_search", "browse_url"}]
    result["web"] = ("missing" if any(call["result"].get("error") for call in web) else
                     "archived" if web else "unused")
    return result
