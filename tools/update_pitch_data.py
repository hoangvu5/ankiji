"""Puts the Kanjium pitch accent list into app/static/_ankiji_pitch.js.
Get data/source_files/raw/accents.txt from https://github.com/mifunetoshiro/kanjium, then:
    python tools/update_pitch_data.py path/to/accents.txt
The list is by Uros O. and licensed CC BY-SA 4.0."""
import re
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "app" / "static" / "_ankiji_pitch.js"
DATA_RE = re.compile(r"(var DATA = `\n).*?(`;)", re.S)


def hira(s):
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in s)


def mora_count(reading):
    return len(re.sub("[ぁぃぅぇぉゃゅょゎ]", "", reading))


def convert(text):
    entries = {}
    for line in text.splitlines():
        word, reading, accents = line.split("\t")
        reading = hira(reading or word)
        # Some accents are tagged by part of speech, like (副)1,(形動)0. A card doesn't say which one it is.
        for n in map(int, re.findall(r"\d+", re.sub(r"\([^)]*\)", "", accents))):
            found = entries.setdefault((word, reading), [])
            if n <= mora_count(reading) and n not in found:
                found.append(n)
    return "".join(f"{w}\t{r}\t{','.join(map(str, a))}\n" for (w, r), a in entries.items() if a)


if __name__ == "__main__":
    data = convert(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if re.search(r"[`\\$]", data):
        sys.exit("The list has characters that would break the JavaScript string.")
    src, n = DATA_RE.subn(lambda m: m[1] + data + m[2], LIB.read_text(encoding="utf-8"))
    if n != 1:
        sys.exit("Could not find the list in " + str(LIB))
    LIB.write_text(src, encoding="utf-8", newline="\n")
    print(data.count("\n"), "entries")
