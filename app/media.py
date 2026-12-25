"""Find an example sentence (video clip + Japanese and English subtitles) on Nadeshiko
for a card, preferring the anime ticked in the Nadeshiko tab."""
import html
import re
from itertools import groupby

import requests

from . import ratelimit, wordmatch

SEARCH_URL = "https://api.nadeshiko.co/v1/search"
SEGMENT_URL = "https://api.nadeshiko.co/v1/media/segments/"
CDN = "https://cdn.nadeshiko.co/"
CATEGORIES = ["ANIME", "JDRAMA", "YOUTUBE", "AUDIOBOOK"]
TAKE = 50           # the most one request can return; it costs the same as fewer
FIRST = 20          # how many a first search hands over, "More sentences" gives the rest
ENOUGH = 3          # stop searching wider once this many sentences were found
MORE_TRIES = 3      # requests one "More sentences" click may use
LONG = 60           # sentences longer than this go to the back of the list
FILE_RE = re.compile(r"nadeshiko_[A-Za-z0-9_-]{12}(?:_[0-9a-f]{3})?\.(?:mp4|webp|mp3)")
OLD_ID_RE = re.compile(r"nadeshiko_([A-Za-z0-9_-]{12})\.(?:mp4|webp|mp3)")
CLIP_RE = re.compile(r"nadeshiko_([a-z0-9_-]{12})_([0-9a-f]{3})\.mp4")


class MediaError(Exception):
    pass


def _retry_after(r):
    try:
        return min(max(float(r.headers.get("Retry-After")), 1.0), 120.0)
    except (TypeError, ValueError):
        return ratelimit.PAUSE


def _post(key, body, url=SEARCH_URL, check=None):
    """check() may raise while waiting for the rate limit, to stop a cancelled job."""
    for attempt in range(6):
        ratelimit.acquire(check)
        try:
            if body is None:
                r = requests.get(url, headers={"Authorization": "Bearer " + key}, timeout=30)
            else:
                r = requests.post(url, headers={"Authorization": "Bearer " + key}, json=body, timeout=30)
        except requests.RequestException as e:
            raise MediaError(f"Couldn't reach Nadeshiko: {e}")
        if r.status_code == 429:
            if "quota" in r.text.lower() or "month" in r.text.lower():
                raise MediaError("Nadeshiko's monthly limit (5,000 requests) was reached. Try again next month.")
            ratelimit.pause(_retry_after(r))  # the per-minute limit: wait it out
            continue
        if r.status_code in (401, 403):
            raise MediaError("Nadeshiko rejected the API key. Check it in the Nadeshiko tab.")
        if r.status_code >= 500:
            raise MediaError(f"Nadeshiko had an error ({r.status_code}). Try again in a minute.")
        if not r.ok:
            return {"segments": []} if body is not None else {}  # not accepted or not found: no result
        return r.json()
    raise MediaError("Nadeshiko kept saying it is busy (150 requests a minute). Try again in a few minutes.")


def _candidate(seg, names, mine, how=None, term="", readings=()):
    sid = seg["publicId"]
    m = names.get(seg["mediaPublicId"]) or {}
    ja = seg["textJa"]["content"]
    # keep only the search highlight (as bold); everything else is escaped text
    parts = [html.escape(html.unescape(re.sub(r"<[^>]+>", "", p)))
             for p in re.split(r"</?(?:em|mark)>", seg["textJa"].get("highlight") or ja)]
    ja_html = "".join(p if i % 2 == 0 else f"<b>{p}</b>" for i, p in enumerate(parts) if p)
    furi = _furigana(seg["textJa"], ja)
    en = (seg.get("textEn") or {}).get("content") or ""
    ep = seg.get("episode")
    return {
        "id": sid,
        "ja": ja,
        "ja_html": ja_html,
        # with readings: Anki's furigana format (食[た]べる) for the field, <ruby> for the preview.
        # None when Nadeshiko has no word analysis for this line.
        "ja_furi": furi and furi[0],
        "ja_ruby": furi and furi[1],
        "en": en,
        "en_machine": bool((seg.get("textEn") or {}).get("isMachineTranslated")),
        "image": seg["urls"]["imageUrl"],
        "video": seg["urls"]["videoUrl"],
        "video_file": clip_name(sid),
        "source": (m.get("nameEn") or m.get("nameRomaji") or "") + (f", episode {ep}" if ep else ""),
        "category": m.get("category") or "",
        "mine": seg["mediaPublicId"] in mine,
        "match": how["match"] if how else "",   # see wordmatch.match
        "shown": how["shown"] if how else "",
        "fix": _fix(seg["textJa"], ja, term, readings),
        "fixed": False,     # True = the field gets the line in "fix"
    }


