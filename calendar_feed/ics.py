"""iCalendar (RFC 5545) text written with the standard library."""
import unicodedata
from datetime import UTC

LINE_OCTETS = 75


def escape_text(value):
    """A TEXT value: control characters dropped, backslash, semicolon, comma and line breaks escaped."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(c for c in value if c in "\t\n" or unicodedata.category(c) != "Cc")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    """A content line split into pieces of at most 75 octets, never inside a UTF-8 character, each after the first starting with a space."""
    pieces, piece, size = [], "", 0
    for c in line:
        octets = len(c.encode())
        if size + octets > LINE_OCTETS:
            pieces.append(piece)
            piece, size = " ", 1
        piece += c
        size += octets
    pieces.append(piece)
    return "\r\n".join(pieces)


def utc_stamp(moment):
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def calendar(name, events, stamp):
    """A VCALENDAR with one VEVENT per dict of uid, start, summary and description."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//StageCraft//Rehearsal calls//EN", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{escape_text(name)}"]
    for event in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event['uid']}",
            f"DTSTAMP:{utc_stamp(stamp)}",
            f"DTSTART:{utc_stamp(event['start'])}",
            f"SUMMARY:{escape_text(event['summary'])}",
            f"DESCRIPTION:{escape_text(event['description'])}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)
