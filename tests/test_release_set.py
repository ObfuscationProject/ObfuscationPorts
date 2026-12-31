import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from scripts import release_set as release


class ReleaseSet(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(tmp)
        sdk = self.base / "sdk"
        sdk.mkdir()
        target = dict(arch="mips", mode="release", target_release="0.1")
        (sdk / "manifest.json").write_text(json.dumps(target))
        self.args = SimpleNamespace(name="release-small", sdk=sdk, sdk_sha256=release.digest(sdk / "manifest.json"),
                                    toolchain=self.base, ppc_clang=None, arch="mips", mode="release", archives=self.base,
                                    out=self.base / "set", keep_going=False)
        self.calls = []

    def produce(self, command, *, cwd, env, check):
        name = command[4]
        self.calls.append(name)
        work = Path(command[command.index("--out") + 1])
        project = cwd / "packages" / name
        spec = json.loads((project / "app.json").read_bytes())
        if name in release.STAGES:
            path = work / "stages" / name
            path.mkdir(parents=True)
            data = dict(name=name, version=spec["version"], architecture="mips", mode="release",
                        sdk_sha256=env["OK_APP_SHA256"], sources={p["archive"]: p["sha256"] for p in spec["archives"]})
            (path / "manifest.json").write_text(json.dumps(data))
        else:
            filename = f"{name}-{spec['version']}.oap"
            for sub in ("repo", "records"):
                (work / sub).mkdir(exist_ok=True)
            (work / "repo" / filename).write_bytes(b"fixture")
            data = dict(sha256=hashlib.sha256(b"fixture").hexdigest(),
                        app_sdk=dict(arch="mips", mode="release", sha256=env["OK_APP_SHA256"]),
                        project=dict(archives=spec["archives"], recipe_sha256=release.digest(project / "recipe.py"),
                                     app_json_sha256=release.digest(project / "app.json")))
            (work / "records" / (filename + ".json")).write_text(json.dumps(data))

    def build(self, produce):
        original = release.subprocess.check_output

        def output(cmd, **kwargs):
            return ".oap\n" if cmd[-1] == "extension" else original(cmd, **kwargs)

        run = release.subprocess.run
        with patch.object(release.subprocess, "check_output", output), patch.object(
                release.subprocess, "run", lambda cmd, **kw: run(cmd, **kw) if cmd[0] == "git" else produce(cmd, **kw)):
            release.build(self.args)

    def test_deterministic_profile(self):
        self.build(self.produce)
        raw = (self.args.out / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        self.assertEqual(manifest["not_offered"], ["tcc"])
        self.assertEqual(set(manifest["stages"]), set(release.STAGES))
        self.assertEqual(len(manifest["packages"]), 2)
        self.assertNotIn(str(self.base).encode(), raw)
        self.args.out = self.base / "again"
        self.build(self.produce)
        self.assertEqual(raw, (self.args.out / "manifest.json").read_bytes())

    def test_wrong_pin_or_profile(self):
        self.args.mode = "debug"
        with self.assertRaisesRegex(ValueError, "profile"):
            release.build(self.args)
        self.args.sdk_sha256 = "a" * 64
        with self.assertRaisesRegex(ValueError, "hash"):
            release.build(self.args)

    def test_missing_member_never_publishes(self):
        def missing(command, **kwargs):
            if command[4] != "lua":
                self.produce(command, **kwargs)

        self.args.keep_going = True
        with self.assertRaisesRegex(ValueError, "failed set members: lua"):
            self.build(missing)
        self.assertIn("wayland", self.calls)
        self.assertFalse(self.args.out.exists())
