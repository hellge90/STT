"""Light tests for the problem report: nothing private may end up in it."""
import ast, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "STTLinux"))
import presets, report

OLD_LOG = r"""2026-12-25 10:00:00 model small on CPU ready in 1.0s, hotkey F11, wake phrase 'Secret phrase'
2026-12-25 10:00:09 8.2s audio -> 0.96s [en] 'My password is swordfish'
2026-12-25 10:00:19 3.1s audio -> 0.50s [no] "It's a secret"
  File "C:\Users\Jane Doe\AppData\Local\Programs\STTDictation\stt_windows.py", line 5
OSError: 'C:\\Users\\Jane Doe\\x' and /home/jane/.cache/x
2026-12-25 10:00:20 pasted into WoW chat"""
PRIVATE = ("swordfish", "secret", "Secret", "Jane", "jane", "Doe")


def build(log=OLD_LOG, **kw):
    found = {"setting": "light", "specs": {"ram_gb": 15.8, "cores": 8, "gpu": None, "vram_gb": None, "cuda": False}}
    with mock.patch.object(presets, "saved", lambda: found):
        return report.build(log, {"model": "auto", "wake": ""}, **kw)


class Report(unittest.TestCase):
    def test_nothing_private(self):
        text = build()
        for word in PRIVATE:
            self.assertNotIn(word, text)
        for useful in ("model small on CPU ready in 1.0s", "8.2s audio -> 0.96s [en]", "line 5", "pasted into WoW chat",
                       "Light (no usable NVIDIA card, 16 GB memory", "model: auto", "wake: -", report.VERSION):
            self.assertIn(useful, text)

    def test_clean_twice_is_the_same(self):
        self.assertEqual(report.clean(report.clean(OLD_LOG)), report.clean(OLD_LOG))

    def test_new_log_line(self):
        line = report.heard(8.2, 0.96, "en", "My password is swordfish")
        self.assertEqual(line, "8.2s audio -> 0.96s [en] 4 words")
        self.assertEqual(report.clean(line), line)
        self.assertEqual(report.heard(1, 1, "en", ""), "1.0s audio -> 1.00s [en] 0 words")

    def test_last_sentence_only_when_ticked(self):
        self.assertNotIn("last thing", build())
        self.assertIn("**The last thing it typed:** Red Star", build(last="Red Star"))
        self.assertIn("(nothing yet)", build(last=""))
        self.assertIn("**What happened:** Too slow", build(problem=" Too slow\n"))

    def test_log_stays_inside_its_block_and_short(self):
        self.assertEqual(build("```\n" * 5).count("```"), 2)
        self.assertLess(len(build("x\n" * 5000).splitlines()), report.LOG_LINES + 20)
        self.assertIn("(the log is empty)", build(""))

    def test_last_sentence_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "last")
            self.assertEqual(report.last_sentence(path), "")
            report.remember(path, "Hei på deg")
            self.assertEqual(report.last_sentence(path), "Hei på deg")
            report.remember(path, "")
            self.assertEqual(report.last_sentence(path), "")
            report.remember(os.path.join(d, "missing", "x"), "no crash")

    def test_programs_never_log_the_text(self):
        for program in ("STTLinux/stt_daemon.py", "STTWindows/stt_windows.py"):
            with open(os.path.join(ROOT, program), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "log":
                    for arg in call.args:
                        if isinstance(arg, ast.Call) and ast.unparse(arg.func) == "report.heard":
                            continue
                        names = {n.id for n in ast.walk(arg) if isinstance(n, ast.Name)}
                        self.assertFalse(names & {"text", "rest"}, f"{program}:{call.lineno}")

    def test_same_in_both_versions(self):
        files = []
        for folder in ("STTLinux", "STTWindows"):
            with open(os.path.join(ROOT, folder, "report.py"), "rb") as f:
                files.append(f.read())
        self.assertEqual(*files)


if __name__ == "__main__":
    unittest.main()
