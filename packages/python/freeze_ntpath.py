"""Freeze ntpath without docstrings, using the matching host interpreter."""
import marshal
from pathlib import Path
import runpy
import sys

# The SDK's build-path check rejects the Windows drive example in splitdrive's
# docstring. Only the frozen copy needs -OO. The ZIP keeps the complete module.
source = Path(sys.argv[1])
freezer = runpy.run_path(str(source / "Programs/_freeze_module.py"))
path = source / "Lib/ntpath.py"
code = compile(path.read_bytes(), "<frozen ntpath>", "exec", optimize=2, dont_inherit=True, module="ntpath")
freezer["write_frozen"]("Python/frozen_modules/ntpath.h", str(path), "ntpath", marshal.dumps(code))
