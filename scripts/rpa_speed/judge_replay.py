"""Compare Judge preparation modes using saved model responses."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import sys
from threading import Barrier, Lock
import time
import traceback
from unittest.mock import patch

from shared_workers import configure, install_frozen_adapters, judge_preparation


def load_scores(archive, arm, numbers, source_hashes):
    scores = []
    for number in numbers:
        directory = archive / arm
        result_path = directory / "results" / f"{number:04}.json"
        result_bytes = result_path.read_bytes()
        source_hashes[str(result_path.relative_to(archive))] = sha256(result_bytes).hexdigest()
        row = json.loads(result_bytes)
        if row["status"] != "scored":
            continue
        path = directory / "steps" / f"{number:04}-{row['trace_id']}.jsonl"
        step_bytes = path.read_bytes()
        source_hashes[str(path.relative_to(archive))] = sha256(step_bytes).hexdigest()
        steps = [json.loads(line) for line in step_bytes.splitlines()]
        request, = [step for step in steps if step["kind"] == "worker.score"]
        mapping, = [step["result"] for step in steps if step["kind"] == "blind_mapping"]
        calls = [step for step in steps if step["kind"] == "codex"]
        assert request["status"] == "ok" and request["result"] == row["score"]
        assert mapping["human_option"] in ("A", "B")
        assert calls and all(step["status"] == "ok" and step["result"]["exit_code"] == 0
                             for step in calls)
        scores.append((number, row["chat_type"], request["request"]["request"], row["score"],
                       mapping["human_option"] == "B", calls))
    return scores


def replay(config, judge_sha, judge_ref, archive, numbers, reuse, reuse_seal, reuse_knowledge=False):
    repository = configure(config)
    from src.data.history import sources
    from src.generator import draft
    from src.infrastructure import cache
    from src.infrastructure.config import ConfigError, load_settings, sha256_file
    from src.iteration.pack_transport import initialize_generation_workers
    from src.iteration.transport_profile import TransportProfile
    from src.iteration import versions
    from src.judge import codex_transport, corrected
    from src.judge.judge import build_judge
    from src.judge.scoring import citation_runtime

    source_hashes = {}
    samples = {arm: load_scores(Path(archive), arm, numbers, source_hashes) for arm in ("base", "candidate")}
    assert all(samples.values()), "Replay needs at least one saved score per arm"
    lane_rows = [(arm, rows[i::8]) for arm, rows in samples.items() for i in range(min(8, len(rows)))]
    install_frozen_adapters(repository)
    initialize_generation_workers()
    for name in ("history.sources", "judge.identity_channels"):
        import_module(f"src.{name}")
    codex_transport.install()
    profile = TransportProfile(os.devnull, {"reuse_judge": reuse})
    current = ContextVar("archived_score")
    memo = cache.memo
    run = corrected.subprocess.run

    def archived_run(client, prompt, schema=None):
        swap, responses, lock = current.get()
        request = dict(prompt=prompt, schema=schema, config=client.config)
        with lock:
            index = next((i for i, step in enumerate(responses) if step["request"] == request), None)
            if index is None:
                raise AssertionError("Model request differs from the archived requests")
            return responses.pop(index)["result"]["text"]

    def fixed_order(layer, identity, produce, **kwargs):
        if layer == "blind_order":
            return current.get()[0]
        return memo(layer, identity, produce, **kwargs)

    def version_only(command, *args, **kwargs):
        if command != ["codex", "--version"]:
            raise AssertionError("Judge replay does not submit model requests")
        with profile.span("codex_version"):
            return run(command, *args, **kwargs)

    gate = Barrier(len(lane_rows))

    def lane(arm, rows):
        gate.wait()
        judge = None
        outcomes = []
        for number, chat_type, request, saved, swap, calls in rows:
            remaining = list(calls)
            token = current.set((swap, remaining, Lock()))
            outcome = dict(number=number, chat_type=chat_type, expected_calls=len(calls))
            try:
                assert request["judge_ref"] == judge_ref
                with profile.span("judge_binding"):
                    info = versions.judge_dir(judge_ref)
                    assert info["id"] == judge_ref and sha256_file(info["dir"] / "config.json") == judge_sha
                if judge is None:
                    with profile.span("judge_build"):
                        judge = build_judge(load_settings(), info)
                    assert type(judge.feature_client) is corrected.CodexJudgeClient
                with profile.span("judge_score"):
                    identified = judge.is_ai(request["case"], request["replies"])
                actual = dict(judge_ref=judge_ref, config_sha256=judge_sha, identified_ai=identified,
                              last_verdict=judge.last_verdict)
                outcome["identical"] = actual == saved and not remaining
            except Exception as exc:
                outcome.update(identical=False, error=type(exc).__name__,
                               frames=[f"{Path(frame.filename).name}:{frame.lineno}"
                                       for frame in traceback.extract_tb(exc.__traceback__)])
            finally:
                current.reset(token)
            outcome["replayed_calls"] = len(calls) - len(remaining)
            outcomes.append(outcome)
        return arm, outcomes

    frozen_judge = (judge_ref, judge_sha) if reuse_seal else None
    rejected_changes = []
    with draft.online_history_transport(), judge_preparation(
            repository, profile, reuse=reuse, frozen_judge=frozen_judge, reuse_knowledge=reuse_knowledge), \
            patch.object(corrected.CodexJudgeClient, "_run", archived_run), \
            patch.object(corrected.subprocess, "run", version_only), patch.object(cache, "memo", fixed_order), \
            ThreadPoolExecutor(max_workers=len(lane_rows)) as pool:
        started = time.monotonic()
        jobs = [pool.submit(lane, arm, rows) for arm, rows in lane_rows]
        outcomes = {arm: [] for arm in samples}
        for job in jobs:
            arm, rows = job.result()
            outcomes[arm].extend(rows)
        seconds = time.monotonic() - started
        metrics = profile.metrics
        if reuse_seal and all(row["identical"] for rows in outcomes.values() for row in rows):
            assert metrics["material_seal_capture"]["count"] == 1
            assert metrics["material_seal_reuse"]["count"] == len(lane_rows) - 1
            directory = versions.JUDGE_ROOT / judge_ref
            seal = citation_runtime.MaterialSeal(directory)
            stamp = sources.stamp
            for path in (directory / "config.json", next(iter(seal.evidence))):
                with patch.object(sources, "stamp", side_effect=lambda p: () if p == path else stamp(p)):
                    try:
                        citation_runtime.MaterialSeal(directory)
                    except ConfigError:
                        rejected_changes.append(path.name)
                    else:
                        raise AssertionError("Shared Judge seal accepted a changed stamp")
    by_arm = {}
    for arm, rows in outcomes.items():
        by_arm[arm] = dict(scores=len(rows), identical=sum(row["identical"] for row in rows),
                           chat_types=dict(Counter(row["chat_type"] for row in rows)),
                           replayed_calls=sum(row["replayed_calls"] for row in rows),
                           failures=[row for row in rows if not row["identical"]])
    return dict(passed=all(not arm["failures"] for arm in by_arm.values()), lanes=len(lane_rows),
                wall_seconds=seconds, by_arm=by_arm, metrics=metrics, rejected_changes=rejected_changes,
                archive=Path(archive).name, archive_sha256=source_hashes, numbers=numbers,
                judge_ref=judge_ref, judge_sha256=judge_sha)


if __name__ == "__main__":
    print(json.dumps(replay(**json.load(sys.stdin))))
