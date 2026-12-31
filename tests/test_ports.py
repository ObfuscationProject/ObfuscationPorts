import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lib import ports_common
from packages.pace import recipe as pace
from scripts import ports


class PaceRecipeTest(unittest.TestCase):
    def test_openssl_target(self):
        for arch, elf_class, byte_order, target in [
            ("i386", 1, 1, "obfuscation32"), ("x86_64", 2, 1, "obfuscation64"),
            ("aarch64", 2, 1, "obfuscation64"), ("arm32", 1, 1, "obfuscation32"),
            ("rv64", 2, 1, "obfuscation64"), ("rv32", 1, 1, "obfuscation32"),
            ("loongarch64", 2, 1, "obfuscation64"), ("mips", 1, 2, "obfuscation32"),
            ("mips64", 2, 2, "obfuscation64"), ("ppc", 1, 2, "obfuscation32"),
        ]:
            elf = SimpleNamespace(ELF_PROFILES={arch: (elf_class, byte_order, 0)})
            with self.subTest(arch=arch), patch.dict(sys.modules, static_elf=elf), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                source = out / "openssl"
                source.mkdir()
                for name in ("libcrypto.a", "libssl.a"):
                    (source / name).touch()
                (out / "lib").mkdir()
                (out / "include").mkdir()
                builder = SimpleNamespace(arch=arch, out=out, local=Path, run=Mock())
                pace.build_openssl(builder, source, out, vars(ports_common), [], "/ssl")
                configure = builder.run.call_args_list[0].args[0]
                self.assertIn(target, configure)
                self.assertIn("no-asm", configure)
                self.assertIn("no-async", configure)

    def test_native_queue(self):
        self.assertIn("-D__OBFUSCATIONOS__=1", pace.PLATFORM)
        for macro in ("__linux__", "__linux", "linux"):
            self.assertIn("-U" + macro, pace.PLATFORM)
        runtime = pace.MODULES["runtime"].split()
        self.assertIn("poller_obfuscation", runtime)
        self.assertNotIn("poller_native", runtime)


class HostedCxxTest(unittest.TestCase):
    offered = {"i386", "x86_64", "aarch64", "arm32"}
    excluded = {"rv32", "rv64", "loongarch64", "mips", "mips64", "ppc"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sdk = Path(tmp.name)
        (self.sdk / "manifest.json").write_text('{"cxx": null}')
        self.enterContext(patch.dict(os.environ, OK_APP_SDK=str(self.sdk), OK_APP_PROFILES=""))
        self.run_package = self.enterContext(patch.object(ports.subprocess, "run"))

    def test_c_only_sdk(self):
        with patch.object(sys, "argv", ["ports.py", "build"]), patch("sys.stdout", new=io.StringIO()) as output:
            ports.main()
        self.assertIn("Skipping pace on x86_64 (SDK has no hosted C++)", output.getvalue())
        built = {call.kwargs["cwd"].name for call in self.run_package.call_args_list}
        self.assertNotIn("pace", built)
        self.assertIn("nano", built)

        self.run_package.reset_mock()
        with patch.object(sys, "argv", ["ports.py", "build", "pace"]), self.assertRaisesRegex(ValueError, r"hosted C\+\+"):
            ports.main()
        self.run_package.assert_not_called()

    def test_profile_selects_sdk(self):
        hosted = self.sdk / "hosted"
        hosted.mkdir()
        (hosted / "manifest.json").write_text('{"cxx": {"version": "14.2.0"}}')
        profiles = self.sdk / "profiles.json"
        rows = {arch: {"sdk": "hosted", "mode": "debug"} for arch in self.offered | self.excluded}
        profiles.write_text(json.dumps(rows))
        with patch.dict(os.environ, OK_APP_PROFILES=str(profiles)):
            ports.build(["pace"], "all", self.sdk, self.sdk)
        commands = [call.args[0] for call in self.run_package.call_args_list]
        self.assertCountEqual([cmd[cmd.index("--arch") + 1] for cmd in commands], self.offered)
        for cmd in commands:
            arch = cmd[cmd.index("--arch") + 1]
            self.assertIn(self.sdk / arch / "debug", cmd)

    def test_pace_requires_hosted_sdk_on_each_profile(self):
        for arch in self.offered:
            with self.subTest(arch=arch), self.assertRaisesRegex(ValueError, r"hosted C\+\+"):
                ports.build(["pace"], arch, self.sdk, self.sdk)
        self.run_package.assert_not_called()

    def test_unsupported_architecture(self):
        for arch in self.excluded:
            with self.subTest(arch=arch), patch("sys.stdout", new=io.StringIO()) as output:
                ports.build(["pace"], arch, self.sdk, self.sdk, aggregate=True)
                self.assertIn(f"Skipping pace on {arch} (unsupported architecture)", output.getvalue())
                with self.assertRaisesRegex(ValueError, f"not offered on {arch}"):
                    ports.build(["pace"], arch, self.sdk, self.sdk)
        self.run_package.assert_not_called()
