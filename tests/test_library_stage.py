import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from lib.image_stage import read_stage
from scripts import ports
from scripts.build_stage import write_stage


class LibraryStageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.stage = root / "wayland"
        self.profile = dict(name="wayland", version="1.26.0", architecture="ppc", mode="release",
                            sdk_sha256="a" * 64, sources={"wayland.tar.xz": "b" * 64})
        self.archive = root / "client.a"
        self.archive.write_bytes(b"!<arch>\n")
        self.header = root / "client.h"
        self.header.write_text("#define WL 1\n")
        self.header.chmod(0o755)
        self.files = {"lib/libclient.a": self.archive, "include/client.h": self.header,
                      "generated/wayland-protocol.c": self.header, "share/licenses/wayland/COPYING": self.header}

    def write(self):
        return write_stage(self.stage, self.files, dict(self.profile, schema_version=1, kind="library",
                           inputs={"packages/wayland/recipe.py": "c" * 64}))

    def test_kind_and_profile_are_trusted_inputs(self):
        pin = self.write()
        manifest = read_stage(self.stage, pin, kind="library", **self.profile)
        self.assertEqual(manifest["kind"], "library")
        self.assertEqual(set(manifest["files"]), {"stage/" + k for k in self.files})
        self.assertTrue(all(entry["mode"] == 0o644 for entry in manifest["files"].values()))
        inspect = Mock()
        for kwargs in ({}, {"kind": "other"}, {"kind": "library", "architecture": "arm32"},
                       {"kind": "library", "sources": {"wayland.tar.xz": "d" * 64}}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                read_stage(self.stage, pin, inspect_elf=inspect, **(self.profile | kwargs))
        inspect.assert_not_called()
        del manifest["kind"]
        with self.assertRaises(ValueError):
            self.read_modified(manifest)

    def read_modified(self, manifest):
        data = json.dumps(manifest).encode()
        (self.stage / "manifest.json").write_bytes(data)
        read_stage(self.stage, hashlib.sha256(data).hexdigest(), kind="library", **self.profile)

    def test_tampering_and_executable_mode(self):
        pin = self.write()
        path = self.stage / "stage/include/client.h"
        path.write_text("#define WL 2\n")
        with self.assertRaisesRegex(ValueError, "file mismatch"):
            read_stage(self.stage, pin, kind="library", **self.profile)
        path.write_bytes(self.header.read_bytes())
        path.chmod(0o755)
        manifest = json.loads((self.stage / "manifest.json").read_bytes())
        manifest["files"]["stage/include/client.h"]["mode"] = 0o755
        with self.assertRaisesRegex(ValueError, "mode"):
            self.read_modified(manifest)

    def test_no_program_or_host_tool(self):
        self.files["bin/wayland"] = self.header
        with self.assertRaises(ValueError):
            read_stage(self.stage, self.write(), kind="library", **self.profile)

    def test_no_elf_in_data(self):
        self.header.write_bytes(b"\x7fELF")
        with self.assertRaises(ValueError):
            read_stage(self.stage, self.write(), kind="library", **self.profile)

    def test_archive_required(self):
        del self.files["lib/libclient.a"]
        with self.assertRaisesRegex(ValueError, "missing static archive"):
            read_stage(self.stage, self.write(), kind="library", **self.profile)

    def test_thin_archive(self):
        self.archive.write_bytes(b"!<thin>\n")
        with self.assertRaisesRegex(ValueError, "regular static archive"):
            read_stage(self.stage, self.write(), kind="library", **self.profile)

    def test_default_actions(self):
        with patch.object(sys, "argv", ["ports.py", "build"]), patch.object(ports, "build") as build:
            ports.main()
            self.assertNotIn("wayland", build.call_args.args[0])
        with patch.object(sys, "argv", ["ports.py", "stage"]), patch.object(ports.subprocess, "run") as run:
            ports.main()
            self.assertIn("wayland", {call.kwargs["cwd"].name for call in run.call_args_list})
