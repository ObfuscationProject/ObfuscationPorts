import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import ports


class HostedCxxTest(unittest.TestCase):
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
        profiles.write_text(json.dumps({"x86_64": {"sdk": "hosted", "mode": "debug"}}))
        with patch.dict(os.environ, OK_APP_PROFILES=str(profiles)):
            ports.build(["pace"], "all", self.sdk, self.sdk)
        self.run_package.assert_called_once()
        self.assertIn("x86_64", self.run_package.call_args.args[0])
        self.assertIn(self.sdk / "x86_64/debug", self.run_package.call_args.args[0])

    def test_unsupported_architecture(self):
        with patch("sys.stdout", new=io.StringIO()) as output:
            ports.build(["pace"], "i386", self.sdk, self.sdk, aggregate=True)
        self.assertIn("Skipping pace on i386", output.getvalue())
        with self.assertRaisesRegex(ValueError, "not offered on i386"):
            ports.build(["pace"], "i386", self.sdk, self.sdk)
        self.run_package.assert_not_called()
