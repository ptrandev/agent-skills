from scratch import T3, ScratchHome


class FrontOfHc(ScratchHome):
    def setUp(self):
        super().setUp()
        self.bin = self.home / ".local/bin"
        self.write(self.bin / "herdr-core", '#!/bin/sh\necho "core $*"\n', 0o755)
        (self.bin / "hc").symlink_to("herdr-core")
        self.write(self.bin / "t3-hc", (T3 / "bin/t3-hc").read_text(), 0o755)
        self.write(self.bin / "t3-tell", '#!/bin/sh\n[ "$1" = worker ] && { echo "t3 $1: $2"; exit 0; }\n'
                   '[ "$1" = broken ] && exit 1\nexit 3\n', 0o755)
        self.hc = self.bin / "hc"

    def out(self, *args, exit_code=0):
        return self.run_script(self.hc, *args, exit_code=exit_code).stdout.strip()

    def test_on_and_off(self):
        for _ in range(2):  # A second run must not make hc call itself.
            self.run_script(self.bin / "t3-hc", "on")
        self.assertEqual(self.out("ls", "--all"), "core ls --all")
        for _ in range(2):
            self.run_script(self.bin / "t3-hc", "off")
        self.assertEqual(self.out("send", "worker", "x"), "core send worker x")

    def test_refuses_a_real_file(self):
        self.hc.unlink()
        self.write(self.hc, "#!/bin/sh\n", 0o755)
        self.run_script(self.bin / "t3-hc", "on", exit_code=1)

    def test_desktop(self):
        self.write(self.home / ".herdr/orchestrator/t3-thread", "me\n")
        self.run_script(self.bin / "t3-hc", "on")
        self.assertEqual(self.out("send", "worker", "two  words"), "t3 worker: two  words")
        self.assertEqual(self.out("send", "desktop/worker", "x"), "t3 worker: x")
        self.assertEqual(self.out("send", "terminal", "x"), "core send terminal x")
        self.assertEqual(self.out("send", "--force", "worker", "x"), "core send --force worker x")
        self.assertEqual(self.out("send", "broken", "x", exit_code=1), "")

    def test_the_file_owner_decides(self):
        self.write(self.home / ".herdr/orchestrator/t3-thread", "me\n")
        self.write(self.home / ".config/herdr-core/local.env", "HERDR_ROLE=laptop\n")
        self.run_script(self.bin / "t3-hc", "on")
        owner = self.write(self.home / ".herdr/orchestrator/owner", "laptop 2027-01-02T00:00:00Z\n")
        self.assertEqual(self.out("send", "worker", "x"), "t3 worker: x")
        self.assertEqual(self.out("send", "laptop/worker", "x"), "t3 worker: x")
        owner.write_text("desktop 2027-01-03T00:00:00Z\n")
        self.assertIn("core exec --on desktop", self.out("send", "orchestrator", "x"))

    def test_another_home(self):
        self.run_script(self.bin / "t3-hc", "on")
        self.env["HOME"] = str(self.home / "elsewhere")
        self.assertEqual(self.out("ls"), "core ls")

    def test_laptop_asks_the_desktop(self):
        self.run_script(self.bin / "t3-hc", "on")
        for name in ("desktop/orchestrator", "orchestrator"):
            self.assertIn("core exec --on desktop", self.out("send", name, "x"))
        self.assertEqual(self.out("send", "local", "x"), "core send local x")
