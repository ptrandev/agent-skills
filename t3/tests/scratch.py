"""A temporary home folder for the t3 scripts, with stand-ins for the herdr-* commands."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

T3 = Path(__file__).resolve().parents[1]
HERDR = T3.parent / "herdr"


class ScratchHome(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="t3-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve() / "home"
        self.stubs = self.home / "stub-bin"
        self.stubs.mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("HC_", "HERDR_", "T3", "XDG_", "CLAUDE", "CODEX", "GIT_"))}
        self.env.update(HOME=str(self.home), PATH=f"{self.stubs}:{self.env['PATH']}",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")

    def write(self, path, text, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        return path

    def stub(self, name, body):
        self.write(self.stubs / name, f"#!/usr/bin/env bash\n{body}\n", 0o755)

    def run_script(self, *command, exit_code=0):
        result = subprocess.run([str(part) for part in command], env=self.env, cwd=self.home,
                                stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        return result
