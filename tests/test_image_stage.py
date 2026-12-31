import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from lib.image_stage import read_stage
from packages.busybox import recipe as busybox
from packages.vim import recipe as vim
from scripts import ports
from scripts.build_stage import write_stage


class StageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.stage = self.work / "vim"
        self.profile = dict(name="vim", version="9.2.1617", architecture="arm32", mode="release",
                            sdk_sha256="a" * 64, sources={"vim.tar.gz": "b" * 64})
        self.inspect = Mock()
        self.binary = self.work / "program"
        self.binary.write_bytes(b"ELF fixture")
        self.pin = self.write({"bin/vim": self.binary, "usr/share/vim/vimrc": self.binary})
        self.path = self.stage / "manifest.json"
        self.program = self.stage / "stage/bin/vim"

    def write(self, files):
        return write_stage(self.stage, files, dict(self.profile, schema_version=1,
                                                  inputs={"packages/vim/recipe.py": "c" * 64}))

    def read(self, **kwargs):
        return read_stage(self.stage, self.pin, inspect_elf=self.inspect, **(self.profile | kwargs))

    def test_roundtrip(self):
        manifest = self.read()
        self.inspect.assert_called_once_with(self.binary.read_bytes(), "arm32")
        self.assertEqual(manifest["files"]["stage/bin/vim"]["mode"], 0o755)
        self.assertEqual(manifest["files"]["stage/usr/share/vim/vimrc"]["mode"], 0o644)
        self.assertNotIn(str(self.work), self.path.read_text())
        self.assertEqual(self.path.read_text(), json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        self.inspect.side_effect = ValueError("wrong ELF")
        with self.assertRaisesRegex(ValueError, "wrong ELF"):
            self.read()

    def test_profile_and_pins(self):
        for key, value in dict(name="busybox", version="1", mode="debug", architecture="ppc",
                               sources={"vim.tar.gz": "d" * 64}, sdk_sha256="e" * 64).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.read(**{key: value})
        self.path.write_bytes(self.path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash"):
            self.read()

    def test_invalid_inventory_even_if_pinned(self):
        original = self.path.read_text()
        for bad in ['"schema_version": true', '"schema_version": 2', '"schema_version": 1, "schema_version": 1']:
            self.reject(original.replace('"schema_version": 1', bad))
        for name in ["../bin/vim", "/bin/vim", "stage//bin/vim", "stage/bin/./vim", "stage/bin/vi"]:
            self.reject(original.replace("stage/bin/vim", name))
        for value in ['"size": 0', '"size": true', '"size": 11.0']:
            self.reject(original.replace('"size": 11', value))

    def reject(self, text):
        self.path.write_text(text)
        self.pin = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.read()

    def test_changed_or_missing_file(self):
        self.program.chmod(0o644)
        with self.assertRaises(ValueError):
            self.read()
        self.program.chmod(0o755)
        self.program.write_bytes(b"elf fixture")
        with self.assertRaises(ValueError):
            self.read()
        self.program.unlink()
        with self.assertRaises(ValueError):
            self.read()

    def test_extra_and_linked_files(self):
        extra = self.program.parent / "view"
        extra.touch()
        with self.assertRaises(ValueError):
            self.read()
        extra.unlink()
        self.program.unlink()
        self.binary.chmod(0o755)
        self.program.hardlink_to(self.binary)
        with self.assertRaises(ValueError):
            self.read()
        self.program.unlink()
        self.program.symlink_to(self.binary)
        with self.assertRaises(ValueError):
            self.read()
        self.program.unlink()
        self.program.write_bytes(self.binary.read_bytes())
        self.program.chmod(0o755)
        self.program.parent.rename(self.work / "bin")
        self.program.parent.symlink_to(self.work / "bin")
        with self.assertRaises(ValueError):
            self.read()

    def test_writer_rejects_unsafe_names(self):
        for name in ("", ".", "../escape", "/absolute", "bin//vim", "bin/./vim", "bin\\vim"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.write({name: self.binary})

    def test_busybox_policy(self):
        self.stage = self.work / "busybox"
        self.profile.update(name="busybox", version="1.37.0", sources={"busybox.tar.bz2": "b" * 64})
        applets = self.work / "applets"
        applets.write_text("sh\nvi\n")
        self.pin = self.write({"bin/busybox": self.binary, "share/busybox/applets": applets})
        with self.assertRaises(ValueError):
            self.read()
        policy = dict(expected_applets=["sh", "vi"], store_exports=["vim"])
        self.assertEqual(self.read(**policy)["applets"], ["sh", "vi"])
        for bad in [dict(expected_applets=["sh"]), dict(store_exports=["vi"]), dict(store_exports=["busybox"])]:
            with self.assertRaises(ValueError):
                self.read(**(policy | bad))


class RecipeTest(unittest.TestCase):
    def test_default_actions(self):
        with patch.object(sys, "argv", ["ports.py", "build"]), patch.object(ports, "build") as build:
            ports.main()
            selected = build.call_args.args[0]
            self.assertIn("vim", selected)
            self.assertNotIn("busybox", selected)
        with patch.object(sys, "argv", ["ports.py", "stage"]), patch.object(ports.subprocess, "run") as run:
            ports.main()
            staged = {call.kwargs["cwd"].name for call in run.call_args_list}
            self.assertIn("busybox", staged)
            self.assertIn("vim", staged)
            self.assertNotIn("nano", staged)

    def test_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".config"
            path.write_text("# CONFIG_A is not set\n")

            def select():
                self.assertIn("CONFIG_A=y", path.read_text())
                path.write_text("CONFIG_A=y\nCONFIG_B=y\n")

            busybox.resolve_config(path, ["CONFIG_A=y"], select)
            self.assertEqual(path.read_text(), "CONFIG_A=y\nCONFIG_B=y\n")
            with self.assertRaisesRegex(ValueError, "unmet"):
                busybox.resolve_config(path, ["CONFIG_A=y"], lambda: path.write_text(""))
            with self.assertRaisesRegex(ValueError, "converge"):
                busybox.resolve_config(path, ["CONFIG_A=y"], lambda: path.write_text(path.read_text() + "#\n"))

    def test_fragment(self):
        for bad in ["CONFIG_DEBUG=y", "CONFIG_A=y\nCONFIG_A=y", "CONFIG_CROSS_COMPILER_PREFIX=y", "bad"]:
            with self.assertRaises(ValueError):
                busybox.config_lines(bad)

    def test_exact_links(self):
        busybox.check_applets("/bin/vi\n/usr/bin/[\n", "[\nvi\n")
        for links in ["", "/bin/vim", "/bin/vi\n/usr/bin/vi", "/bin/vi\n/bin/less", "/bin/../vi", "/etc/vi"]:
            with self.assertRaises(ValueError):
                busybox.check_applets(links, "vi\n")

    def test_catalogue(self):
        load = ports.load

        def with_vi(name):
            package = load(name)
            if name == "nano":
                package["exports"].append("vi")
            return package

        with patch.object(ports, "load", with_vi), self.assertRaisesRegex(ValueError, "vi"):
            ports.check(["busybox"])

    def test_filtered_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            doc = out / "runtime/doc"
            doc.mkdir(parents=True)
            (out / "runtime.txt").write_text("doc/help.txt\n")
            (out / "vimrc").write_text("set nocompatible\n")
            (doc / "help.txt").write_text("help\n")
            (doc / "tags").write_bytes(b"z\thelp.txt\t1\nq\tother.txt\t2\na\thelp.txt\t3\n")
            files = vim.runtime_files(Mock(out=out, local=out.joinpath), out)
            self.assertEqual(files["share/vim/doc/tags"].read_bytes(), b"z\thelp.txt\t1\na\thelp.txt\t3\n")
