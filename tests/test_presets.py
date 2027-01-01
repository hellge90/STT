"""Light tests with made-up specs: no model is loaded and no graphics card is used.
Run from the project folder:  python3 -m unittest discover tests
"""
import ast, os, subprocess, sys, tempfile, types, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "STTLinux"))
import presets


def read(*path):
    with open(os.path.join(ROOT, *path), "rb") as f:
        return f.read()


def specs(**changes):
    return {"ram_gb": 31.2, "cores": 8, "gpu": "NVIDIA Test", "vram_gb": 12.0, "cuda": True, **changes}


saves = []  # what load_model() saved


def load_model(program, model="auto", device="auto", found="high", cuda=1, gpu_works=True, lang="auto", langs=("en", "no"),
               failed=False):
    """Run load_model() from one of the programs with a pretend speech engine. Returns (result, models asked for)."""
    tree = ast.parse(read(program))
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_model")
    asked = []
    saves.clear()

    def whisper(name, device, compute_type):
        asked.append((name, device, compute_type))
        if device == "cuda" and not gpu_works:
            raise RuntimeError("no CUDA libraries")
        return mock.Mock()

    scope = {"presets": presets, "whisper": whisper, "MODEL": model, "DEVICE": device, "RATE": 16000,
             "LANG": lang, "LANGS": list(langs),
             "np": mock.Mock(), "log": lambda *a: None}
    fakes = {"ctranslate2": types.SimpleNamespace(get_cuda_device_count=lambda: cuda), "numpy": mock.Mock()}
    with mock.patch.dict(sys.modules, fakes), \
            mock.patch.object(presets, "saved", lambda: {"setting": found, "specs": specs(), "card_failed": failed}), \
            mock.patch.object(presets, "save", saves.append):
        exec(compile(ast.Module([func], []), program, "exec"), scope)
        return scope["load_model"]()[1:], asked


class Pick(unittest.TestCase):
    def test_three_settings(self):
        self.assertEqual(presets.pick(specs()), "high")
        self.assertEqual(presets.pick(specs(vram_gb=4.0)), "balanced")
        self.assertEqual(presets.pick(specs(gpu=None, vram_gb=None, cuda=False)), "light")

    def test_limits(self):
        for vram, want in ((2.0, "light"), (3.0, "balanced"), (5.9, "balanced"), (6.0, "high")):
            self.assertEqual(presets.pick(specs(vram_gb=vram)), want, vram)
        self.assertEqual(presets.pick(specs(ram_gb=6.9)), "light")
        self.assertEqual(presets.pick(specs(ram_gb=7.6)), "high")  # what a PC with 8 GB reports

    def test_unreadable_gives_light(self):
        for missing in ("ram_gb", "cores", "vram_gb"):
            self.assertEqual(presets.pick(specs(**{missing: None})), "light", missing)
        self.assertEqual(presets.pick(specs(cuda=False)), "light")
        self.assertEqual(presets.pick({}), "light")


class ReadSpecs(unittest.TestCase):
    def smi(self, out="", code=0, **kw):
        return mock.patch.object(presets.subprocess, "run", return_value=mock.Mock(stdout=out, returncode=code), **kw)

    def test_card(self):
        with self.smi("NVIDIA GeForce RTX 3060, 12288\n"):
            self.assertEqual(presets.nvidia_card(), ("NVIDIA GeForce RTX 3060", 12.0))
        with self.smi("Small, 2048\nBig, 8188\n"):
            self.assertEqual(presets.nvidia_card(), ("Big", 8.0))

    def test_no_card(self):
        for out, code in (("", 0), ("driver problem", 9), ("Odd card, [N/A]\n", 0), ("nonsense", 0)):
            with self.smi(out, code):
                self.assertEqual(presets.nvidia_card(), (None, None), out)
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("nvidia-smi", 10), PermissionError()):
            with mock.patch.object(presets.subprocess, "run", side_effect=error):
                self.assertEqual(presets.nvidia_card(), (None, None))

    def test_cuda(self):
        for engine, want in ((None, False), (types.SimpleNamespace(get_cuda_device_count=lambda: 0), False),
                             (types.SimpleNamespace(get_cuda_device_count=lambda: 1), True)):
            with mock.patch.dict(sys.modules, {"ctranslate2": engine}):  # None: can't be imported
                self.assertEqual(presets.has_cuda(), want)

    def test_ram(self):
        self.assertGreater(presets.ram_gb(), 0)

    def test_ram_windows(self):
        import ctypes
        self.assertEqual(ctypes.sizeof(presets._MemoryStatus), 64)  # the size Windows expects

        def status(ref):
            ref._obj.total = 16 * 1024 ** 3
            return 1
        dll = mock.Mock()
        with mock.patch.object(presets, "os", mock.Mock(wraps=os, name="os")) as fake, \
                mock.patch.object(ctypes, "windll", dll, create=True):
            fake.name = "nt"
            dll.kernel32.GlobalMemoryStatusEx = status
            self.assertEqual(presets.ram_gb(), 16.0)
            dll.kernel32.GlobalMemoryStatusEx = lambda ref: 0
            self.assertIsNone(presets.ram_gb())


