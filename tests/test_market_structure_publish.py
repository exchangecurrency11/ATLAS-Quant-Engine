"""Local-only regression coverage for market structure publication."""

from contextlib import redirect_stdout
from datetime import datetime, timezone
import errno
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError, URLError

import build_market_structure as builder
from scripts import market_structure_publish as publisher

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 1, 2, 0, 0, 1, tzinfo=timezone.utc).timestamp()


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


def snapshots(now):
    rows = [
        {"symbol": symbol, "interval": interval, "status": "READY",
         "closeTimeUTC": stamp(now // publisher.SECONDS[interval] * publisher.SECONDS[interval])}
        for symbol, interval in sorted(publisher.PAIRS)
    ]
    output = [
        {**row, "lastCloseTimeUTC": row["closeTimeUTC"]} for row in rows
    ]
    for row in rows:
        row.update(
            closedCandles=250, indicators={},
            candle=dict(open=10, high=11, low=9, close=10, volume=1, volumeChangePct=0),
        )
    return {"ok": True, "results": rows}, {"results": output}


def write_history():
    for interval, seconds in publisher.SECONDS.items():
        close = int(NOW // seconds) * seconds
        candles = [
            {"t": close - (250 - offset) * seconds, "o": 10, "h": 11,
             "l": 9, "c": 10, "v": 1}
            for offset in range(250)
        ]
        Path(f"history_{interval}.json").write_text(json.dumps([
            {"symbol": symbol, "history": candles}
            for symbol, period in sorted(publisher.PAIRS) if period == interval
        ]), encoding="utf-8")


class ParityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous = Path.cwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous)
        write_history()

    def build(self, market_json):
        Path(publisher.INPUT).write_text(market_json, encoding="utf-8")
        with patch("time.time", return_value=NOW), redirect_stdout(io.StringIO()):
            builder.main()

    def test_each_field_mismatch_at_identical_close_in_each_group(self):
        for index, (symbol, interval) in enumerate(sorted(publisher.PAIRS)):
            for field, value in zip(builder.MARKET_FIELDS, (10, 11, 9, 10, 1)):
                with self.subTest(symbol=symbol, interval=interval, field=field):
                    market, _ = snapshots(NOW)
                    literal = f"{value}.00000000000000000001"
                    market["results"][index]["candle"][field] = literal
                    content = json.dumps(market).replace(json.dumps(literal), literal)
                    with self.assertRaisesRegex(ValueError, f"OHLCV mismatch for {symbol} {interval}: {field}"):
                        self.build(content)
                    self.assertFalse(Path(publisher.OUTPUT).exists())

    def test_equivalent_numeric_representations_and_output_schema(self):
        market, _ = snapshots(NOW)
        for row in market["results"]:
            row["candle"].update(open="1.00e1", volume="1.000")
            row.update(open=30, high=31, low=29, close=30, volume=20)
        self.build(json.dumps(market))
        output = Path(publisher.OUTPUT).read_bytes()
        self.build(json.dumps(snapshots(NOW)[0]))
        self.assertEqual(Path(publisher.OUTPUT).read_bytes(), output)
        rows = json.loads(output)["results"]
        self.assertEqual({(row["symbol"], row["interval"]) for row in rows}, publisher.PAIRS)
        for row in rows:
            self.assertTrue(set(builder.MARKET_FIELDS).isdisjoint(row))

    def test_invalid_market_ohlcv_fails(self):
        for field, value in (("open", True), ("high", float("inf")), ("close", "NaN"),
                             ("low", 0), ("high", 9), ("volume", -1), ("volume", None)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                market, _ = snapshots(NOW)
                market["results"][0]["candle"][field] = value
                self.build(json.dumps(market))
        for field in builder.MARKET_FIELDS:
            with self.subTest(missing=field), self.assertRaisesRegex(ValueError, "Malformed OHLCV"):
                market, _ = snapshots(NOW)
                del market["results"][0]["candle"][field]
                self.build(json.dumps(market))

    def test_missing_null_malformed_and_flat_only_candle_fail(self):
        for shape in ("missing", "flat", None, [], "candle", 1):
            with self.subTest(shape=shape), self.assertRaisesRegex(ValueError, "Malformed OHLCV candle"):
                market, _ = snapshots(NOW)
                row = market["results"][0]
                candle = row.pop("candle")
                if shape == "flat":
                    row.update(candle)
                elif shape != "missing":
                    row["candle"] = shape
                self.build(json.dumps(market))

    def test_duplicate_keys_in_market_and_each_history_file_fail(self):
        market = json.dumps(snapshots(NOW)[0])
        for key, duplicate in (("open", '"open": 0, "open":'), ("ok", '"ok": false, "ok":')):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"Duplicate JSON key: {key}"):
                self.build(market.replace(f'"{key}":', duplicate, 1))
        for interval in publisher.SECONDS:
            path = Path(f"history_{interval}.json")
            original = path.read_text(encoding="utf-8")
            with self.subTest(interval=interval):
                path.write_text(original.replace('"v":', '"v": 0, "v":', 1), encoding="utf-8")
                try:
                    with self.assertRaisesRegex(ValueError, "Duplicate JSON key: v"):
                        self.build(market)
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_history_gap_duplicate_or_missing_field_stops_build(self):
        path = Path("history_1hour.json")
        original = path.read_bytes()
        market = json.dumps(snapshots(NOW)[0])
        for damage, message in (("gap", "Missing closed"), ("duplicate", "Duplicate OHLCV"),
                                ("missing field", "Malformed OHLCV")):
            with self.subTest(damage=damage), self.assertRaisesRegex(ValueError, message):
                payload = json.loads(original)
                candles = payload[0]["history"]
                if damage == "gap":
                    candles.pop(2)
                elif damage == "duplicate":
                    candles.append(candles[2])
                else:
                    del candles[2]["v"]
                path.write_text(json.dumps(payload), encoding="utf-8")
                self.build(market)

    def test_stale_history_with_enough_closed_bars(self):
        path = Path("history_1hour.json")
        payload = json.loads(path.read_bytes())
        for candle in payload[0]["history"]:
            candle["t"] -= publisher.SECONDS["1hour"]
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "STALE HISTORY"):
            self.build(json.dumps(snapshots(NOW)[0]))
        self.assertFalse(Path(publisher.OUTPUT).exists())

    def test_insufficient_closed_bars_with_current_closure(self):
        path = Path("history_1hour.json")
        payload = json.loads(path.read_bytes())
        payload[0]["history"].pop(0)
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Insufficient closed history"):
            self.build(json.dumps(snapshots(NOW)[0]))
        self.assertFalse(Path(publisher.OUTPUT).exists())

    def test_snapshot_closure_mismatch_with_current_history(self):
        market, _ = snapshots(NOW)
        row = market["results"][0]
        seconds = publisher.SECONDS[row["interval"]]
        row["closeTimeUTC"] = stamp(NOW // seconds * seconds - seconds)
        with self.assertRaisesRegex(ValueError, "History differs from published market snapshot"):
            self.build(json.dumps(market))
        self.assertFalse(Path(publisher.OUTPUT).exists())

    def test_exact_snapshot_match_does_not_allow_lossy_analysis_price(self):
        market, _ = snapshots(NOW)
        row = market["results"][0]
        path = Path(f'history_{row["interval"]}.json')
        payload = json.loads(path.read_bytes())
        group = next(group for group in payload if group["symbol"] == row["symbol"])
        price = "10.00000000000000000001"
        group["history"][-1]["c"] = price
        row["candle"]["close"] = price
        path.write_text(json.dumps(payload).replace(json.dumps(price), price), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Price precision would be lost in analysis for c"):
            self.build(json.dumps(market).replace(json.dumps(price), price))
        self.assertFalse(Path(publisher.OUTPUT).exists())


class ClosureTests(unittest.TestCase):
    def test_duplicate_keys_in_closure_documents_fail(self):
        documents = [json.dumps(document).encode() for document in snapshots(NOW)]
        for index, path in enumerate((publisher.INPUT, publisher.OUTPUT)):
            with self.subTest(path=path):
                bad = documents.copy()
                bad[index] = bad[index].replace(b'"status":', b'"status": "STALE", "status":', 1)
                with self.assertRaisesRegex(ValueError, f"Invalid {path}: Duplicate JSON key: status"):
                    publisher.verify_closures(*bad, NOW)

    def test_input_ok_must_be_json_true(self):
        market, structure = snapshots(NOW)
        output = json.dumps(structure).encode()
        for value in (False, None, 0, 1, "true", [], {}):
            with self.subTest(ok=value), self.assertRaisesRegex(
                ValueError, "snapshot is unsuccessful"
            ):
                publisher.verify_closures(json.dumps({**market, "ok": value}).encode(),
                                          output, NOW)
        del market["ok"]
        with self.assertRaisesRegex(ValueError, "Invalid market_data.json: 'ok'"):
            publisher.verify_closures(json.dumps(market).encode(), output, NOW)

    def test_utc_formats_with_all_groups_in_different_orders(self):
        market, structure = snapshots(NOW)
        structure["results"].reverse()
        for row in structure["results"]:
            row["lastCloseTimeUTC"] = row["lastCloseTimeUTC"].replace("Z", "+00:00")
        publisher.verify_closures(json.dumps(market).encode(),
                                  json.dumps(structure).encode(), NOW)

    def test_invalid_row_fields_in_either_document(self):
        for index, field in enumerate(("closeTimeUTC", "lastCloseTimeUTC")):
            for key, value in (
                ("symbol", "UNKNOWN"),
                ("interval", "2hour"),
                ("status", None),
                (field, None),
                (field, 1767312000),
                (field, "2026-01-02T00:00:00"),
                (field, "2026-01-02T03:00:00+03:00"),
                (field, "2026-02-30T00:00:00Z"),
            ):
                with self.subTest(field=field, key=key, value=value):
                    documents = snapshots(NOW)
                    documents[index]["results"][0][key] = value
                    path = (publisher.INPUT, publisher.OUTPUT)[index]
                    with self.assertRaisesRegex(ValueError, f"Invalid {path}:"):
                        publisher.verify_closures(
                            *(json.dumps(doc).encode() for doc in documents), NOW,
                        )

    def test_utc_boundaries(self):
        for boundary in (
            datetime(2026, 1, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 1, 4, tzinfo=timezone.utc),
            datetime(2026, 1, 2, tzinfo=timezone.utc),
        ):
            with self.subTest(boundary=boundary):
                cutoff = boundary.timestamp()
                documents = [json.dumps(doc).encode() for doc in snapshots(cutoff - 1)]
                publisher.verify_closures(*documents, cutoff - 0.001)
                with self.assertRaisesRegex(ValueError, "Stale or mismatched"):
                    publisher.verify_closures(*documents, cutoff)
                current = [json.dumps(doc).encode() for doc in snapshots(cutoff)]
                publisher.verify_closures(*current, cutoff)
                with self.assertRaisesRegex(ValueError, "Stale or mismatched"):
                    publisher.verify_closures(*current, cutoff - 0.001)
                with self.assertRaisesRegex(ValueError, "Stale or mismatched"):
                    publisher.verify_closures(current[0], documents[1], cutoff)

    def test_invalid_documents(self):
        for path_index in (0, 1):
            for damage in ("malformed", "missing", "duplicate", "extra duplicate",
                           "missing close", "wrong close", "not READY"):
                with self.subTest(document=path_index, damage=damage):
                    documents = list(snapshots(NOW))
                    rows = documents[path_index]["results"]
                    if damage == "missing":
                        rows.pop()
                    elif damage == "duplicate":
                        rows[-1] = rows[0]
                    elif damage == "extra duplicate":
                        rows.append(rows[0])
                    elif damage == "missing close":
                        del rows[0][("closeTimeUTC", "lastCloseTimeUTC")[path_index]]
                    elif damage == "wrong close":
                        field = ("closeTimeUTC", "lastCloseTimeUTC")[path_index]
                        rows[0][field] = stamp(0)
                    elif damage == "not READY":
                        rows[0]["status"] = "STALE"
                    payloads = [json.dumps(doc).encode() for doc in documents]
                    if damage == "malformed":
                        payloads[path_index] = b"{"
                    with self.assertRaises(ValueError):
                        publisher.verify_closures(*payloads, NOW)

    def test_invalid_hook_input(self):
        base, candidate = "a" * 40, "b" * 40
        valid = f"{candidate} {candidate} {publisher.MAIN} {base}\n"
        for updates in (
            "", valid * 2, valid.replace(publisher.MAIN, "refs/tags/test"),
            valid.replace(publisher.MAIN, "refs/heads/other"),
            f"(delete) {'0' * 40} {publisher.MAIN} {base}\n",
            valid.replace(candidate, "c" * 40),
            valid.replace(base, "0" * 40),
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                publisher.pre_push(base, candidate, updates, lambda: NOW)

    def test_workflow_uses_guarded_publisher(self):
        workflow = (ROOT / ".github/workflows/publish-market-structure.yml").read_text("utf-8")
        source = Path(publisher.__file__).read_text("utf-8")
        self.assertIn("run: python scripts/market_structure_publish.py", workflow)
        self.assertNotIn("git push", workflow)
        for forbidden in ("pull --rebase", '"--force', '"-f"', 'f"+{candidate}'):
            self.assertNotIn(forbidden, workflow + source)

    def test_publish_workflow_limits_production_events(self):
        workflow = (ROOT / ".github/workflows/publish-market-structure.yml").read_text("utf-8")
        self.assertIn("\n  push:\n    branches: [main]\n", workflow)
        self.assertIn("    types: [completed]\n    branches: [main]\n", workflow)
        self.assertIn(
            "    if: >-\n"
            "      (github.event_name != 'workflow_run' || "
            "github.event.workflow_run.conclusion == 'success') &&\n"
            "      (github.event_name != 'workflow_dispatch' || "
            "github.ref == 'refs/heads/main')\n",
            workflow,
        )

    def test_test_workflow_runs_read_only_for_main_pull_requests(self):
        workflow = (ROOT / ".github/workflows/test-market-structure.yml").read_text("utf-8")
        self.assertIn("\n  pull_request:\n    branches: [main]\n", workflow)
        self.assertIn("\npermissions:\n  contents: read\n", workflow)
        self.assertIn('python -m unittest discover -s tests -p "test_*.py" -v', workflow)

    def test_production_and_test_use_python_312(self):
        pin = "        uses: actions/setup-python@v6\n        with:\n          python-version: '3.12'\n"
        for name in ("publish", "test"):
            with self.subTest(workflow=name):
                workflow = (ROOT / f".github/workflows/{name}-market-structure.yml").read_text("utf-8")
                self.assertEqual(workflow.count("actions/setup-python@"), 1)
                self.assertLess(workflow.index(pin), workflow.index("        run: python "))


class DownloadGuardTests(unittest.TestCase):
    def test_aggregate_deadline_spans_intervals_retries_and_sleep(self):
        urls = [f"{publisher.HISTORY_URL}?interval={interval}" for interval in publisher.SECONDS]
        now = 0

        def advance(seconds):
            nonlocal now
            now += seconds

        def attempt(url, timeout):
            advance(timeout)
            if url == urls[0]:
                if now < 120:
                    raise TimeoutError()
            elif url == urls[1]:
                if now < 246:
                    raise TimeoutError()
            return b"[]"

        with patch.object(publisher.time, "monotonic", side_effect=lambda: now), \
                patch.object(publisher.time, "sleep", side_effect=advance) as delay, \
                patch.object(publisher, "download_attempt", side_effect=attempt) as download, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            with self.assertRaisesRegex(TimeoutError, "Aggregate history download deadline exhausted"):
                publisher.download_history()
        self.assertEqual(download.call_args_list, [
            call(urls[0], 60), call(urls[0], 60),
            call(urls[1], 60), call(urls[1], 60), call(urls[2], 54),
        ])
        self.assertEqual(delay.call_args_list, [call(3), call(3)])
        self.assertEqual(now, 300)
        write.assert_not_called()

    def test_deadline_exhaustion_or_insufficient_sleep_budget_stops_retry(self):
        for clock in ([0, 0, 300], [0, 0, 297, 297]):
            with self.subTest(clock=clock), \
                    patch.object(publisher.time, "monotonic", side_effect=clock), \
                    patch.object(publisher.time, "sleep") as delay, \
                    patch.object(publisher, "download_attempt", side_effect=TimeoutError) as download, \
                    patch.object(publisher.Path, "write_bytes", autospec=True) as write:
                with self.assertRaisesRegex(TimeoutError, "Aggregate history download deadline exhausted"):
                    publisher.download_history()
                download.assert_called_once()
                delay.assert_not_called()
                write.assert_not_called()

    def test_sleep_that_reaches_deadline_prevents_next_attempt(self):
        with patch.object(publisher.time, "monotonic", side_effect=[0, 0, 296, 296, 300]), \
                patch.object(publisher.time, "sleep") as delay, \
                patch.object(publisher, "download_attempt", side_effect=TimeoutError) as download, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            with self.assertRaisesRegex(TimeoutError, "Aggregate history download deadline exhausted"):
                publisher.download_history()
        delay.assert_called_once_with(3)
        download.assert_called_once()
        write.assert_not_called()

    def test_attempt_passes_reduced_timeout_to_request_and_caller_wait(self):
        with patch.object(publisher, "urlopen", return_value=io.BytesIO(b"[]")) as request, \
                patch.object(publisher, "Future", wraps=publisher.Future) as future:
            result = future.return_value = publisher.Future()
            with patch.object(result, "result", wraps=result.result) as wait:
                self.assertEqual(publisher.download_attempt(publisher.HISTORY_URL, 0.75), b"[]")
        request.assert_called_once_with(publisher.HISTORY_URL, timeout=0.75)
        wait.assert_called_once_with(timeout=0.75)

    def test_oversize_content_length_rejected_before_body_read(self):
        response = io.BytesIO(b"[]")
        response.length = publisher.HISTORY_MAX_BYTES + 1
        with patch.object(response, "read", wraps=response.read) as read, \
                patch.object(publisher, "urlopen", return_value=response) as request, \
                patch.object(publisher.time, "sleep") as delay, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            with self.assertRaisesRegex(ValueError, "History response exceeds size limit"):
                publisher.download_history()
        read.assert_not_called()
        request.assert_called_once()
        delay.assert_not_called()
        write.assert_not_called()

    def test_incomplete_body_retried_then_rejected_without_writes(self):
        responses = [io.BytesIO(b"[]") for _ in range(3)]
        for response in responses:
            response.length = 3
        with patch.object(publisher, "urlopen", side_effect=responses) as request, \
                patch.object(publisher.time, "sleep") as delay, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            with self.assertRaisesRegex(OSError, "History download failed for 1hour.*IncompleteRead"):
                publisher.download_history()
        self.assertEqual(request.call_count, 3)
        self.assertEqual(delay.call_args_list, [call(3), call(3)])
        write.assert_not_called()

    def test_transient_responses_retry_with_fixed_delays(self):
        response = b"[]"
        attempts = [
            HTTPError(publisher.HISTORY_URL, 503, "unavailable", {}, io.BytesIO()),
            URLError(OSError(errno.ECONNRESET, "reset")),
            io.BytesIO(response), io.BytesIO(response), io.BytesIO(response),
        ]
        with patch.object(publisher, "urlopen", side_effect=attempts) as request, \
                patch.object(publisher.time, "sleep") as delay, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            digests = publisher.download_history()
        urls = [f"{publisher.HISTORY_URL}?interval={interval}" for interval in publisher.SECONDS]
        self.assertEqual(request.call_args_list, [call(url, timeout=60) for url in
                                                   [urls[0]] * 3 + urls[1:]])
        self.assertEqual(delay.call_args_list, [call(3), call(3)])
        self.assertEqual(write.call_args_list, [call(Path(path), response) for path in digests])
        self.assertEqual(digests.keys(), {f"history_{interval}.json" for interval in publisher.SECONDS})

    def test_retry_exhaustion_leaves_all_history_files_untouched(self):
        attempts = [io.BytesIO(b"[]"), TimeoutError(), TimeoutError(), TimeoutError()]
        with patch.object(publisher, "urlopen", side_effect=attempts) as request, \
                patch.object(publisher.time, "sleep") as delay, \
                patch.object(publisher.Path, "write_bytes", autospec=True) as write:
            with self.assertRaisesRegex(OSError, "History download failed for 4hour"):
                publisher.download_history()
        self.assertEqual(request.call_count, 4)
        self.assertEqual(delay.call_args_list, [call(3), call(3)])
        write.assert_not_called()

    def test_permanent_http_error_and_oversize_body_fail_without_retry(self):
        for response, message in (
            (HTTPError(publisher.HISTORY_URL, 404, "missing", {}, io.BytesIO()), "404"),
            (io.BytesIO(b"x" * 9), "exceeds size limit"),
        ):
            with self.subTest(message=message), \
                    patch.object(publisher, "HISTORY_MAX_BYTES", 8), \
                    patch.object(publisher, "urlopen", side_effect=[response]) as request, \
                    patch.object(publisher.time, "sleep") as delay, \
                    patch.object(publisher.Path, "write_bytes", autospec=True) as write:
                if isinstance(response, HTTPError):
                    error_type = OSError
                else:
                    error_type = ValueError
                with self.assertRaisesRegex(error_type, message):
                    publisher.download_history()
                request.assert_called_once()
                delay.assert_not_called()
                write.assert_not_called()

    def test_attempt_times_out_even_if_worker_has_not_returned(self):
        with patch.object(publisher, "Thread") as worker:
            with self.assertRaises(TimeoutError):
                publisher.download_attempt(publisher.HISTORY_URL, 0)
        worker.return_value.start.assert_called_once_with()

    def test_main_changes_before_or_during_download(self):
        base, advanced = "a" * 40, "b" * 40
        for tips, downloads in (((advanced,), 0), ((base, advanced), 1)):
            with self.subTest(tips=tips):
                advertisements = iter(f"{tip}\t{publisher.MAIN}\n".encode() for tip in tips)

                def git(*args):
                    if args == ("ls-remote", "--exit-code", "origin", publisher.MAIN):
                        return next(advertisements)
                    self.assertEqual(args, ("cat-file", "blob", "input-blob"))
                    return b"synthetic snapshot"

                with patch.object(publisher, "oid", return_value=base), \
                        patch.object(publisher, "pin", return_value={publisher.INPUT: "input-blob"}), \
                        patch.object(publisher, "verify_worktree"), \
                        patch.object(publisher, "git", side_effect=git), \
                        patch.object(publisher, "download_history") as download, \
                        patch.object(publisher, "run_builder") as build:
                    with self.assertRaisesRegex(ValueError, "Remote main changed"):
                        publisher.publish(lambda: NOW)
                    self.assertEqual(download.call_count, downloads)
                    build.assert_not_called()

    def test_final_fetch_checks_freshness_even_when_output_is_unchanged(self):
        base = "a" * 40
        market, output = (json.dumps(document).encode() for document in snapshots(NOW))
        for final_time in (NOW, NOW + 3600):
            with self.subTest(final_time=final_time), \
                    patch.object(publisher, "oid", return_value=base), \
                    patch.object(publisher, "pin", return_value={publisher.INPUT: "input-blob"}), \
                    patch.object(publisher, "verify_remote"), \
                    patch.object(publisher, "verify_inputs"), \
                    patch.object(publisher, "download_history", return_value={}), \
                    patch.object(publisher, "run_builder"), \
                    patch.object(publisher, "make_candidate", return_value=None), \
                    patch.object(publisher, "git", return_value=market) as git, \
                    patch.object(Path, "read_bytes", return_value=output), \
                    redirect_stdout(io.StringIO()):
                clock = Mock(side_effect=[NOW, final_time])
                if final_time == NOW:
                    publisher.publish(clock)
                else:
                    with self.assertRaisesRegex(ValueError, "Stale or mismatched"):
                        publisher.publish(clock)
                self.assertEqual([call.args[0] for call in git.call_args_list], ["cat-file", "fetch"])

    def test_pre_push_rejects_changed_head_pinned_blob_or_history(self):
        base, candidate = "a" * 40, "b" * 40
        update = f"{candidate} {candidate} {publisher.MAIN} {base}\n"
        path = "history_1hour.json"
        for head, actual_blob, actual_digest, reason in (
            (candidate, "expected", "original", "HEAD changed"),
            (base, "changed", "original", "Working copy differs"),
            (base, "expected", "changed", "History input changed"),
        ):
            with self.subTest(reason=reason), \
                    patch.object(publisher, "pin", return_value={publisher.INPUT: "expected"}), \
                    patch.object(publisher, "oid", side_effect=[head, actual_blob]), \
                    patch.object(publisher, "history_digests", return_value={path: actual_digest}), \
                    patch.object(publisher, "git") as git:
                with self.assertRaisesRegex(ValueError, reason):
                    publisher.pre_push(base, candidate, update, lambda: NOW, history={path: "original"})
                git.assert_not_called()

    def test_pre_push_rejects_stale_candidate(self):
        base, candidate = "a" * 40, "b" * 40
        update = f"{candidate} {candidate} {publisher.MAIN} {base}\n"
        payloads = [json.dumps(document).encode() for document in snapshots(NOW)]
        with patch.object(publisher, "verify_inputs"), patch.object(publisher, "pin"), \
                patch.object(publisher, "git", side_effect=payloads), \
                self.assertRaisesRegex(ValueError, "Stale or mismatched"):
            publisher.pre_push(base, candidate, update, lambda: NOW + 3600, history={})


class PublicationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.remote = self.root / "remote.git"
        self.local = self.root / "local"
        self.local.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(
            GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=str(self.root / "gitconfig"), PYTHONDONTWRITEBYTECODE="1",
        )
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        previous = Path.cwd()
        os.chdir(self.local)
        self.addCleanup(os.chdir, previous)

        publisher.git("init", "--bare", str(self.remote))
        publisher.git("init")
        publisher.git("symbolic-ref", "HEAD", publisher.MAIN)
        publisher.git("config", "core.autocrlf", "false")
        publisher.git("config", "user.name", "Fixture")
        publisher.git("config", "user.email", "fixture@example.invalid")
        publisher.git("remote", "add", "origin", str(self.remote))
        for name in publisher.PINNED_PATHS[1:]:
            Path(name).parent.mkdir(parents=True, exist_ok=True)
            Path(name).write_bytes((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
        self.write_json(publisher.INPUT, snapshots(NOW)[0])
        self.commit("fixture root")
        self.ancestor = publisher.oid("rev-parse", "HEAD")
        self.write_json(publisher.OUTPUT, snapshots(NOW)[1])
        self.base = self.commit("fixture base")
        publisher.git("push", "origin", f"HEAD:{publisher.MAIN}")
        write_history()

        # The subprocess hook uses an injected clock through the same entry function.
        hook_driver = self.local / "fixed_clock_hook.py"
        hook_driver.write_text(
            "import sys\n"
            "import json\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "from scripts.market_structure_publish import pre_push\n"
            f"pre_push(sys.argv[2], sys.argv[3], sys.stdin.read(), lambda: {NOW!r}, "
            "history=json.loads(sys.argv[4]))\n",
            encoding="utf-8",
        )
        self.start_patch(patch.object(publisher, "__file__", str(hook_driver)))
        self.start_patch(patch.object(publisher, "run_builder", side_effect=self.build))
        self.start_patch(patch.object(publisher, "urlopen", side_effect=self.fixture_history))

    @staticmethod
    def fixture_history(url, *, timeout):
        interval = url.split("?interval=")[1]
        return io.BytesIO(Path(f"history_{interval}.json").read_bytes())

    def start_patch(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def build(self):
        with patch.object(sys, "path", [str(self.local), *sys.path]), \
                patch("time.time", return_value=NOW), redirect_stdout(io.StringIO()):
            runpy.run_path(publisher.BUILDER, run_name="__main__")

    @staticmethod
    def write_json(path, document):
        Path(path).write_text(json.dumps(document), encoding="utf-8")

    @staticmethod
    def commit(message):
        publisher.git("add", "--all")
        publisher.git("commit", "-m", message)
        return publisher.oid("rev-parse", "HEAD")

    def remote_git(self, *args):
        return publisher.git("--git-dir", str(self.remote), *args)

    def tip(self):
        return self.remote_git("rev-parse", "--verify", publisher.MAIN).decode().strip()

    def run_cli(self, hook_now=NOW):
        # Child interpreters share the fixture clock. Git still invokes the
        # publisher-generated hook with the actual advertised ref update.
        hook_marker = self.root / "hook-ran"
        hook_marker.unlink(missing_ok=True)
        startup = self.root / "sitecustomize.py"
        startup.write_text(
            "import sys\n"
            "import time\n"
            "import urllib.request\n"
            "def fixture_history(url, *, timeout):\n"
            "    interval = url.split('?interval=')[1]\n"
            "    return open(f'history_{interval}.json', 'rb')\n"
            "urllib.request.urlopen = fixture_history\n"
            "def deny_network(event, args):\n"
            "    if event in ('socket.connect', 'socket.getaddrinfo'):\n"
            "        raise RuntimeError('Network disabled for publication test')\n"
            "sys.addaudithook(deny_network)\n"
            "def fixture_time():\n"
            "    if sys.argv[1:2] == ['pre-push']:\n"
            f"        with open({str(hook_marker)!r}, 'w') as marker:\n"
            "            marker.write('pre-push checked the clock')\n"
            f"        return {hook_now!r}\n"
            f"    return {NOW!r}\n"
            "time.time = fixture_time\n",
            encoding="utf-8",
        )
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/market_structure_publish.py")],
            env={**os.environ, "PYTHONPATH": str(self.root)},
            capture_output=True, text=True, timeout=60,
        )

    def test_cli_publishes_through_generated_hook(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "hook-ran").is_file())
        tip = self.tip()
        self.assertNotEqual(tip, self.base)
        self.assertEqual(publisher.oid("rev-parse", f"{tip}^"), self.base)
        self.assertEqual(publisher.oid("diff-tree", "--no-commit-id", "--name-only",
                                      "-r", tip), publisher.OUTPUT)
        publisher.verify_closures(
            publisher.git("show", f"{self.base}:{publisher.INPUT}"),
            self.remote_git("show", f"{tip}:{publisher.OUTPUT}"), NOW,
        )

    def test_cli_hook_rejects_snapshot_that_expires_during_push(self):
        result = self.run_cli(hook_now=NOW + 3600)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Market structure publication stopped: Stale or mismatched UTC closure",
                      result.stderr)
        self.assertIn("Market structure publication stopped: Git push failed", result.stderr)
        self.assertEqual(self.tip(), self.base)

    def test_cli_rejects_invalid_pinned_input(self):
        for damage, reason in (
            ("false ok", "does not contain all six READY groups"),
            ("missing ok", "does not contain all six READY groups"),
            ("missing group", "does not contain all six READY groups"),
            ("non-UTC close", "closure must use UTC"),
            ("duplicate group", "duplicate or non-READY group"),
        ):
            with self.subTest(damage=damage):
                market, _ = snapshots(NOW)
                if damage == "false ok":
                    market["ok"] = False
                elif damage == "missing ok":
                    del market["ok"]
                elif damage == "missing group":
                    market["results"].pop()
                elif damage == "non-UTC close":
                    market["results"][0]["closeTimeUTC"] = "2026-01-02T03:00:00+03:00"
                else:
                    market["results"].append(market["results"][0])
                self.write_json(publisher.INPUT, market)
                base = self.commit(damage)
                publisher.git("push", "origin", f"HEAD:{publisher.MAIN}")
                result = self.run_cli()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Market structure publication stopped:", result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertFalse((self.root / "hook-ran").exists())
                self.assertEqual(self.tip(), base)

    def remote_hook(self, script):
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_bytes(f"#!/bin/sh\n{script}\n".encode())
        hook.chmod(0o755)

    def change_at_fetch(self, *ref_command):
        original = publisher.git

        def intercept(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[0] == "fetch":
                self.remote_git("update-ref", *ref_command)
            return result

        return patch.object(publisher, "git", side_effect=intercept)

    def test_publication_and_unchanged_output(self):
        hooks = self.root / "hooks"
        hooks.mkdir()
        for name in ("pre-commit", "pre-push"):
            hook = hooks / name
            hook.write_bytes(b"#!/bin/sh\nexit 1\n")
            hook.chmod(0o755)
        publisher.git("config", "--global", "core.hooksPath", hooks.as_posix())
        publisher.git("config", "--global", "commit.gpgsign", "true")
        Path("staged.txt").write_text("must remain staged", encoding="utf-8")
        publisher.git("add", "staged.txt")
        index_before = publisher.git("ls-files", "--stage")
        with patch.object(publisher, "git", wraps=publisher.git) as calls:
            publisher.publish(lambda: NOW)
        pushes = [call for call in calls.call_args_list if "push" in call.args]
        self.assertEqual(len(pushes), 1)
        tip = self.tip()
        self.assertEqual(publisher.oid("rev-list", "--parents", "-n", "1", tip),
                         f"{tip} {self.base}")
        self.assertEqual(publisher.oid("diff-tree", "--no-commit-id", "--name-only",
                                      "-r", tip), publisher.OUTPUT)
        self.assertEqual(publisher.git("ls-files", "--stage"), index_before)
        self.assertEqual(publisher.oid("rev-parse", "HEAD"), self.base)

        publisher.git("restore", "--", publisher.OUTPUT)
        publisher.git("checkout", "--detach", tip)
        clock = Mock(return_value=NOW)
        with patch.object(publisher, "git", wraps=publisher.git) as calls:
            publisher.publish(clock)
        self.assertEqual(clock.call_count, 2)
        self.assertTrue(any(call.args[0] == "fetch" for call in calls.call_args_list))
        self.assertFalse(any("push" in call.args or "commit-tree" in call.args
                             for call in calls.call_args_list))
        self.assertEqual(self.tip(), tip)
        self.remote_git("update-ref", publisher.MAIN, self.ancestor)
        with self.assertRaisesRegex(ValueError, "Remote main changed"):
            publisher.publish(lambda: NOW)

    def advance_remote(self, path):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            work = Path(directory)
            publisher.git("clone", "--branch", "main", str(self.remote), str(work))
            with (work / path).open("ab") as file:
                file.write(b"\n")
            publisher.git("-C", str(work), "add", "--", path)
            publisher.git("-C", str(work), "-c", "user.name=Fixture",
                          "-c", "user.email=fixture@example.invalid", "commit", "-m", "advance")
            publisher.git("-C", str(work), "push", "origin", f"HEAD:{publisher.MAIN}")
        return self.tip()

    def test_main_changes_during_builder(self):
        for path in (*publisher.PINNED_PATHS, "unrelated.txt"):
            with self.subTest(path=path):
                def build_then_advance():
                    self.build()
                    self.advance_remote(path)

                with patch.object(publisher, "run_builder", side_effect=build_then_advance):
                    with self.assertRaisesRegex(ValueError, "Remote main changed"):
                        publisher.publish(lambda: NOW)
                self.assertNotEqual(self.tip(), self.base)
                self.remote_git("update-ref", publisher.MAIN, self.base)

    def test_remote_advances_during_history_download(self):
        def load_and_advance(url, *, timeout):
            if url.endswith("interval=4hour"):
                self.advance_remote("unrelated.txt")
            return self.fixture_history(url, timeout=timeout)

        with patch.object(publisher, "urlopen", side_effect=load_and_advance):
            with self.assertRaisesRegex(ValueError, "Remote main changed"):
                publisher.publish(lambda: NOW)
        publisher.run_builder.assert_not_called()
        self.assertNotEqual(self.tip(), self.base)

    def test_history_changes_during_builder_stop_publication(self):
        for interval in ("1hour", "4hour", "daily"):
            path = Path(f"history_{interval}.json")
            original = path.read_bytes()
            with self.subTest(path=path), patch.object(publisher, "make_candidate") as candidate:
                def change_history_and_build():
                    path.write_bytes(original + b"\n")
                    self.build()

                try:
                    with patch.object(publisher, "run_builder", side_effect=change_history_and_build):
                        with self.assertRaisesRegex(ValueError, f"History input changed.*{path.name}"):
                            publisher.publish(lambda: NOW)
                finally:
                    path.write_bytes(original)
                candidate.assert_not_called()
                self.assertEqual(self.tip(), self.base)

    def test_missing_history_stops_before_builder(self):
        path = Path("history_daily.json")
        path.unlink()
        with self.assertRaises(FileNotFoundError) as error:
            publisher.publish(lambda: NOW)
        self.assertEqual(Path(error.exception.filename), path)
        publisher.run_builder.assert_not_called()
        self.assertEqual(self.tip(), self.base)

    def test_main_changes_after_fetch(self):
        advanced = self.advance_remote("unrelated.txt")
        for command in (
            (publisher.MAIN, advanced),
            (publisher.MAIN, self.ancestor),
            ("-d", publisher.MAIN),
        ):
            with self.subTest(command=command):
                self.remote_git("update-ref", publisher.MAIN, self.base)
                with self.change_at_fetch(*command) as calls:
                    with self.assertRaises(subprocess.CalledProcessError):
                        publisher.publish(lambda: NOW)
                self.assertEqual(sum("push" in call.args for call in calls.call_args_list), 1)
                if command[0] == "-d":
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.tip()
                else:
                    self.assertEqual(self.tip(), command[1])

    def test_plain_push_accepts_rewind_in_control_repository(self):
        control = self.root / "control.git"
        publisher.git("init", "--bare", str(control))
        publisher.git("push", str(control), f"{self.ancestor}:{publisher.MAIN}")
        self.build()
        candidate = publisher.make_candidate(
            self.base, Path(publisher.OUTPUT).read_bytes(), self.root / "candidate-index",
        )
        publisher.git("push", str(control), f"{candidate}:{publisher.MAIN}")
        self.assertEqual(publisher.oid("--git-dir", str(control), "rev-parse", publisher.MAIN),
                         candidate)

    def test_server_ref_changes_after_hook(self):
        # Model a concurrent updater outside receive-pack's quarantined object store.
        self.remote_hook(
            "unset GIT_QUARANTINE_PATH GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES\n"
            f"git update-ref {shlex.quote(publisher.MAIN)} {self.ancestor}"
        )
        self.assert_rejected_push(self.ancestor)

    def test_server_rejects_push(self):
        self.remote_hook("exit 1")
        self.assert_rejected_push(self.base)

    def assert_rejected_push(self, expected_tip):
        with patch.object(publisher, "git", wraps=publisher.git) as calls:
            with self.assertRaises(subprocess.CalledProcessError):
                publisher.publish(lambda: NOW)
        self.assertEqual(sum("push" in call.args for call in calls.call_args_list), 1)
        self.assertEqual(self.tip(), expected_tip)

    def test_stale_at_final_fetch(self):
        clock = Mock(side_effect=[NOW, NOW + 3600])
        with patch.object(publisher, "git", wraps=publisher.git) as calls:
            with self.assertRaisesRegex(ValueError, "Stale or mismatched"):
                publisher.publish(clock)
        self.assertFalse(any("push" in call.args for call in calls.call_args_list))
        self.assertEqual(self.tip(), self.base)

    def test_missing_pinned_blob(self):
        publisher.git("rm", "--", publisher.INPUT)
        publisher.git("commit", "-m", "missing input")
        with self.assertRaises(subprocess.CalledProcessError):
            publisher.publish(lambda: NOW)
        publisher.run_builder.assert_not_called()

    def test_changed_worktree_source(self):
        path = Path(publisher.BUILDER)
        original = path.read_bytes()
        for bad_source in (original + b"\n# modified\n",
                           original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")):
            with self.subTest(size=len(bad_source)):
                path.write_bytes(bad_source)
                with self.assertRaisesRegex(ValueError, "Working copy differs"):
                    publisher.publish(lambda: NOW)
        publisher.run_builder.assert_not_called()
