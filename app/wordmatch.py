"""Does a Nadeshiko sentence use a card's word, read the way the card reads it?
生 on a card for なま should not get a sentence with 高校生 (こうこうせい)."""
import html
import re

KANJI = "一-鿿㐀-䶿々〆"
KANA = "ぁ-ゖァ-ヺー"
OPEN, CLOSE = r"（(【\[", r"）)】\]"
_kanji_re = re.compile(f"[{KANJI}]")
_kana_only = re.compile(f"[{KANA}]+")
RANK = {"word": 0, "name": 1, "part": 2, "kana": 3, "kanji": 3, "reading": 4, "loose": 4}
GOOD = 2     # up to here the sentence shows the card's own word


def has_kanji(s):
    return bool(_kanji_re.search(s or ""))


def hira(s):
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in s or "")


def _readings(text):
    parts = [p for p in re.split(r"[、,，/／・;；\s]+", text) if p]
    return [hira(p) for p in parts] if parts and all(_kana_only.fullmatch(p) for p in parts) else []


def first_item(s):
    """The first word of plain text: no furigana or readings in brackets, and only the first
    item if the field lists several."""
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)|（[^）]*）|【[^】]*】|「|」", "", s)
    for part in re.split(r"[\s,、，/;；・|~〜]+", s.strip()):
        if part:
            return part[:100]
    return ""


def parse(value):
    """A card field -> (word, [readings]). Readings come from 生（なま）, 生[なま] or 食[た]べる."""
    s = html.unescape(re.sub(r"<[^>]+>", " ", value or ""))
    s = re.sub(rf" (?=[{KANJI}]+\[)", "", s)      # Anki's furigana format puts a space before each word
    term = first_item(s)
    if not has_kanji(term):
        return term, []
    m = re.search(rf"{re.escape(term)}\s*[{OPEN}]([^{CLOSE}]*)[{CLOSE}]", s)
    found = _readings(m[1]) if m else []
    if not found:
        spelled = first_item(re.sub(rf"[{KANJI}]+\[([{KANA}]+)\]", r"\1", s))
        found = _readings(spelled) if spelled != term else []
    return term, found


def parse_typed(text):
    """Like parse, for a search box: everything typed is the word, so phrases stay whole."""
    text = (text or "").strip()
    m = re.fullmatch(rf"(.+?)\s*[{OPEN}]([^{CLOSE}]*)[{CLOSE}]", text)
    found = _readings(m[2]) if m and has_kanji(m[1]) else []
    return (m[1], found) if found else (text, [])


def label(term, readings):
    return f"{term}（{'、'.join(readings)}）" if term and readings else term


def _stem(term):
    """The part of the word that stays the same when it is conjugated."""
    if has_kanji(term):
        if term.endswith("する") and len(term) > 2:
            return term[:-2]
        if term[-1] in "うくぐすつぬぶむるい" and len(term) > 1:
            return term[:-1]
    return term


def _pieces(content, tokens):
    """(start, end, reading) for each run of the line. Kana is split up so it can be cut anywhere."""
    out, pos = [], 0

    def plain(a, b):
        out.extend((i, i + 1, hira(content[i])) for i in range(a, b))
    for t in tokens:
        plain(pos, t["b"])
        runs = t.get("f") or []
        if "".join(x.get("t", "") for x in runs) != content[t["b"]:t["e"]] or not runs:
            # no reading per run: use the word's own, if it has kanji
            if has_kanji(content[t["b"]:t["e"]]) and t.get("r"):
                out.append((t["b"], t["e"], hira(t["r"])))
            else:
                plain(t["b"], t["e"])
        else:
            at = t["b"]
            for x in runs:
                if x.get("r"):
                    out.append((at, at + len(x["t"]), hira(x["r"])))
                else:
                    plain(at, at + len(x["t"]))
                at += len(x["t"])
        pos = t["e"]
    plain(pos, len(content))
    return out


def _clean_tokens(content, tokens):
    out, pos = [], 0
    for t in sorted((t for t in tokens or [] if isinstance(t, dict) and isinstance(t.get("b"), int)
                     and isinstance(t.get("e"), int)), key=lambda t: t["b"]):
        if pos <= t["b"] < t["e"] <= len(content):
            out.append(t)
            pos = t["e"]
    return out


def _result(kind, shown=""):
    return {"match": kind, "shown": shown, "rank": RANK[kind]}


def _named(t):
    r = hira(t.get("r"))
    s = t.get("s") or ""
    return f"{s}（{r}）" if r and has_kanji(s) else s


def _stem_readings(term, stem, readings):
    """The readings without the ending that conjugation changes: ほ for 掘る（ほる）."""
    ending = hira(term[len(stem):])
    return [r[:-len(ending)] if ending and r.endswith(ending) else r for r in readings]


def _place(tokens, i, stem, term):
    """The words the stem at i starts and ends in, and whether it is the whole word there."""
    j = i + len(stem)
    first = next((t for t in tokens if t["b"] <= i < t["e"]), None)
    last = next((t for t in tokens if t["b"] < j <= t["e"]), None)
    if not first or not last:
        return None, None, False
    if first is last:
        whole = first["b"] == i and (first.get("s") == term or first.get("d") in (term, stem))
    else:
        whole = first["b"] == i and (last["e"] == j or stem != term)
    return first, last, whole


