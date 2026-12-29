#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""ctil-given.py BUILD.NINJA: take the rule that makes tools/ctil/ctil out of a build, so that the ctil put there is used as it is (as
kit-plans.sh does, whose text is part of the plan sets' key and stays)."""
import re
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    text = f.read()
text, n = re.subn(r"^build tools/ctil/ctil:[^\n]*(?:\n  [^\n]*)*\n", "", text, flags=re.M)
if n != 1:
    sys.exit(f"ctil-given.py: 1 rule for tools/ctil/ctil expected in {path}, found {n}")


def strip(m):
    rule, order = m.group(1), m.group(2)
    if rule.startswith("build tools/ctil/"):
        return m.group(0)
    order = re.sub(r" tools/ctil/(?:ctil[0-9]+|ctil_engines[0-9]+|ctil_objs)\b", "", order)
    return rule if order.strip() == "||" else rule + order


with open(path, "w", encoding="utf-8") as f:
    f.write(re.sub(r"^(build [^\n]*?)( \|\|[^\n]*)", strip, text, flags=re.M))
