"""Split pasted script text into scenes and list the speaking characters.

A scene starts at a line beginning with ACT or SCENE (any case). A cue is an
all-caps name at the start of a line, followed by a colon or standing alone on
its line; a trailing bracketed direction such as (V.O.) is dropped and inner
spaces are collapsed. A cue starts that character's speech, which runs to the
next blank line, heading or cue. A line whose text before a colon is in capitals
but is not a readable name (GUARD 1:, MAYA & THEO:, MAYA [ASIDE]:) ends the
speech, and its lines belong to nobody.

Limits: a stage direction straight after a speech, with no blank line, counts
as part of the speech, and a cue written another way (MAYA. Hi.) is not read.
"""
import re
import unicodedata

HEADING = re.compile(r"^\s*(act|scene)\b.*$", re.I | re.M)
MAX_NAME_CHARS = 41


def split_scenes(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    starts = [m.start() for m in HEADING.finditer(text)]
    if not starts or starts[0] != 0:
        starts.insert(0, 0)
    scenes = []
    for i, start in enumerate(starts):
        chunk = text[start:starts[i + 1] if i + 1 < len(starts) else len(text)].strip()
        first_line, _, _ = chunk.partition("\n")
        heading = first_line.strip() if HEADING.match(first_line) else f"Scene {i + 1}"
        scenes.append({"number": i + 1, "heading": heading[:200], "text": chunk})
    return scenes


def cue(line):
    """The name a line cues, "" for a capitals cue that is not a readable name, or None when the line is not a cue."""
    line = unicodedata.normalize("NFC", line)
    head, has_colon = line, False
    depth = 0
    for i, c in enumerate(line):
        if c == "(":
            depth += 1
        elif c == ")":
            depth = max(depth - 1, 0)
        elif c == ":" and depth == 0:
            head, has_colon = line[:i], True
            break
    head = head.strip()
    if head.endswith(")") and "(" in head:
        head = head[:head.index("(")]
    name = " ".join(head.split())
    if (
        len(name) <= MAX_NAME_CHARS and name.isupper() and all(c.isalpha() or c in " .'-’‑" for c in name)
        and not HEADING.match(name)
    ):
        return name
    return "" if has_colon and name.isupper() else None


def characters(text):
    found = []
    for line in text.splitlines():
        name = cue(line)
        if name and name not in found:
            found.append(name)
    return found


def speakers(text):
    """The speaking character of each line, or None."""
    current = None
    result = []
    for line in text.splitlines():
        if not line.strip() or HEADING.match(line):
            current = None
        else:
            name = cue(line)
            if name is not None:
                current = name or None
        result.append(current)
    return result
