"""Measure 2 and 16 offline RPA lanes against the same historical cases."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import fcntl
import json
import logging
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from threading import Lock
import time
from types import SimpleNamespace

from direct_score import score_draft
from offline_settings import CACHE_KEYS, load_settings
from shared_workers import SPEED, SharedWorker, shared_worker_close, start_shared_index

SCRIPTS = Path(__file__).resolve().parent
OUT = SPEED
sys.path.insert(0, str(OUT.parent / "rpa-g0245-ab"))
import resume

experiment = resume.experiment
runner = experiment.runner
FORMAL = OUT.parent / "rpa-g0245-formal"
SOURCE = experiment.FORMAL
ARMS = {"base": experiment.BASE, "candidate": experiment.CANDIDATE}
PROMPT = OUT / "online_information_review.md"
DATABASE = OUT / "inputs.json"
SAMPLE_KEYS = ("numbers", "dataset_sha256", "judge_sha256", "prompt_sha256")
SHARED_LANES = {"shared2": 2, "shared16": 16, "shared16-retry": 16}
SHARED_MODES = ("shared", *SHARED_LANES)
EXTRA_RULE = "实际交代的具体经历、行程安排、现实操作、他人情况须有依据。"
REPLACEMENT = "检查具体经历、行程安排、现实操作和他人情况时，只有能指出与已知材料的具体冲突（含主体错位）才据此退回。缺乏记录、来源或独立证实本身应放行。"


class OfflineParser(argparse.ArgumentParser):
    def add_argument(self, *args, **kwargs):
        if args == ("--workers",):
            kwargs.pop("choices", None)
        return super().add_argument(*args, **kwargs)


def prepare():
    config = runner.load_digital_human_config()
    spec = experiment.prepare(config)
    databases, stamps = resume.verified_history(config)
    source_prompt = SOURCE / "snapshot/prompts-online_information_review.md"
    text = source_prompt.read_text()
    assert text.count(EXTRA_RULE) == 1
    revised = text.replace(EXTRA_RULE, REPLACEMENT)
    if PROMPT.exists():
        assert PROMPT.read_text() == revised
    else:
        PROMPT.write_text(revised)
    candidates = []
    for through in (250, 500, 750):
        for row in experiment.read(FORMAL / f"checkpoint-{through:04}.json")["rows"]:
            if row["status"] == "paired" and row["base"]["status"] == row["candidate"]["status"] == "scored":
                candidates.append(row["number"])
    size = 16
    assert len(candidates) >= size
    numbers = [candidates[(2 * index + 1) * len(candidates) // (2 * size)] for index in range(size)]
    binding = {}
    for arm in ARMS:
        saved = experiment.read(FORMAL / arm / "binding.json")
        assert saved["binding"]["online_lookup"]["review_sha256"] == runner.sha(source_prompt)
        saved["binding"]["online_lookup"]["review_sha256"] = runner.sha(PROMPT)
        binding[arm] = saved
    inputs = dict(numbers=numbers, databases=databases, stamps=stamps, binding=binding,
                  dataset_sha256=runner.DATASET_SHA, judge_sha256=spec["judge_sha256"],
                  historical_eligible=len(candidates), prompt_sha256=runner.sha(PROMPT))
    if DATABASE.exists():
        assert experiment.read(DATABASE) == inputs
    else:
        runner.write(DATABASE, inputs)
    print(f"Prepared {size} cases from {len(candidates)} historical scored pairs: {numbers}", flush=True)


def frozen_dataset(inputs):
    dataset = SOURCE / "snapshot/fixed_test.jsonl"
    assert runner.sha(dataset) == inputs["dataset_sha256"]
    return [json.loads(line) for line in dataset.read_text().splitlines()]


def speed_inputs(development=False):
    inputs = experiment.read(DATABASE)
    if not development:
        return inputs, frozen_dataset(inputs)
    path = OUT.parent / "rpa-g0245-base/snapshot/fixed_test.jsonl"
    digest = runner.sha(path)
    other = OUT.parent / "rpa-g0245-candidate/snapshot/fixed_test.jsonl"
    assert runner.sha(other) == digest
    cases = [json.loads(line) for line in path.read_text().splitlines()]
    binding = experiment.read(OUT.parent / "rpa-g0245-ab/spec.json")
    assert [case["case_id"] for case in cases] == binding["smoke_ids"] + binding["development_ids"]
    assert inputs["judge_sha256"] == binding["judge_sha256"]
    development_cases = cases[len(binding["smoke_ids"]):]
    numbers = []
    for kind, size in (("group", 6), ("private", 2)):
        candidates = [number for number, case in enumerate(development_cases, len(binding["smoke_ids"]) + 1)
                      if case["chat_type"] == kind]
        assert len(candidates) >= size
        numbers.extend(candidates[(2 * index + 1) * len(candidates) // (2 * size)] for index in range(size))
    return {**inputs, "dataset_sha256": digest, "numbers": sorted(numbers)}, cases


def judge_preparation():
    inputs = experiment.read(DATABASE)
    config = runner.load_digital_human_config()
    cases = frozen_dataset(inputs)
    spec = dict(config=config, judge_ref=runner.JUDGE, judge_sha=inputs["judge_sha256"],
                cases=[cases[number - 1] for number in inputs["numbers"]])
    probe = subprocess.run(
        [str(config["repository"] / ".venv/bin/python"), "-B", "-u",
         str(SCRIPTS / "shared_workers.py"), "judge-preparation"],
        input=json.dumps(spec, default=str), text=True, check=True, cwd=config["repository"],
        stdout=subprocess.PIPE)
    receipt = OUT / f"judge-preparation-disk-{time.time_ns()}.json"
    result = json.loads(probe.stdout.splitlines()[-1])
    runner.write(receipt, result)
    print(receipt, flush=True)


def judge_replay(compare_independent, compare_seals, compare_wiki, output):
    inputs, cases = speed_inputs(development=bool(output))
    archive = OUT / (output or "shared16-retry")
    if output:
        start = experiment.read(archive / "start.json")
        assert start["development"] and start["sample"] == {k: inputs[k] for k in SAMPLE_KEYS}
        assert any(archive.glob("summary.json")) or any(archive.glob("resume-*/summary.json"))
        for arm, expected in inputs["binding"].items():
            assert experiment.read(archive / arm / "binding.json") == expected
            for number in inputs["numbers"]:
                row = experiment.read(archive / arm / "results" / f"{number:04}.json")
                assert row["number"] == number and row["case_id"] == cases[number - 1]["case_id"]
    config = runner.load_digital_human_config()
    modes = ["shared"]
    if compare_wiki:
        modes.append("shared_wiki")
    if compare_seals:
        modes.insert(0, "independent_seals")
    if compare_independent:
        modes.append("independent")
    results = {}
    for mode in modes:
        spec = dict(config=config, judge_sha=inputs["judge_sha256"], judge_ref=runner.JUDGE,
                    archive=archive, numbers=inputs["numbers"],
                    reuse=mode != "independent", reuse_seal=mode in {"shared", "shared_wiki"},
                    reuse_knowledge=mode == "shared_wiki")
        print(f"Replaying saved scores with {mode} Judge preparation", flush=True)
        process = subprocess.run(
            [str(config["repository"] / ".venv/bin/python"), "-B", str(SCRIPTS / "judge_replay.py")],
            input=json.dumps(spec, default=str), text=True, check=True, cwd=config["repository"],
            stdout=subprocess.PIPE)
        results[mode] = json.loads(process.stdout.splitlines()[-1])
        results[mode]["dataset_sha256"] = inputs["dataset_sha256"]
        results[mode]["scripts_sha256"] = {
            name: runner.sha(SCRIPTS / name) for name in ("benchmark.py", "judge_replay.py", "shared_workers.py")
        }
        print(json.dumps(results[mode]["by_arm"]), flush=True)
        if not results[mode]["passed"]:
            break
    receipt = OUT / f"judge-replay-{time.time_ns()}.json"
    runner.write(receipt, results)
    print(receipt, flush=True)
    return len(results) == len(modes) and all(result["passed"] for result in results.values())


def run_arm(mode, arm, address=None, resume_run=False, preflight=False, output=None):
    out = OUT / (output or mode) / arm
    start = experiment.read(out.parent / "start.json")
    inputs, cases = speed_inputs(start.get("development", False))
    direct_score = start.get("direct_score", False)
    if direct_score and not address:
        raise RuntimeError("Direct scoring needs the shared worker broker")
    if not direct_score:
        assert runner.sha(PROMPT) == inputs["prompt_sha256"]
    assert experiment.db_stamps(inputs["databases"]) == inputs["stamps"]
    expected = inputs["binding"][arm]
    if resume_run and out.exists():
        assert (out / "isolated_worker.py").resolve() == OUT / "isolated_worker.py"
        assert experiment.read(out / "binding.json") == expected
    else:
        out.mkdir(parents=True)
        (out / "isolated_worker.py").symlink_to(OUT / "isolated_worker.py")
        runner.write(out / "binding.json", expected)
    selected = set(inputs["numbers"])
    lock = Lock()
    original_replay = runner.replay

    def freeze(config):
        config.update(generator_ref=ARMS[arm], sent_replies_history_db=experiment.HISTORY)
        return cases, inputs["judge_sha256"]

    def subset(items, start):
        return ((number, case) for number, case in enumerate(items, start) if number in selected)

    def replay(client, case, number, judge_sha):
        if direct_score:
            result = score_draft(runner, client, case, number, judge_sha)
        else:
            actual = dict(binding=client.binding, source=client._runtime.source,
                          client_identity=client._runtime.client_identity)
            assert actual == expected
            assert experiment.db_stamps(inputs["databases"]) == inputs["stamps"]
            result = original_replay(client, case, number, judge_sha)
            assert experiment.db_stamps(inputs["databases"]) == inputs["stamps"]
            if "draft" in result:
                assert result["draft"]["binding"]["online_lookup"]["review_sha256"] == inputs["prompt_sha256"]
        sample = {key: result[key] for key in ("number", "status", "seconds", "trace_id", "web")}
        sample["finished_monotonic"] = time.monotonic()
        with lock, (out / "attempts.jsonl").open("a") as log:
            log.write(json.dumps(sample) + "\n")
        return result

    runner.OUT, runner.GENERATOR, runner.freeze, runner.replay = out, ARMS[arm], freeze, replay
    lanes = start.get("lanes", SHARED_LANES["shared16"]) // 2
    sys.argv = [sys.argv[0], "--workers", str(lanes), "--limit", str(max(selected))]
    with ExitStack() as patches:
        patches.enter_context(runner.patch.object(runner, "argparse", SimpleNamespace(ArgumentParser=OfflineParser)))
        patches.enter_context(runner.patch.object(runner, "enumerate", subset, create=True))
        patches.enter_context(runner.patch.object(runner, "can_reuse_worker", experiment.can_reuse_worker))
        if address:
            patches.enter_context(runner.patch.object(runner.dh_runtime.subprocess, "Popen",
                                                      lambda *a, **kw: SharedWorker(address, *a, **kw)))
            patches.enter_context(shared_worker_close(runner.dh_runtime.WorkerRuntime))
        if preflight:
            config = runner.load_digital_human_config()
            freeze(config)
            os.environ["WECHAT_REPLY_TRACE_DB"] = str(Path(address).parent / f"{arm}-trace.db")
            logging.basicConfig(level=logging.INFO)
            spawn = runner.dh_runtime.subprocess.Popen

            def launch(command, **kwargs):
                assert Path(command[2]) == runner.ROOT / "src/reply/dh_worker.py"
                return spawn([*command[:2], str(out / "isolated_worker.py"), *command[3:]], **kwargs)

            patches.enter_context(runner.patch.object(runner.dh_runtime.subprocess, "Popen", launch))

            def start(_):
                client = runner.DigitalHumanDraftClient(**config)
                stack = ExitStack()
                stack.enter_context(client)
                return client, stack

            with ThreadPoolExecutor(max_workers=lanes) as pool:
                futures = [pool.submit(start, i) for i in range(lanes)]
            errors = []
            for future in futures:
                try:
                    client, stack = future.result()
                    patches.enter_context(stack)
                    assert dict(binding=client.binding, source=client._runtime.source,
                                client_identity=client._runtime.client_identity) == expected
                except Exception as exc:
                    errors.append(exc)
            if errors:
                raise errors[0]
            print(f"{arm}: {lanes} frozen worker bindings verified", flush=True)
            return 0
        return runner.main()


def attempt_profile(arm, offset):
    log = arm / "attempts.jsonl"
    if not log.is_file():
        return {}
    with log.open("rb") as stream:
        stream.seek(offset)
        attempts = [json.loads(line) for line in stream if line.strip()]
    stages = {"case": [attempt["seconds"] for attempt in attempts]} if attempts else {}
    model_events = Counter()
    failed_model_events = Counter()
    llm_retries = 0
    missing_traces = 0
    for attempt in attempts:
        trace = arm / "steps" / f"{attempt['number']:04}-{attempt['trace_id']}.jsonl"
        if not trace.is_file():
            missing_traces += 1
            continue
        with trace.open() as steps:
            for line in steps:
                step = json.loads(line)
                kind = step["kind"]
                if step["status"] == "skipped":
                    continue
                if kind in ("llm", "codex"):
                    model_events[kind] += 1
                    if step["status"] != "ok":
                        failed_model_events[kind] += 1
                    if kind == "llm" and (step["request"] or {}).get("attempt", 1) > 1:
                        llm_retries += 1
                if step["ended_at"] is not None:
                    stages.setdefault(kind, []).append(step["ended_at"] - step["started_at"])
    timings = {}
    for kind, seconds in sorted(stages.items()):
        seconds.sort()
        timings[kind] = dict(count=len(seconds), p50=round(median(seconds), 3),
                             p90=round(seconds[math.ceil(0.9 * len(seconds)) - 1], 3),
                             max=round(seconds[-1], 3))
    statuses = Counter(row["status"] for row in attempts)
    cases = Counter(row["number"] for row in attempts)
    return dict(recorded_attempts=len(attempts), attempt_statuses=dict(statuses),
                repeats_in_segment=len(attempts) - len(cases), missing_traces=missing_traces,
                model_events=dict(model_events), failed_model_events=dict(failed_model_events),
                llm_retries=llm_retries, step_seconds=timings)


def run_mode(mode, resume_run=False, preflight=False, output=None, *, reuse_judge=True, development=False):
    folder = OUT / (output or mode)
    if not resume_run:
        folder.mkdir(mode=0o700)
    with (folder / "benchmark.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run_segment(folder, mode, resume_run, preflight, output, reuse_judge, development)


def run_segment(folder, mode, resume_run, preflight, output, reuse_judge, development):
    shared = mode in SHARED_MODES
    if resume_run:
        previous = experiment.read(folder / "start.json")
        development = previous.get("development", False)
    inputs, _ = speed_inputs(development)
    sample = {key: inputs[key] for key in SAMPLE_KEYS}
    if resume_run:
        lanes = previous.get("lanes", SHARED_LANES["shared16"])
        assert previous.get("sample", sample) == sample
        cache = {key: previous.get(key, False) for key in CACHE_KEYS}
        direct_score = previous.get("direct_score", False)
        for arm in ARMS:
            if (path := folder / arm / "run.lock").is_file():
                with path.open("r") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        statuses = {"scored", "blocked", "silence"}
        if not preflight and all(path.is_file() and experiment.read(path)["status"] in statuses
                                 for arm in ARMS for number in inputs["numbers"]
                                 for path in [folder / arm / "results" / f"{number:04}.json"]):
            print(f"All selected cases are already saved; {folder}", flush=True)
            return True
        label = "preflight" if preflight else "resume"
        segment = folder / f"{label}-{time.time_ns()}"
        segment.mkdir(mode=0o700)
    else:
        segment = folder
        settings = load_settings() if shared else {}
        lanes = (2 * settings["workers_per_arm"] if mode == "shared" else
                 SHARED_LANES[mode] if shared else int(mode))
        cache = {key: shared and reuse_judge and settings[key] for key in CACHE_KEYS}
        direct_score = shared
    reused = {}
    offsets = {}
    for arm in ARMS:
        rows = [experiment.read(path) for path in (folder / arm / "results").glob("*.json")]
        reused[arm] = sum(row["status"] == "scored" for row in rows)
        log = folder / arm / "attempts.jsonl"
        offsets[arm] = log.stat().st_size if log.is_file() else 0
    started = time.monotonic()
    runner.write(segment / "start.json", dict(started_monotonic=started, started_epoch=time.time(),
                                              attempt_offsets=offsets, **cache,
                                              direct_score=direct_score, lanes=lanes,
                                              development=development, sample=sample))
    print(f"{lanes} lanes started", flush=True)
    processes = {}
    with ExitStack() as logs:
        address, broker = start_shared_index(
            segment, logs, runner.load_digital_human_config(), inputs["binding"],
            judge_ref=runner.JUDGE, judge_sha=inputs["judge_sha256"], **cache) if shared else (None, None)
        for arm in ARMS:
            log = logs.enter_context((segment / f"{arm}.log").open("w"))
            processes[arm] = subprocess.Popen(
                [sys.executable, "-B", "-u", __file__, mode, arm, *([address] if address else []),
                 *(["--resume"] if resume_run else []), *(["--preflight"] if preflight else []),
                 *(["--output", output] if output else [])],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        exits = {arm: child.wait() for arm, child in processes.items()}
        broker_exit = broker.poll() if broker is not None else None
    finished = time.monotonic()
    if preflight:
        print(f"Preflight {exits} ({finished - started:.1f}s); {segment}", flush=True)
        return broker_exit is None and all(code == 0 for code in exits.values())
    by_arm = {}
    for arm in ARMS:
        results = folder / arm / "results"
        rows = [experiment.read(path) for number in inputs["numbers"]
                if (path := results / f"{number:04}.json").is_file()]
        counts = Counter(row["status"] for row in rows)
        by_arm[arm] = dict(statuses=dict(counts), results=len(rows),
                           successful_scores=counts["scored"], exit_code=exits[arm],
                           profile=attempt_profile(folder / arm, offsets[arm]))
    total = sum(entry["successful_scores"] for entry in by_arm.values())
    new_scores = total - sum(reused.values())
    result = dict(lanes=lanes, direct_score=direct_score, sample=sample, by_arm=by_arm,
                  successful_scores=total, wall_seconds=finished - started,
                  scores_per_hour=new_scores * 3600 / (finished - started))
    if resume_run:
        result.update(reused_scores=reused, new_scores=new_scores)
    if shared:
        result.update(cache)
        result["broker_exit"] = broker_exit
        result["shared_index"] = experiment.read(segment / "shared-index.json")
        result["wall_after_index_seconds"] = finished - result["shared_index"]["ready_monotonic"]
        profile = segment / "judge-preparation-profile.json"
        if profile.is_file():
            result["judge_preparation"] = experiment.read(profile)["metrics"]
    runner.write(segment / "summary.json", result)
    print(f"Scored {total}/{len(inputs['numbers']) * len(ARMS)}; "
          f"{result['scores_per_hour']:.1f} new scores/hour; {segment / 'summary.json'}", flush=True)
    return broker_exit is None and all(entry["results"] == len(inputs["numbers"]) and entry["exit_code"] == 0
               and set(entry["statuses"]) <= {"scored", "blocked", "silence"} for entry in by_arm.values())


def main():
    os.umask(0o077)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "judge-preparation", "judge-replay", "run", "2", "16",
                                         *SHARED_MODES))
    parser.add_argument("arm", choices=ARMS, nargs="?")
    parser.add_argument("address", nargs="?")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--output", help="result directory name for a shared run")
    parser.add_argument("--development", action="store_true",
                        help="use eight frozen development cases per arm, including group and private chats")
    parser.add_argument("--no-judge-reuse", action="store_true",
                        help="measure independent Judge preparation with the same shared reply index")
    parser.add_argument("--compare-independent", action="store_true",
                        help="also replay with independent preparation (judge-replay only)")
    parser.add_argument("--compare-seals", action="store_true",
                        help="compare independent and shared Judge seals with the same Wiki preparation")
    parser.add_argument("--compare-wiki", action="store_true",
                        help="compare reloading and sharing parsed Wiki data with the same Judge seal")
    args = parser.parse_args()
    output_modes = (*SHARED_MODES, "judge-replay")
    if args.output and (args.mode not in output_modes
                        or not args.output.replace("-", "").isalnum()):
        parser.error("--output needs a shared mode or judge-replay and a name with only letters, numbers or hyphens")
    if args.development and (args.mode not in output_modes or not args.output):
        parser.error("--development needs a shared mode or judge-replay with --output")
    if args.arm:
        return run_arm(args.mode, args.arm, args.address, args.resume, args.preflight, args.output)
    if args.resume and args.mode != "shared16-retry" and not args.output:
        parser.error("--resume needs shared16-retry or an existing shared run --output")
    if args.preflight and not args.resume:
        parser.error("--preflight requires --resume")
    if args.no_judge_reuse and (args.mode != "shared16" or not args.output or args.resume):
        parser.error("--no-judge-reuse requires a new shared16 --output")
    if (args.compare_independent or args.compare_seals or args.compare_wiki) and args.mode != "judge-replay":
        parser.error("replay comparison options require judge-replay")
    if args.mode == "prepare":
        prepare()
        return 0
    if args.mode == "judge-preparation":
        judge_preparation()
        return 0
    if args.mode == "judge-replay":
        if bool(args.output) != args.development or args.resume:
            parser.error("judge-replay uses --output with --development, without --resume")
        return 0 if judge_replay(args.compare_independent, args.compare_seals, args.compare_wiki, args.output) else 1
    if args.mode == "run":
        return 0 if run_mode("16") and run_mode("2") else 1
    return 0 if run_mode(args.mode, args.resume, args.preflight, args.output,
                         reuse_judge=not args.no_judge_reuse, development=args.development) else 1


if __name__ == "__main__":
    sys.exit(main())
