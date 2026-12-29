"""t3-note: the digest and the summary for Phillip."""

import sys
from datetime import datetime

from scratch import T3, ScratchHome
from test_timers import module_of


class Note(ScratchHome):
    def setUp(self):
        super().setUp()
        self.folder = self.home / ".herdr/orchestrator"
        self.digest = self.folder / "digest.md"
        self.thread = self.write(self.folder / "t3-thread", "me\n")
        self.stub_t3()

    def note(self, *args, exit_code=0):
        return self.run_script(T3 / "bin/t3-note", *args, exit_code=exit_code)

    def test_line(self):
        self.write(self.digest, "- 2020-01-01T00:00:00Z old: gone after a week\n")
        self.note("alert-watch", "nothing\n  new")
        self.note("goal", "97.5% complete: good", "--for-phillip")
        first, second = self.digest.read_text().splitlines()
        self.assertRegex(first, r"^- 20\d\d-\d\d-\d\dT[\d:]{8}Z alert-watch: nothing new$")
        self.assertRegex(second, r"Z goal \[for Phillip\]: 97\.5% complete: good$")

    def test_refuses_a_wrong_name(self):
        self.note("two words", "x", exit_code=1)
        self.note("alone", exit_code=2)
        self.assertFalse(self.digest.exists())

    def test_goes_to_the_desktop_from_another_machine(self):
        self.thread.unlink()
        self.stub("hc", f'printf "%s\\n" "$@" >"{self.home}/hc-call"')
        self.note("far", "a result", "--for-phillip")
        self.assertEqual((self.home / "hc-call").read_text().splitlines()[-5:], ["sh", "t3-note", "far", "a result", "--for-phillip"])
        self.assertFalse(self.digest.exists())

    def past(self, *lines):
        self.write(self.digest, "".join(f"- 2026-01-02T03:0{number}:00Z {line}\n" for number, line in enumerate(lines)))

    def test_summary_goes_once(self):
        self.past("a: quiet")
        self.note("--send")
        self.assertEqual(self.t3_calls("send"), [])
        self.past("a: quiet", "b [for Phillip]: a result")
        self.note("--send")
        (call,) = self.t3_calls("send")
        self.assertEqual(call[0], "me")
        self.assertIn("- b: a result", call[1])
        self.assertNotIn("quiet", call[1])
        self.note("--send")
        self.assertEqual(self.t3_calls("send"), [])

    def test_failed_summary_comes_again(self):
        self.past("b [for Phillip]: a result")
        self.write(self.home / "t3-fails", "send")
        self.note("--send", exit_code=1)
        (self.home / "t3-fails").unlink()
        self.t3_calls("send")
        self.note("--send")
        self.assertEqual(len(self.t3_calls("send")), 1)

    def test_times_of_the_summary(self):
        sys.modules["threads"] = module_of("threads", T3 / "lib/threads.py")
        script = module_of("t3_note", T3 / "bin/t3-note")
        for now, due in (("2026-12-28T08:59:00", "2026-12-27T18:00:00"), ("2026-12-28T09:00:00", "2026-12-28T09:00:00"),
                         ("2026-12-28T23:00:00", "2026-12-28T18:00:00")):
            self.assertEqual(script.last_time(datetime.fromisoformat(now)), datetime.fromisoformat(due))
        entries = [("2026-12-28T12:00:00Z", "a [for Phillip]: before"), ("2026-12-28T14:00:00Z", "b [for Phillip]: new"),
                   ("2026-12-28T20:00:00Z", "c: it says [for Phillip]"), ("2026-12-28T23:00:00Z", "d [for Phillip]: next time")]
        self.assertEqual(script.summary(entries, "2026-12-28T14:00:00Z", "2026-12-28T23:00:00Z"), ["- b: new"])
