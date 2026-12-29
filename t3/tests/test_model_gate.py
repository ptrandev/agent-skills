"""model-gate: no paid key without a reason, one budget for all workers, and a run that stops at its own amount."""

import importlib.machinery
import importlib.util
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from scratch import T3, ScratchHome

GATE = T3 / "bin/model-gate"
WHY = "latency of the first token"


def load():
    sys.dont_write_bytecode = True  # test_install compares each file in bin.
    loader = importlib.machinery.SourceFileLoader("model_gate", str(GATE))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("model_gate", loader))
    loader.exec_module(module)
    return module


gate = load()


class Budget(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000 // 86400 * 86400 + 12 * 3600
        self.ledger = gate.Ledger(":memory:", lambda: self.now)

    def start(self, usd, **more):
        return self.ledger.start({"worker": "w", "reason": WHY, "usd": usd, **more})

    def call(self, run, usd, cost):
        self.ledger.settle(self.ledger.take(run["token"], "gpt-6-luna", usd), cost)

    def test_a_run_says_who_why_and_how_much(self):
        for ask in ({}, {"worker": "w", "usd": 1}, {"reason": WHY, "usd": 1}, {"worker": "w", "reason": WHY},
                    {"worker": "w", "reason": "test", "usd": 1}, {"worker": "w", "reason": WHY, "usd": -1}):
            with self.subTest(ask), self.assertRaisesRegex(gate.Refused, "codex exec"):
                self.ledger.start(ask)

    def test_a_run_above_five_needs_a_yes(self):
        self.start(5)
        with self.assertRaisesRegex(gate.Refused, "above 5 USD"):
            self.start(5.01)
        self.start(5.01, approved="Phillip, 29 Dec 14:05: yes", approved_day="Phillip, 29 Dec 14:05: yes")

    def test_parallel_starts_cannot_pass_the_budget(self):
        def attempt(_):
            try:
                return self.start(3)
            except gate.Refused:
                return None

        with ThreadPoolExecutor(20) as pool:
            started = [run for run in pool.map(attempt, range(40)) if run]
        self.assertEqual(len(started), 3)
        self.assertEqual(self.ledger.day(), (0, 9))

    def test_a_closed_run_gives_back_what_it_did_not_use(self):
        first = self.start(5)
        self.start(5)
        with self.assertRaisesRegex(gate.Refused, "10 USD for a UTC day"):
            self.start(1)
        self.call(first, 0.5, 1)
        self.ledger.close(first["id"])
        self.start(4)
        with self.assertRaises(gate.Refused):
            self.start(0.1)
        with self.assertRaisesRegex(gate.Refused, "approved-day"):
            self.start(6, approved="Phillip, 29 Dec: yes, 6 USD")  # A yes to the size is no yes to the day.
        self.assertAlmostEqual(self.start(0.1, approved_day="Phillip, 29 Dec: yes")["day"], 10.1)

    def test_no_call_starts_when_the_calls_of_the_day_cost_the_budget(self):
        first, second = self.start(5), self.start(5)
        yes = self.start(1, approved_day="Phillip, 29 Dec: yes")
        self.call(first, 0.1, 10.05)
        with self.assertRaisesRegex(gate.Refused, "10 USD for a UTC day"):
            self.call(second, 0.1, 0.1)
        self.call(yes, 0.1, 0.1)

    def test_a_yes_for_the_day_ends_with_the_day(self):
        kept = self.start(3, approved_day="Phillip, 29 Dec: yes", keep=True)
        self.now += 86400
        self.call(self.start(5), 0.1, 10.05)
        with self.assertRaisesRegex(gate.Refused, "10 USD for a UTC day"):
            self.call(kept, 0.1, 0.1)

    def test_a_waiting_call_gives_up_and_is_not_sent_for_a_client_that_left(self):
        run = self.start(1)
        first = self.ledger.take(run["token"], "gpt-6-luna", 0.9)
        with patch.object(gate, "WAIT", 0.2), self.assertRaisesRegex(gate.Refused, "stops here"):
            self.ledger.take(run["token"], "gpt-6-luna", 0.9)
        threading.Timer(0.1, self.ledger.settle, (first, 0)).start()
        with self.assertRaisesRegex(gate.Refused, "client left"):
            self.ledger.take(run["token"], "gpt-6-luna", 0.9, lambda: True)
        self.assertEqual(self.ledger.used(run["id"]), 0)

    def test_a_record_of_an_older_gate_keeps_its_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            old = sqlite3.connect(f"{folder}/gate.db")
            old.execute("""create table run (id text primary key, token text unique, worker text, reason text, usd real, approved text,
                folder text, command text, at real, last real, until real, closed integer default 0)""")
            old.execute("insert into run values ('a1', 'x', 'w', 'r', 2, '', '', '', ?, ?, ?, 0)", (self.now, self.now, self.now + 9))
            old.commit()
            old.close()
            for _ in range(2):
                self.assertEqual(gate.Ledger(f"{folder}/gate.db", lambda: self.now).day(), (0, 2))

    def test_an_idle_run_frees_its_amount_and_takes_it_again(self):
        first = self.start(5)
        self.call(first, 1, 1)
        self.now += gate.IDLE + 1
        other = self.start(5)
        with self.assertRaisesRegex(gate.Refused, "10 USD for a UTC day"):
            self.start(5)
        self.call(first, 1, 1)
        self.now += gate.IDLE + 1
        self.start(5)
        with self.assertRaisesRegex(gate.Refused, "10 USD for a UTC day"):
            self.call(other, 1, 1)

    def test_the_budget_starts_again_at_midnight_utc(self):
        first = self.start(5)
        self.call(first, 5, 5)
        self.start(5)
        self.now += 86400
        self.start(5)
        self.start(5)

    def test_a_run_stops_at_its_own_amount_with_parallel_calls(self):
        run = self.start(1)

        def one(_):
            try:
                call = self.ledger.take(run["token"], "gpt-6-luna", 0.3)
            except gate.Refused as refusal:
                return str(refusal)
            time.sleep(0.01)
            self.ledger.settle(call, 0.1)
            return None

        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(one, range(40)))
        used = self.ledger.used(run["id"])
        self.assertLessEqual(used, 1)
        self.assertGreater(used, 0.7)
        self.assertIn("stops here", next(filter(None, answers)))

    def test_a_broken_answer_keeps_its_estimate(self):
        run = self.start(1)
        self.call(run, 0.4, None)
        self.assertAlmostEqual(self.ledger.used(run["id"]), 0.4)

    def test_a_closed_or_old_run_makes_no_call(self):
        run, old = self.start(1), self.start(1)
        self.ledger.close(run["id"])
        with self.assertRaisesRegex(gate.Refused, "closed this run"):
            self.call(run, 0.1, 0.1)
        self.now += gate.LIFE + 1
        with self.assertRaisesRegex(gate.Refused, "closed this run"):
            self.call(old, 0.1, 0.1)
        kept = self.start(1, keep=True)
        self.now += 6 * 86400
        self.call(kept, 0.1, 0.1)

    def test_cost(self):
        usage = {"input_tokens": 1_000_000, "input_tokens_details": {"cached_tokens": 500_000, "cache_write_tokens": 100_000},
                 "output_tokens": 100_000}
        answer = {"usage": usage, "output": [{"type": "web_search_call"}, {"type": "message"}]}
        self.assertAlmostEqual(gate.cost_of("gpt-6.2-sol", json.dumps(answer).encode()), 0.8 + 0.05 + 0.25 + 1 + 0.01)
        stream = b'data: {"type":"x","response":{"usage":null}}\n\ndata: ' + json.dumps({"response": answer}).encode() + b"\n\n"
        self.assertAlmostEqual(gate.cost_of("gpt-6.2-sol-2026-11-02", stream), 2.11)
        chat = {"usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0}}
        self.assertAlmostEqual(gate.cost_of("gpt-6-luna", json.dumps(chat).encode()), 0.1)
        self.assertIsNone(gate.cost_of("gpt-6-luna", b"data: {}\n\n"))
        with self.assertRaisesRegex(gate.Refused, "no price"):
            gate.price("gpt-9", 1, 0, 0, 0)


class OpenAI(BaseHTTPRequestHandler):
    """Stands in for OpenAI: 1 million output tokens of gpt-6-luna cost 0.50 USD."""
    seen = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append((self.path, self.headers["Authorization"], body))
        self.send_response(400 if body.get("bad") else 200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b'data: {"type":"delta"}\n\n')
        self.wfile.flush()
        if not body.get("cut"):
            self.wfile.write(b'data: {"response":{"usage":{"input_tokens":0,"output_tokens":1000000}}}\n\n')


class Whole(ScratchHome):
    def setUp(self):
        super().setUp()
        OpenAI.seen = []
        openai = ThreadingHTTPServer(("127.0.0.1", 0), OpenAI)
        threading.Thread(target=openai.serve_forever, daemon=True).start()
        self.addCleanup(openai.server_close)
        self.addCleanup(openai.shutdown)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.data = self.home / "data"
        self.write(self.data / "key", "sk-the-real-key\n")
        self.server = subprocess.Popen([sys.executable, GATE, "serve", self.data, "--host", "127.0.0.1", "--port", str(self.port)],
                                       env={**os.environ, "MODEL_GATE_UPSTREAM": f"http://127.0.0.1:{openai.server_port}"})
        self.addCleanup(self.server.wait)
        self.addCleanup(self.server.kill)
        self.env["MODEL_GATE_PORT"] = str(self.port)
        self.stub("t3-note", f'echo "$*" >>"{self.home}/notes"')
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.05)
        self.calls = self.write(self.home / "calls.py", """
import json, os, sys, urllib.request, urllib.error
for body in sys.argv[1:]:
    ask = urllib.request.Request(os.environ["MODEL_STUB_URL"] + "/api.openai.com/v1/responses", body.encode(),
                                 {"Authorization": "Bearer " + os.environ["FN_OPENAI_API_KEY"]})
    try:
        print(urllib.request.urlopen(ask).read().decode().count("data:"))
    except urllib.error.HTTPError as error:
        print(error.code, error.read().decode())
print(os.environ["OPENAI_API_KEY"], os.environ["OPENAI_BASE_URL"], os.environ["FN_MODEL_STUB_URL"])
""")

    def gate(self, *words, exit_code=0):
        return self.run_script(GATE, *words, exit_code=exit_code)

    def paid(self, usd, *bodies, options=(), exit_code=0):
        return self.gate("run", "--worker", "w", "--reason", WHY, "--usd", usd, *options, "--", sys.executable, self.calls,
                         *(json.dumps({"model": "gpt-6-luna", **body}) for body in bodies), exit_code=exit_code)

    def test_without_a_reason_there_is_no_key_and_the_cli_is_named(self):
        result = self.gate("run", "--", sys.executable, self.calls, exit_code=1)
        self.assertIn("codex exec", result.stderr)
        self.assertEqual((result.stdout, OpenAI.seen), ("", []))

    def test_a_small_run_works_and_never_sees_the_key(self):
        result = self.paid("2", {}, {"bad": 1})
        self.assertEqual(result.stdout.splitlines()[0], "2")
        self.assertIn("used 0.50 of 2 USD in 2 calls", result.stderr)
        self.assertEqual({(path, key) for path, key, _ in OpenAI.seen}, {("/v1/responses", "Bearer sk-the-real-key")})
        self.assertIn("sk-gate-", result.stdout)
        self.assertNotIn("the-real-key", result.stdout + result.stderr)
        self.assertIn(f"http://host.docker.internal:{self.port}", result.stdout)
        self.assertIn("0.50 USD used and 0.00 USD reserved of 10 USD", self.gate("status").stdout)
        self.assertFalse((self.home / "notes").exists())

    def test_a_large_run_is_refused_until_phillip_says_yes(self):
        self.assertIn("above 5 USD", self.paid("6", {}, exit_code=1).stderr)
        self.assertEqual(OpenAI.seen, [])
        self.paid("6", {}, options=("--approved", "Phillip, 29 Dec: yes"))
        self.assertRegex((self.home / "notes").read_text(), "with your yes.*The day then has 6.00 of 10 USD")

    def test_a_running_job_stops_at_its_amount(self):
        result = self.paid("1.2", {}, {}, {}, {})
        self.assertEqual(len(OpenAI.seen), 3)
        self.assertIn("stops here", result.stdout)

    def test_a_cut_answer_and_a_model_without_a_price(self):
        result = self.paid("1", {"cut": 1, "max_output_tokens": 2000}, {"model": "gpt-9"}, {"background": True}, {"service_tier": "priority"})
        self.assertIn("service_tier", result.stdout)
        self.assertIn("no price for the model gpt-9", result.stdout)
        self.assertIn("background", result.stdout)
        self.assertEqual(len(OpenAI.seen), 1)
        with sqlite3.connect(self.data / "gate.db") as db:
            self.assertGreaterEqual(db.execute("select usd from call").fetchone()[0], 0.001)

    def test_parallel_commands_share_the_budget(self):
        ask = [sys.executable, GATE, "run", "--worker", "w", "--reason", WHY, "--usd", "3", "--keep", "--", "true"]
        started = [subprocess.Popen(list(map(str, ask)), env=self.env, stderr=subprocess.DEVNULL) for _ in range(12)]
        self.assertEqual(sum(one.wait() == 0 for one in started), 3)

    def test_no_gate_or_no_readable_budget_means_no_key(self):
        with sqlite3.connect(self.data / "gate.db") as db:
            db.execute("drop table call")
        self.assertIn("the budget cannot be read", self.paid("1", {}, exit_code=1).stderr)
        self.server.kill()
        self.server.wait()
        self.assertIn("there is no paid key", self.paid("1", {}, exit_code=1).stderr)
        self.assertEqual(OpenAI.seen, [])

    def test_the_run_closes_and_keeps_the_exit_code_of_the_command(self):
        self.gate("run", "--worker", "w", "--reason", WHY, "--usd", "5", "--", "sh", "-c", "exit 7", exit_code=7)
        self.assertIn("0.00 USD reserved", self.gate("status").stdout)
        self.gate("run", "--worker", "w", "--reason", WHY, "--usd", "5", "--keep", "--", "true")
        self.assertIn("5.00 USD reserved", self.gate("status").stdout)


if __name__ == "__main__":
    unittest.main()
