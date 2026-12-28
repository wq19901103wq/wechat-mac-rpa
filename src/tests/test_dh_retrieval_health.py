"""Synthetic tests for privacy-safe DH retrieval health logging (stdlib unittest)."""

from collections import Counter
import logging
import unittest
from unittest.mock import Mock

from src.reply.dh_runtime import WorkerRequestError, WorkerRuntime


def response(*, web=None, history=None, writer=True, cited="history"):
    sources = {k: dict(calls=0, hits=0, skipped=0, errors=0, to_writer=0)
               for k in ("web", "self", "history", "wiki", "browse")}
    sources["web"].update(web or {})
    sources["history"].update(history or {})
    return {"pipeline": {"retrieval": {"sources": sources,
            "writer_called": writer, "cited": cited}}}


class RetrievalHealthTests(unittest.TestCase):
    def setUp(self):
        self.runtime = WorkerRuntime.__new__(WorkerRuntime)
        self.runtime.timeout = 120
        self.runtime._retrieval_rounds = Counter()
        self.runtime.binding = {"reply_pipeline": {"retrieval_provider": "kimi-code-v1"}}
        records = self.records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append((record.levelno, record.getMessage()))

        self.handler = Capture()
        logging.getLogger("src.runtime.retrieval").addHandler(self.handler)

    def tearDown(self):
        logging.getLogger("src.runtime.retrieval").removeHandler(self.handler)

    def test_empty_web_alert_excludes_skips_and_resets_on_hit(self):
        skipped = {"calls": 1, "hits": 0, "errors": 0, "skipped": 1}
        empty = {"calls": 1, "hits": 0, "errors": 0, "skipped": 0}
        self.runtime._log_retrieval(response(web=skipped))
        self.assertEqual(self.runtime._retrieval_rounds["unknown", "empty"], 0)
        self.runtime._log_retrieval(response(web=empty))
        self.runtime._log_retrieval(response(web=empty))
        self.runtime._log_retrieval(response(web={"calls": 1, "hits": 1}))
        self.runtime._log_retrieval(response(web=empty))
        self.runtime._log_retrieval(response(web=skipped))
        self.runtime._log_retrieval(response(web=empty))
        self.runtime._log_retrieval(response(web=empty))
        warnings = [msg for level, msg in self.records if level >= logging.WARNING]
        self.assertEqual(warnings, ["DH retrieval web empty for 3 effective rounds kind=unknown"])

    def test_local_missing_writer_alert_and_recovery(self):
        hit = {"calls": 1, "hits": 1, "to_writer": 0}
        given = {"calls": 1, "hits": 1, "to_writer": 1}
        for _ in range(4):
            self.runtime._log_retrieval(response(history=hit))
        self.runtime._log_retrieval(response(history=given, web={"calls": 1, "hits": 1, "to_writer": 1}))
        for _ in range(5):
            self.runtime._log_retrieval(response(history=hit))
        warnings = [msg for level, msg in self.records if level >= logging.WARNING]
        self.assertEqual(warnings, ["DH retrieval local hits not passed to writer for 5 rounds kind=unknown"])

    def test_browse_skips_and_empty_bodies_warn_even_after_success(self):
        self.runtime._log_retrieval(
            response(web={"calls": 1, "hits": 1, "to_writer": 1}), "group")
        sources = {k: dict(calls=0, hits=0, skipped=0, errors=0, to_writer=0)
                   for k in ("web", "self", "history", "wiki", "browse")}
        sources["browse"] = {"calls": 4, "hits": 2, "skipped": 1, "errors": 0, "to_writer": 2}
        result = {"pipeline": {"retrieval": {"sources": sources, "writer_called": True}}}
        self.runtime._log_retrieval(result, "private")
        warnings = [msg for level, msg in self.records if level >= logging.WARNING]
        self.assertEqual(warnings, [
            "DH retrieval browse incomplete kind=private calls=4 skipped=1 errors=0 hits=2 empty=1"])

    def test_browse_all_calls_accounted_for_does_not_warn(self):
        result = response()
        result["pipeline"]["retrieval"]["sources"]["browse"] = {
            "calls": 3, "hits": 2, "skipped": 0, "errors": 1, "to_writer": 2}
        self.runtime._log_retrieval(result, "group")
        warnings = [msg for level, msg in self.records if level >= logging.WARNING]
        self.assertEqual(warnings, ["DH retrieval source error source=browse errors=1 kind=group"])

    def test_errors_warn_immediately_and_logs_only_whitelisted_values(self):
        self.runtime._log_retrieval(response(web={"calls": 1, "errors": 1, "error": "private secret"},
                                             cited="private secret"))
        self.assertTrue(any("source=web errors=1" in msg for level, msg in self.records
                            if level >= logging.WARNING))
        self.assertNotIn("private secret", " ".join(msg for _, msg in self.records))

    def test_base_silence_is_not_an_effective_round(self):
        self.runtime._retrieval_rounds["unknown", "empty"] = 2
        self.runtime._retrieval_rounds["unknown", "local"] = 4
        self.runtime._log_retrieval({"pipeline": {"stage": "base"}})
        self.assertEqual(self.runtime._retrieval_rounds["unknown", "empty"], 2)
        self.assertEqual(self.runtime._retrieval_rounds["unknown", "local"], 4)
        self.assertEqual(self.records, [])

    def test_external_and_internal_issues_remain_visible_on_reviewed_draft(self):
        result = response()
        result["pipeline"].update(decision="allow", stage="pointwise")
        result["pipeline"]["retrieval"]["issues"] = [
            dict(origin="external", stage="web_search", cause="http", http=429),
            dict(origin="internal", stage="filter", cause="invalid_action"),
            dict(origin="external", stage="revision", cause="access_denied", http=403),
            dict(origin="secret", stage="secret", cause="secret", http="secret")]
        self.runtime.call = Mock(return_value=result)
        self.assertIs(self.runtime.draft({"input": {"chat_type": "private"}}), result)
        messages = [msg for _, msg in self.records]
        self.assertIn("origin=external stage=web_search cause=http http=429", messages[0])
        self.assertIn("origin=internal stage=filter cause=invalid_action", messages[1])
        self.assertIn("origin=external stage=revision cause=access_denied http=403", messages[2])
        self.assertNotIn("secret", "".join(messages))

    def test_revision_evidence_issues_keep_their_cause(self):
        result = response()
        causes = ("quote_outside_excerpt", "unverified_evidence")
        result["pipeline"]["retrieval"]["issues"] = [
            dict(origin="internal", stage="revision", cause=cause) for cause in causes]
        self.runtime._log_retrieval(result)
        for cause in causes:
            self.assertTrue(any("cause=" + cause in line for _, line in self.records))

    def test_failed_request_without_pipeline_still_warns_and_raises(self):
        self.runtime.call = Mock(side_effect=WorkerRequestError("LLMError"))
        with self.assertRaises(WorkerRequestError):
            self.runtime.draft({"input": {}})
        self.assertIn("DH draft failed reason=LLMError", self.records[0][1])

    def test_filter_failure_and_missing_telemetry(self):
        hit = response(web={"calls": 1, "hits": 2})
        for _ in range(5):
            self.runtime._log_retrieval(hit)
        hit["pipeline"]["retrieval"]["filter_error"] = True
        self.runtime._log_retrieval(hit)
        self.runtime._log_retrieval({"pipeline": {"stage": "information"}})
        self.assertEqual([msg for _, msg in self.records], [
            "DH retrieval web hits not passed to writer for 5 rounds kind=unknown",
            "DH retrieval filter failed kind=unknown", "DH retrieval telemetry missing"])

    def test_interruption_identifies_stage_without_assuming_web_or_logging_payloads(self):
        result = response()
        result["pipeline"]["retrieval"]["filter_error"] = True
        for stage in ("investigate", "brief", "private secret"):
            result["pipeline"]["failed_stage"] = stage
            self.runtime._log_retrieval(result, "private")
        self.assertEqual([msg for _, msg in self.records], [
            f"DH retrieval pipeline interrupted stage={stage} kind=private writer_called=True"
            for stage in ("investigate", "brief", "unknown")])

    def test_group_hits_do_not_hide_private_search_disabled(self):
        for _ in range(10):
            self.runtime._log_retrieval(response(web={"calls": 1, "hits": 1, "to_writer": 1}), "group")
            self.runtime._log_retrieval(response(), "private")
        self.assertEqual([msg for _, msg in self.records],
                         ["DH retrieval no web queries in 10 drafting rounds kind=private"])

    def test_draft_observes_success_without_changing_return(self):
        result = response(web={"calls": 1, "errors": 1})
        self.runtime.call = Mock(return_value=result)
        returned = self.runtime.draft({"input": {"kind": "observed", "chat_type": "private"}})
        self.assertIs(returned, result)
        self.runtime.call.assert_called_once()
        self.assertIn("source=web errors=1 kind=private", self.records[0][1])
        del result["pipeline"]["retrieval"]["sources"]["web"]
        self.runtime.draft({"input": {"kind": "synthetic", "chat_type": "group"}})
        self.assertIn("invalid counters source=web kind=group", self.records[1][1])


if __name__ == "__main__":
    unittest.main()