def _fix(text_ja, content, term, readings):
    """The same line with the card's word written and read the way the card has it, or None."""
    f = wordmatch.fix(content, text_ja.get("tokens"), term, readings)
    if not f:
        return None
    bold = set()
    for p in _bold_chars(text_ja, content):
        if not any(a <= p < b for _, _, a, b in f["spans"]):
            bold.add(p + sum((e - s) - (b - a) for s, e, a, b in f["spans"] if b <= p))
    for s, e, _, _ in f["spans"]:
        bold.update(range(s, e))
    new = f["content"]
    ja_html = "".join(f"<b>{html.escape(p)}</b>" if on else html.escape(p) for on, p in
                      ((on, "".join(new[i] for i in group)) for on, group in groupby(range(len(new)), bold.__contains__)))
    furi = _furigana({"tokens": f["tokens"]}, new, bold)
    return {"ja_html": ja_html, "ja_furi": furi and furi[0], "ja_ruby": furi and furi[1], "label": f["label"],
            "text_changed": new != content}


def _plain(value):
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", value or "")))


def has_fix(value, c):
    """True when a field already holds this sentence with the fixed subtitle."""
    f = c.get("fix")
    return bool(f) and any(x and _plain(x) in _plain(value) for x in (f["ja_furi"], f["text_changed"] and f["ja_html"]))


def _bold_chars(text_ja, content):
    """Character positions in content that the search highlighted."""
    bold, pos = set(), 0
    for i, p in enumerate(re.split(r"</?(?:em|mark)>", text_ja.get("highlight") or "")):
        p = html.unescape(re.sub(r"<[^>]+>", "", p))
        if i % 2:
            bold.update(range(pos, pos + len(p)))
        pos += len(p)
    return bold if pos == len(content) else set()


def _furigana(text_ja, content, bold=None):
    """The Japanese line with readings over the kanji, from Nadeshiko's word analysis.
    Returns (Anki furigana text, <ruby> HTML) or None when there is no analysis."""
    tokens = sorted((t for t in text_ja.get("tokens") or [] if isinstance(t, dict)), key=lambda t: t.get("b", 0))
    if not tokens:
        return None
    pieces, pos = [], 0   # (text, reading or None, start)
    for t in tokens:
        b, e = t.get("b"), t.get("e")
        if not isinstance(b, int) or not isinstance(e, int) or b < pos or e > len(content) or e <= b:
            continue
        if b > pos:
            pieces.append((content[pos:b], None, pos))
        f = t.get("f") or []
        if f and "".join(x.get("t", "") for x in f) == content[b:e]:
            at = b
            for x in f:
                pieces.append((x["t"], x.get("r") or None, at))
                at += len(x["t"])
        else:
            pieces.append((content[b:e], None, b))
        pos = e
    if pos < len(content):
        pieces.append((content[pos:], None, pos))
    if not any(r for _, r, _ in pieces):
        return None
    if bold is None:
        bold = _bold_chars(text_ja, content)
    anki, ruby, in_bold = [], [], False
    for text, reading, start in pieces:
        b = any(i in bold for i in range(start, start + len(text)))
        if b != in_bold:
            anki.append("<b>" if b else "</b>")
            ruby.append("<b>" if b else "</b>")
            in_bold = b
        t = html.escape(text, quote=False)
        if reading:
            r = html.escape(reading, quote=False)
            # The space tells Anki where the word starts; it is not shown on the card.
            anki.append(f" {t.replace('[', '［').replace(']', '］')}[{r.replace('[', '［').replace(']', '］')}]")
            ruby.append(f"<ruby>{t}<rt>{r}</rt></ruby>")
        else:
            anki.append(t.replace("[", "［").replace("]", "］"))
            ruby.append(t)
    if in_bold:
        anki.append("</b>")
        ruby.append("</b>")
    return "".join(anki), "".join(ruby)


