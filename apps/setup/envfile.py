"""Write values into the settings file (.env) without disturbing the rest of it."""

import os
import re
import tempfile

LINE = re.compile(r"\A(?:export )?([A-Za-z_0-9]+)=")


def render(path, values, remove=()):
    """The file's new text: ``values`` replace or follow existing lines; ``remove`` names are dropped."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    pending = dict(values)
    out = []
    for line in lines:
        m = LINE.match(line)
        name = m.group(1) if m else None
        if name in remove:
            continue
        if name in pending:
            out.append(f"{name}={pending.pop(name)}")
        else:
            out.append(line)
    if pending:
        if out and out[-1].strip():
            out.append("")
        if not lines:
            out.append("# Written by the setup wizard. Values set by the server itself win over these.")
        out.extend(f"{name}={value}" for name, value in pending.items())
    return "\n".join(out) + "\n"


def write(path, values, remove=()):
    """Update the file in one step, readable only by its owner. Raises OSError if it can't."""
    for name, value in values.items():
        if "\n" in str(value) or "\r" in str(value):
            raise ValueError(f"{name} can't contain a line break")
    text = render(path, values, remove)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".env-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
