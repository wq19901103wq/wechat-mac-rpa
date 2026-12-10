"""Run the offline worker protocol on threads sharing an approved recall pool."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import ContextVar
from copy import copy
import faulthandler
import fcntl
from functools import wraps
from importlib import import_module
import json
import os
from pathlib import Path
import resource
import runpy
import select
from shutil import copyfile
import signal
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import traceback
from types import FunctionType, MappingProxyType, SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SPEED = ROOT / "data/reply-quality-20261124/rpa-speed-20261201"
WORKER = SPEED / "isolated_worker.py"
SPEED_REVIEW = SPEED / "online_information_review.md"
FROZEN = WORKER.parent.parent / "formal-rpa-baseline"
FRAME = struct.Struct("!i")
TRACE_PATH = ContextVar("offline_trace_path")


def wiki_writer_running(path):
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        return False
    with stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


class SharedWorker:
    """The stdio and lifecycle interface consumed by WorkerRuntime."""

    def __init__(self, address, command, *, worker=WORKER, **kwargs):
        assert command[3] == "--repository"
        assert Path(command[2]).resolve() == worker
        self.control = socket.socket(socket.AF_UNIX)
        self.returncode = None
        pipes = [os.pipe() for _ in range(3)]
        child_fds = (pipes[0][0], pipes[1][1], pipes[2][1])
        self.stdin, self.stdout, self.stderr = (
            os.fdopen(fd, mode) for fd, mode in
            zip((pipes[0][1], pipes[1][0], pipes[2][0]), ("wb", "rb", "rb")))
        try:
            self.control.settimeout(15)
            self.control.connect(address)
            trace = os.environ["WECHAT_REPLY_TRACE_DB"]
            socket.send_fds(self.control, [os.fsencode(trace)], child_fds)
            self.pid = FRAME.unpack(self.control.recv(FRAME.size, socket.MSG_WAITALL))[0]
            self.control.settimeout(None)
        except BaseException:
            self.control.close()
            for stream in (self.stdin, self.stdout, self.stderr):
                stream.close()
            raise
        finally:
            for fd in child_fds:
                os.close(fd)

    def wait(self, timeout=None):
        if self.returncode is None:
            if not select.select([self.control], [], [], timeout)[0]:
                raise subprocess.TimeoutExpired("shared offline worker", timeout)
            response = self.control.recv(FRAME.size, socket.MSG_WAITALL)
            self.control.close()
            self.returncode = FRAME.unpack(response)[0] if response else 1
        return self.returncode

    def poll(self):
        try:
            return self.wait(timeout=0)
        except subprocess.TimeoutExpired:
            return None

    def close(self):
        self.stdin.close()
        try:
            self.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.control.close()
            self.returncode = 1


def shared_worker_close(runtime_class):
    close = runtime_class.close

    def close_runtime(runtime):
        if isinstance(runtime._process, SharedWorker):
            process, runtime._process = runtime._process, None
            process.close()
        else:
            close(runtime)

    return patch.object(runtime_class, "close", close_runtime)


def start_shared_index(folder, resources, config, binding, *, judge_ref, judge_sha, reuse_judge,
                       reuse_judge_seal, reuse_knowledge, reuse_delivery, review_prompt=SPEED_REVIEW):
    address = str(Path(resources.enter_context(TemporaryDirectory(prefix="rpa-index-", dir="/tmp"))) / "worker")
    repository = Path(config["repository"])
    log = resources.enter_context((folder / "shared-index.log").open("w"))
    broker = subprocess.Popen(
        [str(repository / ".venv/bin/python"), "-X", "faulthandler", "-B", "-u",
         str(Path(__file__).resolve()), address, str(folder)],
        stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, cwd=repository,
        env={**os.environ, "OMP_NUM_THREADS": "1"}, start_new_session=True)

    def close():
        if broker.poll() is None:
            broker.terminate()
        broker.wait()

    resources.callback(close)
    with broker.stdin:
        spec = dict(config=config, binding=binding, reuse_judge=reuse_judge,
                    frozen_judge=[judge_ref, judge_sha] if reuse_judge_seal else None,
                    reuse_knowledge=reuse_knowledge, reuse_delivery=reuse_delivery,
                    review_prompt=review_prompt, parent_pid=os.getpid())
        broker.stdin.write(json.dumps(spec, default=str).encode())
    deadline = time.monotonic() + config["timeout"]
    while not (folder / "shared-index.json").exists():
        if broker.poll() is not None:
            raise RuntimeError(f"Shared index exited {broker.returncode}; see {log.name}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Shared index did not start; see {log.name}")
        time.sleep(0.25)
    return address, broker


def configure(config):
    repository = Path(config["repository"])
    sys.path[:0] = [str(repository), str(ROOT / "src/reply"), str(FROZEN)]
    from dotenv import load_dotenv

    for key in tuple(os.environ):
        if key.startswith("DH_"):
            del os.environ[key]
    load_dotenv(config["env_file"], override=True)
    os.environ.update(DH_INSTANCE=config["instance"], DH_INSTANCES_ROOT=config["instances_root"],
                      DH_ENV_FILE=config["env_file"])
    if config.get("settings_file"):
        os.environ["DH_SETTINGS_FILE"] = config["settings_file"]
    from src.iteration import versions
    versions.switch_instance(config["instance"])
    return repository


def install_frozen_adapters(repository, review_prompt=SPEED_REVIEW):
    import online_lookup

    production_worker = ROOT / "src/reply/dh_worker.py"
    run_path = runpy.run_path

    def load_adapters(path, **kwargs):
        if Path(path) == production_worker:
            return None
        return run_path(path, **kwargs)

    if review_prompt is not None:
        online_lookup._REVIEW = Path(review_prompt)
    with patch.object(sys, "argv", [str(WORKER), "--repository", str(repository)]), \
            patch.dict(os.environ, WECHAT_REPLY_TRACE_DB=str(WORKER.with_name("unused.db"))), \
            patch.object(runpy, "run_path", load_adapters):
        run_path(str(FROZEN / "isolated_worker.py"))


@contextmanager
def judge_preparation(repository, profile, *, reuse=True, reference_records=None, frozen_judge=None,
                      reuse_knowledge=False):
    from src.data.history import sources as history_sources
    from src.data.history.sources import Message
    from src.iteration import versions
    from src.iteration.materials import seals
    from src.judge import background
    from src.share import versions as shares
    from src.share.memory import wiki_lookup

    lookup = wiki_lookup.WikiLookup
    assert Path(wiki_lookup.__file__).resolve() == repository / "src/share/memory/wiki_lookup.py"
    assert background.WikiLookup is lookup
    prepared = {}
    lock = threading.Lock()

    def measured(original, name):
        @wraps(original)
        def call(*args, **kwargs):
            with profile.span(name):
                return original(*args, **kwargs)
        return call

    def prepare_lookup(path, sources):
        if getattr(sources, "_disk_reader", None) is None:
            return lookup(path, sources)
        signature = wiki_lookup.stamp(path)
        knowledge = json.loads(path.read_text())
        wanted = {entry.get("message_id") for entry in knowledge.get("evidence", {}).values()
                  if entry.get("kind") == "raw_message"}
        chat_order = {chat: position for position, chat in enumerate(sources.chats)}
        sources.check()
        records = {}
        with sources.files[0].open() as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                identity = row["message_id"]
                if identity in wanted:
                    chat = row["chat_id"]
                    previous = records.get(identity)
                    if previous is None or chat_order[chat] >= chat_order[previous[0]]:
                        message = Message(*(row.get(field) for field in Message._fields))
                        records[identity] = chat, message
        current = lookup(path, sources, knowledge=knowledge, source_records=records)
        if current.signature != signature:
            raise wiki_lookup.ConfigError("运行中 Share 内容发生变化")
        return current

    def open_lookup(path, sources):
        if reference_records is not None:
            return lookup(path, sources, source_records=reference_records)
        if not reuse:
            with profile.span("wiki_lookup_scan"):
                return lookup(path, sources)
        key = (path, sources)
        previous = prepared.get(key)
        if previous is None:
            with lock:
                previous = prepared.get(key)
                if previous is None:
                    with profile.span("wiki_lookup_scan"):
                        first = prepare_lookup(path, sources)
                        first.records = MappingProxyType(first.records)
                        prepared[key] = first
                    return first
        with profile.span("wiki_lookup_reuse"):
            previous.check()
            knowledge = previous.knowledge if reuse_knowledge else None
            current = lookup(path, sources, knowledge=knowledge, source_records=previous.records)
            previous.check()
            return current

    with ExitStack() as stack:
        stack.enter_context(patch.object(background, "WikiLookup", open_lookup))
        for owner, name, metric in (
                (versions, "judge_dir", "judge_version_load"),
                (shares, "_files", "share_hash_files"),
                (history_sources, "load", "judge_history_load"),
                (seals.MaterialSeal, "__init__", "material_seal_capture")):
            stack.enter_context(patch.object(owner, name, measured(getattr(owner, name), metric)))
        if reuse and frozen_judge is not None:
            from src.infrastructure.config import ConfigError, sha256_file
            from src.judge.scoring import citation_runtime

            judge_ref, judge_sha = frozen_judge
            judge_directory = versions.JUDGE_ROOT / judge_ref
            capture = citation_runtime.MaterialSeal
            assert capture is seals.MaterialSeal
            seal = None
            seal_lock = threading.Lock()

            def open_seal(directory):
                nonlocal seal
                if directory != judge_directory:
                    return capture(directory)
                with seal_lock:
                    if seal is None:
                        captured = capture(directory)
                        if sha256_file(directory / "config.json") != judge_sha:
                            raise ConfigError("离线测速 Judge 与冻结配置不符")
                        captured.check()
                        seal = captured
                        return seal
                with profile.span("material_seal_reuse"):
                    seal.check()
                    return seal

            stack.enter_context(patch.object(citation_runtime, "MaterialSeal", open_seal))
        yield


def probe_judge_preparation(config, judge_ref, judge_sha, cases):
    repository = configure(config)
    from src.generator import draft

    install_frozen_adapters(repository)
    with draft.online_history_transport():
        return compare_judge_preparation(repository, judge_ref, judge_sha, cases)


def compare_judge_preparation(repository, judge_ref, judge_sha, cases):
    from src.data.history import sources as history
    from src.infrastructure.config import ConfigError, sha256_file
    from src.iteration import versions
    from src.iteration.transport_profile import TransportProfile
    from src.judge import background as judge_background
    from src.judge.features.citation_features import compatible_config
    from src.share.memory import wiki_lookup

    info = versions.judge_dir(judge_ref)
    assert sha256_file(info["dir"] / "config.json") == judge_sha
    policy = compatible_config(info["config"])
    sources = history.load(versions.data_version_dir(policy["background"]["data_version"]))
    assert getattr(sources, "_disk_reader", None) is not None

    def require_rejection(module, path, error, bind):
        stamp = module.stamp
        with patch.object(module, "stamp", side_effect=lambda current: () if current == path else stamp(current)):
            try:
                bind()
            except error:
                return
        raise AssertionError(f"Shared Judge preparation accepted a changed {path.name}")

    reference_started = time.monotonic()
    reference = judge_background.Background(policy)
    reference_seconds = time.monotonic() - reference_started
    assert reference.sources is sources

    def measure(reuse, *, reference_records=None):
        profile = TransportProfile(os.devnull, {})

        def query(case):
            with profile.span("judge_background_prepare"):
                background = judge_background.Background(policy)
            assert background.sources is sources
            with profile.span("judge_background_query"):
                return history.digest(background.query(case)), background.wiki

        gate = threading.Barrier(len(cases))

        def lane(case):
            gate.wait()
            return query(case)

        with judge_preparation(repository, profile, reuse=reuse, reference_records=reference_records), \
                ThreadPoolExecutor(max_workers=len(cases)) as pool:
            started = time.monotonic()
            outputs = list(pool.map(lane, cases))
            wall = time.monotonic() - started
            metrics = profile.metrics
            if reuse:
                lookup = outputs[0][1]
                assert lookup.records == reference.wiki.records
                assert all(item.records is lookup.records for _, item in outputs)

                def bind():
                    return judge_background.WikiLookup(lookup.path, sources)

                require_rejection(wiki_lookup, lookup.path, ConfigError, bind)
                require_rejection(history, sources.files[0], history.HistoryError, bind)
        return [digest for digest, _ in outputs], dict(wall_seconds=wall, metrics=metrics)

    before, legacy_projection = measure(False, reference_records=reference.wiki.records)
    after, shared = measure(True)
    assert before == after
    assert shared["metrics"]["wiki_lookup_scan"]["count"] == 1
    assert shared["metrics"]["wiki_lookup_reuse"]["count"] == len(cases) - 1
    return dict(lanes=len(cases), history="offline_disk_offsets", identical_backgrounds=len(after),
                identical_source_records=len(reference.wiki.records), changed_inputs_rejected=True,
                legacy_single_prepare_seconds=reference_seconds, legacy_projection=legacy_projection,
                shared=shared)


@contextmanager
def cached_wiki_delivery(profile):
    from src.share.wiki import wiki_delivery

    inspect = wiki_delivery.inspect
    checked = wiki_delivery._checked
    lock = threading.Lock()
    verified = None

    def inspect_with_cache(batches, *, cache=None, selected_jobs=None):
        nonlocal verified
        if cache is not None or selected_jobs is None:
            return inspect(batches, cache=cache, selected_jobs=selected_jobs)
        with lock:
            if verified is None:
                initial = {}
                with profile.span("wiki_delivery_cache_prepare"):
                    result = inspect(batches, cache=initial, selected_jobs=selected_jobs)
                verified = initial
                return result
        with profile.span("wiki_delivery_cache_reuse"):
            return inspect(batches, cache=verified.copy(), selected_jobs=selected_jobs)

    def check_expected_path(batch, job, saved, cache):
        # A reused projection must still match the current path of a reused job.
        source = Path(saved["knowledge"])
        expected = Path(job.get("reuse", {}).get("path") or Path(job["output"]) / "content/knowledge.json")
        if source.resolve() != expected.resolve():
            raise ValueError("completed knowledge path changed")
        return checked(batch, job, saved, cache)

    with patch.object(wiki_delivery, "inspect", inspect_with_cache), \
            patch.object(wiki_delivery, "_checked", check_expected_path):
        yield


@contextmanager
def prepare(config, expected, profile, *, receipt_dir, reuse_judge, frozen_judge,
            reuse_knowledge, reuse_delivery, review_prompt):
    repository = configure(config)
    from src import tracing
    from src.data import online_history
    from src.data.history.sources import digest, load
    from src.data.sent_replies import SentReplyIndex
    from src.generator import disk_history, draft
    from src.generator.fewshot import recall_engines
    from src.generator.fewshot.shared_history import PinnedRetriever
    from src.iteration import versions
    from src.iteration.materials import validation
    from src.iteration.pack_transport import initialize_generation_workers
    from src.share import library
    from src.share.memory import wiki_library
    from src.share.wiki import wiki_batch

    import pipeline_log
    from trace_access import trace_lock

    bindings = [arm["binding"] for arm in expected.values()]
    parents = {versions.load_generator(binding["generator"])["config"]["data_version"]
               for binding in bindings}
    assert len(parents) == 1
    parent = versions.data_version_dir(parents.pop())
    effective = versions.data_version_dir(config["data_ref"])
    assert all(b["parent_data"] == parent.name and b["data"] == effective.name for b in bindings)
    pool_path = effective / "fewshot_pool.jsonl"
    database, index_target = disk_history.database, recall_engines.index_target
    receipt_path = validation.receipt_path

    def offline_receipt_path(data_ref, directories, role):
        source, key = receipt_path(data_ref, directories, role)
        target = receipt_dir / source.name
        if not target.exists() and source.is_file() and not source.is_symlink():
            copyfile(source, target)
        return target, key

    writer = pipeline_log._write
    install_frozen_adapters(repository, review_prompt)

    class TraceEnvironment:
        @staticmethod
        def get(key, default=None):
            if key == "WECHAT_REPLY_TRACE_DB":
                return str(TRACE_PATH.get())
            return os.environ.get(key, default)

    trace_write = FunctionType(writer.__code__, {**writer.__globals__, "os": SimpleNamespace(
        environ=TraceEnvironment(), O_CREAT=os.O_CREAT, O_WRONLY=os.O_WRONLY, open=os.open, close=os.close)})

    def write_step(sql, parameters):
        with trace_lock(TRACE_PATH.get()):
            trace_write(sql, parameters)

    pipeline_log._write = write_step
    try:
        with draft.online_history_transport(), draft.evidence_watch_transport(
                draft.runtime, draft.sources, draft.seals, request_owner=draft.ReplyGenerator,
                tracing=tracing), patch.object(validation, "receipt_path", offline_receipt_path), \
                validation.verified_materials(profile=profile):
            parent_sources = load(parent)
            effective_sources = online_history.load(effective, parent_sources)
            assert all(b["sources_sha256"] == digest(effective_sources.hashes) for b in bindings)
            frozen = {str(effective / name): effective_sources.hashes[name]
                      for name in ("fewshot_pool.jsonl", "report.json")}
            session = PinnedRetriever(draft.open_online_session, pool_path, frozen)
            assert session.online_inputs.sources is effective_sources
            print(f"Shared reply index ready: examples={len(session.pool.rows)}, "
                  f"engine={type(session._engine.original).__name__}", flush=True)

            def source(directory, supplied_parent):
                assert Path(directory).resolve() == effective and supplied_parent is parent_sources
                effective_sources.check()
                return effective_sources

            def open_session(*, path, **options):
                assert Path(path).resolve() == pool_path and not options
                pinned = object.__new__(type(session))
                pinned.__dict__.update(session.__dict__)
                pinned._original = retriever = copy(session._original)
                retriever.online_inputs = inputs = copy(session.online_inputs)
                inputs._bot_rows, inputs._bot_messages = set(), set()
                inputs._sender_messages, inputs._group_usage = {}, {}
                retriever._engine = type(session._engine)(session._engine.original, inputs)
                pinned.close = lambda: None
                return pinned

            build_library = wiki_library.WikiLibrary
            require_library = library.require_library
            libraries = {}
            library_lock = threading.Lock()

            def admit_library(path):
                with profile.span("wiki_delivery_admission"):
                    return require_library(path)

            def open_library(admission, sources, account, *, include_quote_addresses=False,
                             self_profile_path=None):
                key = (admission, id(sources), account, include_quote_addresses, self_profile_path)
                with library_lock:
                    if key not in libraries:
                        started = time.monotonic()
                        libraries[key] = build_library(
                            admission, sources, account, include_quote_addresses=include_quote_addresses,
                            self_profile_path=self_profile_path)
                        print(f"Shared Wiki index ready: builds={len(libraries)}, "
                              f"seconds={time.monotonic() - started:.2f}", flush=True)
                    return libraries[key]

            inputs_type = type(session.online_inputs)
            bind_account = inputs_type.bind_self_account
            sender_indexes = {}
            sender_lock = threading.Lock()

            def bind_shared_account(inputs, account, *, sender_history=False):
                if not sender_history:
                    return bind_account(inputs, account)
                assert inputs.sources is effective_sources
                with sender_lock:
                    build_index = account not in sender_indexes
                    started = time.monotonic()
                    bind_account(inputs, account, sender_history=build_index)
                    if build_index:
                        sender_indexes[account] = MappingProxyType({
                            key: tuple(rows) for key, rows in inputs._sender_messages.items()})
                        print(f"Shared sender history ready: builds={len(sender_indexes)}, "
                              f"seconds={time.monotonic() - started:.2f}", flush=True)
                    inputs._sender_messages = sender_indexes[account]

            with judge_preparation(repository, profile, reuse=reuse_judge, frozen_judge=frozen_judge,
                                   reuse_knowledge=reuse_knowledge), \
                    (cached_wiki_delivery(profile) if reuse_delivery else nullcontext()), \
                    patch.object(draft, "online_history_transport", nullcontext), \
                    patch.object(draft, "evidence_watch_transport", lambda *args, **kwargs: nullcontext()), \
                    patch.object(validation, "verified_materials", nullcontext), \
                    patch.object(draft, "open_online_session", open_session), \
                    patch.object(online_history, "load", source), \
                    patch.object(inputs_type, "bind_self_account", bind_shared_account), \
                    patch.object(wiki_batch, "locked", wiki_writer_running), \
                    patch.object(library, "require_library", admit_library), \
                    patch.object(wiki_library, "WikiLibrary", open_library):
                import dh_worker
                build_ledger = dh_worker.SentReplyLedger
                ledgers = {}
                ledger_lock = threading.Lock()
                match_history = SentReplyIndex.match_history
                initial_matches = {}
                match_lock = threading.Lock()

                def match_shared_history(index, chats, source_chats, already_matched=()):
                    if not index.sends or already_matched or chats is not effective_sources.chats:
                        return match_history(index, chats, source_chats, already_matched)
                    source_ids = {source for source, _, _ in index.sends}
                    key = (tuple(index.sends), frozenset(
                        (source, frozenset(source_chats.get(source, ()))) for source in source_ids))
                    with match_lock:
                        if key not in initial_matches:
                            started = time.monotonic()
                            initial_matches[key] = match_history(index, chats, source_chats, already_matched)
                            print(f"Shared sent reply matches ready: builds={len(initial_matches)}, "
                                  f"seconds={time.monotonic() - started:.2f}", flush=True)
                        return initial_matches[key]

                class FrozenLedger:
                    def __init__(self, database, mapping, *, history_database, history_sources):
                        assert history_sources is effective_sources
                        key = (database.resolve(), history_database.resolve(), tuple(sorted((mapping or {}).items())))
                        with ledger_lock:
                            if key not in ledgers:
                                started = time.monotonic()
                                ledger = build_ledger(database, mapping, history_database=history_database,
                                                      history_sources=history_sources)
                                for observation, identities in ledger.history.items():
                                    ledger.history[observation] = frozenset(identities)
                                ledger.history = MappingProxyType(ledger.history)
                                evidence = tuple(ledger.read())
                                ledgers[key] = ledger, evidence
                                print(f"Shared sent reply ledger ready: builds={len(ledgers)}, "
                                      f"records={len(evidence)}, seconds={time.monotonic() - started:.2f}", flush=True)
                            ledger, self.initial = ledgers[key]
                        self.ledger = copy(ledger)
                        self.ledger.mapping = self.mapping = ledger.mapping.copy()
                        self.ledger._frontier = ledger._frontier.copy()
                        self.ledger._pending = ledger._pending.copy()

                    def read(self):
                        if self.initial is None:
                            return self.ledger.read()
                        evidence, self.initial = self.initial, None
                        return [item.copy() for item in evidence]

                initialize_generation_workers()
                for name in ("history.sources", "judge.identity_channels"):
                    import_module(f"src.{name}")
                try:
                    with patch.object(dh_worker, "SentReplyLedger", FrozenLedger), \
                            patch.object(SentReplyIndex, "match_history", match_shared_history):
                        yield dh_worker
                finally:
                    session.close()
    finally:
        pipeline_log._write = writer
        disk_history.database = database
        recall_engines.index_target = index_target


def run_worker(control, trace, fds, repository, worker):
    TRACE_PATH.set(Path(os.fsdecode(trace)))
    with control, os.fdopen(fds[0], "rb") as stdin, \
            os.fdopen(fds[1], "w", encoding="utf-8") as stdout, \
            os.fdopen(fds[2], "w", encoding="utf-8") as stderr:
        control.sendall(FRAME.pack(os.getpid()))

        def emit(value):
            print(json.dumps(value, ensure_ascii=False, allow_nan=False), file=stdout, flush=True)

        lane_sys = SimpleNamespace(stdin=SimpleNamespace(buffer=stdin), stderr=stderr,
                                   path=list(sys.path), modules=sys.modules)
        lane_globals = {**vars(worker), "sys": lane_sys, "emit": emit, "redirect_stdout": nullcontext,
                        "os": SimpleNamespace(environ=dict(os.environ)),
                        "load_dotenv": lambda *args, **kwargs: None,
                        "dh_profile": SimpleNamespace(install=lambda **kw: None,
                                                      begin=lambda _: None, finish=lambda: None)}
        main = FunctionType(worker.main.__code__, lane_globals)
        code = 1
        try:
            # argparse consults real sys.argv; supply parameters without mutating it.
            class LaneParser(worker.argparse.ArgumentParser):
                def parse_args(self):
                    return super().parse_args(["--repository", repository])

            lane_globals["argparse"] = SimpleNamespace(ArgumentParser=LaneParser)
            code = main()
        except Exception:
            traceback.print_exc(file=stderr)
        finally:
            try:
                control.sendall(FRAME.pack(code))
            except OSError:
                pass


def serve(address, folder, config, expected, *, reuse_judge, frozen_judge, reuse_knowledge, reuse_delivery,
          review_prompt, parent_pid):
    sys.path.insert(0, config["repository"])
    from src.iteration.transport_profile import TransportProfile

    profile = TransportProfile(folder / "judge-preparation-profile.json", {
        "reuse_judge": reuse_judge, "reuse_judge_seal": frozen_judge is not None,
        "reuse_knowledge": reuse_knowledge, "reuse_delivery": reuse_delivery})
    threads = []

    def stop(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    started = time.monotonic()
    receipt_dir = folder / "material-validation"
    receipt_dir.mkdir()
    with prepare(config, expected, profile, receipt_dir=receipt_dir,
                 reuse_judge=reuse_judge, frozen_judge=frozen_judge, reuse_knowledge=reuse_knowledge,
                 reuse_delivery=reuse_delivery, review_prompt=review_prompt) as worker, \
            socket.socket(socket.AF_UNIX) as listener:
        listener.bind(address)
        listener.listen(32)
        listener.settimeout(0.2)
        (folder / "shared-index.json").write_text(json.dumps(
            dict(prepare_seconds=time.monotonic() - started, ready_monotonic=time.monotonic())))
        try:
            while os.getppid() == parent_pid:
                try:
                    control, _ = listener.accept()
                except socket.timeout:
                    continue
                control.settimeout(5)
                fds = []
                try:
                    trace, fds, flags, _ = socket.recv_fds(control, 4096, 3)
                    if len(fds) != 3 or flags & socket.MSG_CTRUNC:
                        raise ValueError("worker launch did not provide all standard streams")
                    thread = threading.Thread(target=run_worker, args=(control, trace, fds,
                                              config["repository"], worker), daemon=True)
                    thread.start()
                    threads = [previous for previous in threads if previous.is_alive()]
                    threads.append(thread)
                except (OSError, ValueError):
                    control.close()
                    for fd in fds:
                        os.close(fd)
        finally:
            for thread in threads:
                thread.join(timeout=2)
            profile.flush("stopped" if any(thread.is_alive() for thread in threads) else "ok")
            print(f"Shared worker peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} bytes", flush=True)


if __name__ == "__main__":
    spec = json.load(sys.stdin)
    if sys.argv[1:] == ["judge-preparation"]:
        print(json.dumps(probe_judge_preparation(**spec)))
    else:
        address, folder = sys.argv[1:]
        serve(address, Path(folder), spec["config"], spec["binding"], reuse_judge=spec["reuse_judge"],
              frozen_judge=spec.get("frozen_judge"), reuse_knowledge=spec.get("reuse_knowledge", False),
              reuse_delivery=spec.get("reuse_delivery", False),
              review_prompt=spec.get("review_prompt", SPEED_REVIEW),
              parent_pid=spec.get("parent_pid", os.getppid()))
