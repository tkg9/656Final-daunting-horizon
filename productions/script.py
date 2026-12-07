"""Split pasted script text into scenes and list the speaking characters.

A scene starts at a line beginning with ACT or SCENE (any case). A speaking
character is an all-caps name at the start of a line, followed by a colon or
standing alone on its line.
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


def characters(text):
    found = []
    for line in text.splitlines():
        name = unicodedata.normalize("NFC", line).partition(":")[0].strip()
        if len(name) > MAX_NAME_CHARS:
            continue
        if not name.isupper() or not all(c.isalpha() or c in " .'-’‑" for c in name):
            continue
        if HEADING.match(name) or name in found:
            continue
        found.append(name)
    return found


def speakers(text):
    """The speaking character of each line, or None.

    A line that characters() reads a name from starts that character's speech,
    which runs to the next blank line, heading or speaker.
    """
    current = None
    result = []
    for line in text.splitlines():
        named = characters(line)
        if not line.strip() or HEADING.match(line):
            current = None
        elif named:
            current = named[0]
        result.append(current)
    return result