def clip_name(sid):
    """File name for a sentence's clip. Nadeshiko IDs mix upper and lower case, but Windows and
    Anki's media folder don't keep case apart: Anki saved "eY2" as "ey2", so the cards pointed at a
    name the iPhone couldn't find. The name is lowercase, plus which letters were capitals."""
    mask = sum(1 << i for i, ch in enumerate(sid) if ch.isupper())
    return f"nadeshiko_{sid.lower()}_{mask:03x}.mp4"


def sentence_id(value):
    """The Nadeshiko ID a field's media came from, or None."""
    m = CLIP_RE.search(value or "")
    if m:
        mask = int(m.group(2), 16)
        return "".join(ch.upper() if mask >> i & 1 else ch for i, ch in enumerate(m.group(1)))
    m = OLD_ID_RE.search(value or "")
    return m.group(1) if m else None


def store(invoke, files):
    """Have Anki download each clip. Returns ({asked name: name Anki saved it as}, errors).
    Anki can save a file under another name, and the cards must use the name it chose."""
    saved, errors = {}, []
    for fname, url in files.items():
        if not url.startswith(CDN):
            continue
        try:
            got = invoke("storeMediaFile", filename=fname, url=url)
            saved[fname] = got if isinstance(got, str) and got else fname
        except Exception as e:
            errors.append(f"{fname}: {e}")
    return saved, errors


def rename(value, saved):
    for old, new in saved.items():
        if old != new:
            value = value.replace(old, new)
    return value


def _search(key, term, exact, categories, include=None, prefer=None, cursor=None, check=None):
    # languages=[]: match the Japanese line only, not the translations
    filters = {"category": categories, "contentRating": ["SAFE", "SUGGESTIVE"], "languages": []}
    if include:
        filters["media"] = {"include": [{"mediaPublicId": i} for i in include[:100]]}
    body = {"query": {"search": term, "exactMatch": exact}, "take": TAKE, "filters": filters, "include": ["media"]}
    if prefer:
        body["preferMedia"] = prefer[:120]
    if cursor:
        body["cursor"] = cursor
    res = _post(key, body, check=check)
    segs = res.get("segments") or []
    names = (res.get("includes") or {}).get("media") or {}
    page = res.get("pagination") or {}
    # human subtitles and short lines first, otherwise keep Nadeshiko's order
    segs.sort(key=lambda s: (bool((s.get("textEn") or {}).get("isMachineTranslated")),
                             len(s["textJa"]["content"]) > LONG))
    return segs, names, page.get("cursor") if page.get("hasMore") else None


def _resume(steps):
    """Searches sent back by the page for "More sentences": {"s": scope, "x": exact, "k": kana, "c": cursor}."""
    ok = isinstance(steps, list) and len(steps) <= 6 and all(
        isinstance(q, dict) and q.get("s") in ("mine", "other")
        and (q.get("c") is None or isinstance(q["c"], str) and len(q["c"]) <= 500) for q in steps)
    if not ok:
        raise MediaError("Search again: this list of sentences is out of date.")
    return [{"s": q["s"], "x": bool(q.get("x")), "k": bool(q.get("k")), "c": q.get("c")} for q in steps]