def _at(content, tokens, pieces, i, stem, term, readings):
    """Judge the place in the line where the stem was found."""
    j = i + len(stem)
    first, last, whole = _place(tokens, i, stem, term)
    if not first:
        return _result("loose")
    if readings:
        cover = [p for p in pieces if p[0] < j and p[1] > i]
        read = "".join(p[2] for p in cover)
        cut_left, cut_right = cover[0][0] < i, cover[-1][1] > j
        wants = _stem_readings(term, stem, readings)
        fits = (lambda w: w in read) if cut_left and cut_right else read.endswith if cut_left else \
            read.startswith if cut_right else read.__eq__
        if not any(fits(w) for w in wants):
            return _result("reading", _named(first) if first is last else read)
    if not whole:
        return _result("part", first.get("s") if first is last else "")
    before = next((t for t in tokens if t["e"] == i), None)
    in_name = before and before.get("posLabel") == "Proper noun" and has_kanji(before.get("s")) and has_kanji(term[0])
    return _result("name" if first.get("posLabel") == "Proper noun" or in_name else "word")


def _by_token(t, term, readings):
    """The same word written another way: 踏み台 for 踏台, など for 等, 生 for a search typed as なま."""
    s, read = t.get("s") or "", hira(t.get("r"))
    if has_kanji(term):
        if not readings:
            return None
        if _stem(term) in s:
            return None     # already judged by its place in the line
        if has_kanji(s):
            a, b = set(_kanji_re.findall(s)), set(_kanji_re.findall(term))
            return _result("word") if read in readings and (a <= b or b <= a) else None
        return _result("kana", s) if hira(s) in readings or hira(t.get("d")) in readings else None
    if t.get("d") == term and not has_kanji(s):
        return _result("word")
    return _result("kanji", s) if has_kanji(s) and read == hira(term) else None


def match(content, tokens, term, readings=()):
    """How a sentence uses the word, best use first, or None when it does not:
    word, name (a person or place), part (of a longer word), kana (written in kana), kanji (typed in
    kana, written in kanji), reading (same kanji, read differently), loose (cannot tell)."""
    if not term:
        return None
    tokens = _clean_tokens(content, tokens)
    stem = _stem(term)
    # the old, wider rule, for lines that can't be judged: the first part of the word is there
    old = term if len(term) < 2 else term[:-1] if len(term) <= 3 else term[:-2]
    if not tokens:
        if stem in content:
            return _result("loose")
        return _result("kana", readings[0]) if readings and readings[0] in hira(content) else None
    pieces = _pieces(content, tokens)
    found, text, want = [], content, stem
    if not has_kanji(term):
        text, want = hira(content), hira(stem)
    i = text.find(want)
    while i >= 0:
        found.append(_at(content, tokens, pieces, i, stem, term, readings))
        i = text.find(want, i + 1)
    found += [r for r in (_by_token(t, term, readings) for t in tokens) if r]
    if not found and not has_kanji(term) and old in content:
        found.append(_result("loose"))
    return min(found, key=lambda r: r["rank"]) if found else None


def annotate(text, reading):
    """Split a reading over a word's kanji, as Nadeshiko does: 取り組む, とりくむ -> 取(と) り 組(く) む.
    None when the reading does not fit the word."""
    runs = re.findall(rf"[{KANJI}]+|[^{KANJI}]+", text)
    m = re.fullmatch("".join(f"([{KANA}]+?)" if has_kanji(r) else re.escape(hira(r)) for r in runs), hira(reading))
    if not m:
        return None
    found = iter(m.groups())
    return [{"t": r, "r": next(found)} if has_kanji(r) else {"t": r} for r in runs]


def fix(content, tokens, term, readings):
    """Rewrite the card's word in a subtitle the way the card has it: など -> 等[など], and
    市場[しじょう] -> 市場[いちば]. Only whole words change, so 高校生 is left alone.
    Returns {"content", "tokens", "spans": [(start, end, old start, old end)], "label"} or None."""
    if not has_kanji(term) or not readings:
        return None
    tokens = _clean_tokens(content, tokens)
    stem = _stem(term)
    wants = _stem_readings(term, stem, readings)
    edits = {}      # start -> (end, runs)
    for t in tokens:
        s, d = t.get("s") or "", t.get("d")
        if has_kanji(s):
            continue
        for full, want in zip(readings, wants):
            runs = annotate(stem, want)
            if runs and full in (hira(s), hira(d)) and hira(s).startswith(want):
                rest = s[len(want):]
                edits[t["b"]] = (t["e"], runs + ([{"t": rest}] if rest else []))
                break
    pieces, runs = _pieces(content, tokens), annotate(stem, wants[0])
    i = content.find(stem)
    while i >= 0 and runs:
        j = i + len(stem)
        first, last, whole = _place(tokens, i, stem, term)
        rest = content[j:last["e"]] if whole else ""
        if whole and not has_kanji(rest):
            cover = [p for p in pieces if p[0] < j and p[1] > i]
            if "".join(p[2] for p in cover) not in wants and cover[-1][1] == j:
                edits[i] = (last["e"], runs + ([{"t": rest}] if rest else []))
        i = content.find(stem, j)
    if not edits:
        return None
    out, new_tokens, spans, pos = "", [], [], 0

    def keep(a, b):
        nonlocal out
        shift = len(out) - a
        new_tokens.extend({**t, "b": t["b"] + shift, "e": t["e"] + shift} for t in tokens if a <= t["b"] and t["e"] <= b)
        out += content[a:b]
    for b, (e, new) in sorted(edits.items()):
        keep(pos, b)
        text = "".join(r["t"] for r in new)
        spans.append((len(out), len(out) + len(text), b, e))
        new_tokens.append({"s": text, "b": len(out), "e": len(out) + len(text), "f": new})
        out += text
        pos = e
    keep(pos, len(content))
    first = edits[min(edits)][1]
    return {"content": out, "tokens": new_tokens, "spans": spans,
            "label": "".join(f"{r['t']}[{r['r']}]" if r.get("r") else r["t"] for r in first)}