class Saving(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in (("SAVED", os.path.join(folder.name, "new", "detected.json")), ("read_specs", specs)):
            p = mock.patch.object(presets, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_detect_save_forget(self):
        self.assertIsNone(presets.saved())
        self.assertEqual(presets.detect()["setting"], "high")
        self.assertEqual(presets.saved(), {"setting": "high", "specs": specs()})
        presets.forget()
        self.assertIsNone(presets.saved())
        presets.forget()

    def test_damaged_file(self):
        presets.detect()
        for text in ("", "{", "[]", '{"setting": "huge", "specs": {}}', '{"setting": "high"}', '{"setting": [], "specs": {}}'):
            with open(presets.SAVED, "w") as f:
                f.write(text)
            self.assertIsNone(presets.saved(), text)

    def test_cannot_save(self):
        with mock.patch.object(presets.os, "makedirs", side_effect=PermissionError()):
            self.assertEqual(presets.detect()["setting"], "high")

    def test_download(self):
        self.assertEqual(presets.model_to_download("auto", "auto"), "large-v3-turbo")
        self.assertEqual(presets.model_to_download("auto", "cpu"), "base")
        self.assertEqual(presets.model_to_download("medium", "auto"), "medium")
        self.assertEqual(presets.model_to_download("auto", "cpu", "auto", "en"), "base.en")
        self.assertEqual(presets.model_to_download("auto", "cpu", "auto", "en,no"), "base")


class LoadModel(unittest.TestCase):
    def each(self, want, asked=None, **kw):
        for program in ("STTLinux/stt_daemon.py", "STTWindows/stt_windows.py"):
            with self.subTest(program):
                result, calls = load_model(program, **kw)
                self.assertEqual(result, want)
                if asked:
                    self.assertEqual(calls, asked)

    def test_automatic(self):
        self.each(("large-v3-turbo", "GPU"), [("large-v3-turbo", "cuda", "float16")], found="high")
        self.each(("small", "GPU"), [("small", "cuda", "float16")], found="balanced")
        self.each(("base", "CPU"), [("base", "cpu", "int8")], found="light")

    def test_graphics_card_fails(self):
        self.each(("base", "CPU"), found="high", gpu_works=False)
        self.each(("base", "CPU"), [("base", "cpu", "int8")], found="high", cuda=0)

    def test_window_shows_what_runs(self):
        for program in ("STTLinux/stt_daemon.py", "STTWindows/stt_windows.py"):
            for broken in ({"gpu_works": False}, {"cuda": 0}):
                load_model(program, **broken)
                self.assertEqual(saves[0]["setting"], "high")  # so the card is tried again next time
                self.assertEqual(presets.describe(saves[0]), "Light (NVIDIA Test could not be used, see the log, "
                                 "31 GB memory, 8 processor threads)")
                load_model(program, failed=True, **broken)
                self.assertEqual(saves, [])  # nothing new to save
            load_model(program, failed=True)  # the card works again
            self.assertTrue(presets.describe(saves[0]).startswith("High accuracy"))
            for fine in ({}, {"found": "light"}, {"device": "cpu"}):
                load_model(program, **fine)
                self.assertEqual(saves, [])

    def test_your_own_choice_wins(self):
        self.each(("medium", "GPU"), model="medium", found="light")
        self.each(("medium", "CPU"), model="medium", found="high", cuda=0)
        self.each(("base", "CPU"), model="light", found="high")
        self.each(("small", "CPU"), model="balanced", found="light", cuda=0)
        self.each(("large-v3-turbo", "GPU"), model="high", found="light")

    def test_only_english(self):
        for english in ({"langs": ["en"]}, {"lang": "en"}):
            self.each(("base.en", "CPU"), [("base.en", "cpu", "int8")], found="light", **english)
            self.each(("base.en", "CPU"), found="high", gpu_works=False, **english)
            self.each(("base.en", "CPU"), model="light", **english)
            self.each(("large-v3-turbo", "GPU"), found="high", **english)
            self.each(("base", "CPU"), model="base", cuda=0, **english)
        for other in ({"langs": []}, {"langs": ["de"]}, {"lang": "no", "langs": ["en"]}):
            self.each(("base", "CPU"), found="light", **other)

    def test_device_setting(self):
        self.each(("base", "CPU"), [("base", "cpu", "int8")], device="cpu", found="high")
        self.each(("small", "CPU"), model="balanced", device="cpu")
        self.each(("base", "GPU"), device="cuda", found="light")


class Files(unittest.TestCase):
    def test_same_in_both_versions(self):
        self.assertEqual(read("STTLinux", "presets.py"), read("STTWindows", "presets.py"))

    def test_describe(self):
        text = presets.describe({"setting": "high", "specs": specs()})
        self.assertEqual(text, "High accuracy (NVIDIA Test with 12 GB, 31 GB memory, 8 processor threads)")
        self.assertIn("no usable NVIDIA card", presets.describe({"setting": "light", "specs": {}}))
        self.assertTrue(presets.describe({"setting": "high", "specs": specs()}, "cpu").startswith("Light"))
        self.assertEqual(presets.describe(None), "Not checked yet")


if __name__ == "__main__":
    unittest.main()