def find(key, term, categories, my_ids, fallback, check=None, readings=(), resume=None, seen=()):
    """Return {"candidates": [...], "where": "mine" | "other" | "none", "next": [...]}.
    readings: how the card reads the word; sentences that read it so come first.
    next: hand it back as resume, with the IDs already shown as seen, to get more sentences."""
    if not key:
        raise MediaError("Add your Nadeshiko API key in the Nadeshiko tab first.")
    categories = [c for c in categories if c in CATEGORIES]
    if not categories:
        raise MediaError("Tick at least one kind of media to search.")
    term = (term or "").strip()
    if not term:
        return {"candidates": [], "where": "none", "next": []}

    scopes = {}
    if my_ids and "ANIME" in categories:
        scopes["mine"] = dict(include=my_ids)
    if fallback or not scopes:  # with no anime picked, search everything
        scopes["other"] = dict(prefer=my_ids)

    mine, out, seen = set(my_ids), [], set(seen)

    def run(q):
        """One request. Returns how many usable sentences it added, and the same search's next page."""
        segs, names, cursor = _search(key, readings[0] if q["k"] else term, q["x"], categories,
                                      cursor=q["c"], check=check, **scopes[q["s"]])
        good = 0
        for s in segs:
            how = wordmatch.match(s["textJa"]["content"], s["textJa"].get("tokens"), term, readings)
            if how and s["publicId"] not in seen:
                seen.add(s["publicId"])
                out.append((how["rank"], _candidate(s, names, mine, how, term, readings)))
                good += how["rank"] < wordmatch.RANK["reading"]
        return good, {**q, "c": cursor} if cursor else None

    def result(following):
        out.sort(key=lambda r: r[0])
        cands = [c for _, c in out]
        where = "none" if not cands else "mine" if cands[0]["mine"] else "other"
        return {"candidates": cands, "where": where, "next": following}

    if resume is not None:
        queue = [q for q in _resume(resume) if q["s"] in scopes and (readings or not q["k"])]
        for _ in range(MORE_TRIES):
            if not queue:
                break
            good, rest = run(queue.pop(0))
            if rest:
                queue.append(rest)
            if good:
                break
        return result(queue)

    def steps(exact, kana=False):
        return [{"s": s, "x": exact, "k": kana, "c": None} for s in scopes]

    def count(limit):
        return sum(rank <= limit for rank, _ in out)

    ran, unused = [], []

    def go(queries, enough):
        for q in queries:
            if enough():
                unused.append(q)
            else:
                ran.append((q, *run(q)))

    go(steps(True), lambda: count(wordmatch.RANK["word"]) >= ENOUGH)    # exact phrase first
    # then looser, for other forms (食べた for 食べる). A word without an ending has none.
    plain = wordmatch.has_kanji(term[-1])
    go(steps(False), lambda: count(wordmatch.GOOD) > 0 or (plain and bool(out)))
    if readings:
        # Searching the reading also finds the word in kana, and skips other readings of the kanji.
        go(steps(False, kana=True), lambda: count(wordmatch.RANK["kana"]) >= ENOUGH)
    ran.sort(key=lambda r: -r[1])      # the searches that did best go on first
    following = [rest for _, _, rest in ran if rest] + unused
    res = result(following)
    if len(out) > FIRST:
        # the cut sentences are on pages already read, so those searches start over (seen skips the rest)
        res["candidates"] = res["candidates"][:FIRST]
        res["next"] = [q for q, _, _ in ran] + unused
    return res


def files_to_store(cards_fields, media_files):
    """Which Nadeshiko files the notes actually use, with their download URLs."""
    used = set()
    for fields in cards_fields:
        for v in fields:
            used.update(FILE_RE.findall(v or ""))
    out = {}
    for name in used:
        url = (media_files or {}).get(name, "")
        if url.startswith(CDN):
            out[name] = url
    return out


def segment(key, sid, my_ids=(), check=None, term="", readings=()):
    """The same sentence again by its ID, or None when Nadeshiko no longer has it."""
    seg = _post(key, None, SEGMENT_URL + sid, check)
    if not seg.get("publicId") or not (seg.get("urls") or {}).get("videoUrl"):
        return None
    how = wordmatch.match(seg["textJa"]["content"], seg["textJa"].get("tokens"), term, readings)
    return _candidate(seg, {}, set(my_ids), how, term, readings)


MISSING_CHARS = 200


def missing_html(text):
    """The user's "no sentence found" text, as it goes into the field."""
    return html.escape((text or "").strip()[:MISSING_CHARS], quote=False)


def is_missing(value, text):
    """True when a field holds only the "no sentence found" text, so it still counts as empty."""
    want = (text or "").strip()[:MISSING_CHARS]
    got = html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()
    return bool(want) and got == want


def field_html(c, furigana=False):
    """The Media field value. Keep in step with mediaHtml in index.html.
    With furigana, the Japanese line uses Anki's format, shown by {{furigana:Media}} on the card."""
    line = c["fix"] if c.get("fixed") and c.get("fix") else c
    ja = (furigana and line.get("ja_furi")) or line["ja_html"]
    return f'[sound:{c["video_file"]}]<br>{ja}<br>{html.escape(c["en"], quote=False).replace('"', "&quot;")}'
