"""Compile layout assertions against the program or full kernel SDK."""
import argparse
from pathlib import Path
import re
import subprocess


def assertions(header, full=False):
    text = header.read_text()
    lines = ['#include <stddef.h>', '#include <ok/uapi/window.h>', '#include "window.h"']
    for constant in re.findall(r'\bNW_(\w+)\s*=', text):
        # The program SDK filters out the reset notification. The kernel SDK
        # exports all events, including the engine side of this protocol.
        optional = constant == "EVENT_TEXT_FIELD" and not full
        if optional:
            lines.append("#ifdef OK_WINDOW_EVENT_TEXT_FIELD")
        lines.append(f'_Static_assert(NW_{constant} == OK_WINDOW_{constant}, "{constant}");')
        if optional:
            lines.append("#endif")
    for name, body in re.findall(r'struct nw_(\w+)\s*\{([^{}]+)\};', text):
        local, sdk = f"struct nw_{name}", f"struct ok_window_{name}"
        lines.append(f'_Static_assert(sizeof({local}) == sizeof({sdk}), "{name}");')
        for field in re.findall(r'(\w+)\s*(?:\[\d+\])?\s*[,;]', body):
            lines.append(f'_Static_assert(offsetof({local}, {field}) == offsetof({sdk}, {field}) && '
                         f'sizeof((({local}*)0)->{field}) == sizeof((({sdk}*)0)->{field}), "{name}.{field}");')
    if len(lines) < 120:
        raise ValueError("incomplete window declaration check")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("include", type=Path)
    parser.add_argument("--full", action="store_true", help="require the complete kernel SDK interface")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    subprocess.run(["cc", "-std=c11", "-fsyntax-only", "-I", str(root), "-I", str(args.include), "-x", "c", "-"],
                   input=assertions(root / "window.h", args.full), text=True, check=True)
