"""t3-backup: a good copy, the old copies, and the other machine."""

import gzip
import sqlite3
import time

from scratch import T3, ScratchHome


class Backup(ScratchHome):
    def setUp(self):
        super().setUp()
        self.state = self.home / ".t3/userdata/statev2.sqlite"
        self.state.parent.mkdir(parents=True)
        with sqlite3.connect(self.state) as db:
            db.execute("create table t (x)")
            db.execute("insert into t values ('kept')")
            db.execute("insert into t values (hex(randomblob(7000000)))")  # More than one part.
        self.write(self.state.with_name("settings.json"), "{}")
        self.folder = self.home / ".herdr/backups/t3"
        self.name = f"t3-{time.strftime('%Y-%m-%d')}.sqlite.gz"
        self.env["HERDR_PEER"] = "laptop"
        self.stub("hc", 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')

    def run_it(self, exit_code=0):
        return self.run_script(T3 / "bin/t3-backup", exit_code=exit_code).stdout

    def test_copy_here_and_there(self):
        self.assertIn("copied to laptop", self.run_it())
        there = [path for path in self.home.glob(".herdr/backups/t3-*/*")]
        self.assertEqual([path.name for path in there], [self.name])
        for packed in (self.folder / self.name, there[0]):
            plain = self.write(self.home / "plain.sqlite", "")
            plain.write_bytes(gzip.decompress(packed.read_bytes()))
            with sqlite3.connect(plain) as db:
                self.assertEqual(db.execute("select x from t limit 1").fetchall(), [("kept",)])
        self.assertEqual(oct((self.folder / self.name).stat().st_mode)[-3:], "600")

    def test_keeps_seven_days(self):
        for day in range(1, 10):
            self.write(self.folder / f"t3-2026-01-0{day}.sqlite.gz", "")
        self.run_it()
        self.assertEqual(len(list(self.folder.glob("t3-*"))), 7)
        self.assertTrue((self.folder / self.name).exists())

    def test_other_machine_is_away(self):
        self.stub("hc", "echo away >&2; exit 1")
        self.assertIn("not copied to laptop: away", self.run_it())

    def test_failure_tells_the_orchestrator(self):
        self.state.write_text("this is not a database, and it is long enough to be read as one" * 20)
        self.write(self.home / ".local/bin/t3-tell", f'#!/bin/sh\necho "$1" >{self.home}/told\n', 0o755)
        self.run_it(exit_code=1)
        self.assertEqual((self.home / "told").read_text(), "orchestrator\n")
        self.assertEqual(list(self.folder.glob("*.gz")), [])
