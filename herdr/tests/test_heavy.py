"""The memory limit of herdr-heavy. It needs Linux with a systemd user session."""

import subprocess
import unittest
from pathlib import Path

HEAVY = str(Path(__file__).resolve().parents[1] / "bin/herdr-heavy")
SYSTEMD = subprocess.run("systemctl --user show-environment", shell=True, capture_output=True).returncode == 0
GROUP = 'cat /sys/fs/cgroup$(sed -n "s/^0:://p" /proc/self/cgroup)/'


@unittest.skipUnless(SYSTEMD, "no systemd user session")
class HeavyTest(unittest.TestCase):
    def heavy(self, *command):
        return subprocess.run([HEAVY, "replay", *command], capture_output=True, text=True, timeout=60)

    def test_keeps_arguments_and_exit_code(self):
        done = self.heavy("bash", "-c", 'echo "[$1]"; exit 7', "x", 'a  b "c"')
        self.assertEqual((done.stdout, done.returncode), ('[a  b "c"]\n', 7))

    def test_job_has_a_memory_limit_and_no_swap(self):
        done = self.heavy("bash", "-c", f"{GROUP}memory.max; {GROUP}memory.swap.max")
        self.assertEqual(done.stdout.split(), [str(2 * 1024**3), "0"])

    def test_browser_cannot_leave_the_limit(self):
        done = self.heavy("bash", "-c", 'echo "$DBUS_SESSION_BUS_ADDRESS"')
        self.assertEqual(done.stdout, "disabled:\n")

    def test_says_when_the_job_reached_its_limit(self):
        done = self.heavy("python3", "-c", "b = [bytearray(100 * 1024**2) for _ in range(30)]")
        self.assertEqual(done.returncode, 137)
        self.assertIn("reached its limit of 2 GB", done.stderr)


if __name__ == "__main__":
    unittest.main()
