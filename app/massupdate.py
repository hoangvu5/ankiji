"""Update cards: change many notes already in Anki at once.

Pick decks, narrow them with an Anki search (the AI can write it), then preview one action:
add tags, edit fields with the AI, find and replace, or attach a Nadeshiko clip. Nothing is
written until the user applies, and massupdate_undo.json can put the last apply back.
"""
import hashlib
import html
import json
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import anki, autotag, llm, media, nadeshiko, ratelimit, wordmatch
from .paths import data

UNDO_PATH = data("massupdate_undo.json")
ACTIONS = ("tag", "edit", "replace", "media")
ORDERS = ("oldest", "newest", "random")  # which notes "only the first N" keeps
INFO_CHUNK = 500     # note IDs per notesInfo call
APPLY_CHUNK = 100    # actions per AnkiConnect multi call
PLAIN_CHARS = 400    # per field for tagging and the preview; the start of a card is enough
EDIT_BATCH = 10      # notes per AI call when editing (whole fields are sent, so fewer than tagging)
EDIT_CHARS = 4000    # longer fields are not sent for editing: the AI may cut them
EDIT_RETRIES = 2
SAMPLE_NOTES = 300   # notes read to learn the note types and fields of the chosen decks
LIST_NOTES = 1000    # notes listed under the search, to untick some
PROMPT_CHARS = 4000

_lock = threading.Lock()  # guards JOB and the undo file
JOB = {"running": False, "phase": "", "done": 0, "total": 0, "result": None, "action": "", "run": "",
       "options": {}, "rows": [], "summary": ""}
_current = {"job": None}  # llm.Job of the running preview, so it can be cancelled


class MassError(Exception):
    pass


# ---------- reading notes ----------
def _deck_query(name):
    # Anki search treats * and _ as wildcards and " ends the name, so escape them.
    return 'deck:"' + re.sub(r'([\\"*_])', r"\\\1", name) + '"'


def full_query(decks, search):
    decks = [str(d) for d in decks or [] if str(d).strip()]
    if not decks:
        raise MassError("Choose at least one deck.")
    q = "(" + " OR ".join(_deck_query(d) for d in decks) + ")"
    search = (search or "").strip()
    return q + (f" ({search})" if search else "")


def plain(value, limit=PLAIN_CHARS):
    v = re.sub(r"\[sound:[^\]]*\]", " ", value or "")
    v = re.sub(r"<br\s*/?>|</div>|</p>", " ", v, flags=re.I)
    v = html.unescape(re.sub(r"<[^>]+>", "", v))
    v = re.sub(r"\s+", " ", v).strip()
    return v[:limit] + ("..." if len(v) > limit else "")


def version(info):
    """Changes whenever the note is edited. Older AnkiConnect has no "mod", then the content decides."""
    if info.get("mod"):
        return str(info["mod"])
    body = json.dumps([info.get("fields"), info.get("tags")], sort_keys=True, ensure_ascii=False)
    return "h" + hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]


def _note(info):
    fields = sorted((info.get("fields") or {}).items(), key=lambda kv: kv[1].get("order", 0))
    vals = {k: v.get("value", "") for k, v in fields}
    names = list(vals)
    return {"id": info["noteId"], "ver": version(info), "model": info.get("modelName", ""),
            "tags": list(info.get("tags") or []), "fields": vals,
            "front": plain(vals[names[0]]) if names else "", "back": plain(vals[names[1]]) if len(names) > 1 else ""}


def notes_info(ids):
    out = []
    for i in range(0, len(ids), INFO_CHUNK):
        out += [n for n in anki.invoke("notesInfo", notes=ids[i:i + INFO_CHUNK]) if n and n.get("noteId")]
    return out


def _find_ids(query):
    try:
        return sorted(anki.invoke("findNotes", query=query))
    except anki.AnkiError as e:
        if "connect" in str(e).lower() or "reach" in str(e).lower():
            raise
        raise MassError(f"Anki didn't accept this search: {e}")


def _field_names(notes):
    out = []
    for n in notes:
        for k in n["fields"]:
            if k not in out:
                out.append(k)
    return out


def limit_ids(ids, limit, order, seed=""):
    """Anki search has no "top N", so the app cuts the list. Note IDs are the time each note was added.
    Random is seeded by the search so Find and the preview pick the same notes."""
    ids = sorted(ids)
    if order == "newest":
        ids.reverse()
    elif order == "random":
        random.Random(seed).shuffle(ids)
    return ids[:limit] if limit and limit > 0 else ids


def _query_ids(decks, search, limit, order):
    q = full_query(decks, search)
    found = _find_ids(q)
    return limit_ids(found, limit, order, q), len(found)


def clean_limit(limit, order):
    try:
        limit = max(0, int(limit or 0))
    except (TypeError, ValueError):
        raise MassError("The number of notes must be a whole number.")
    return limit, order if order in ORDERS else "oldest"


def chosen_ids(decks, search, limit, order, skip):
    return [i for i in _query_ids(decks, search, limit, order)[0] if i not in skip]


def find(decks, search, limit=0, order="oldest"):
    """Count, sample and list of the notes a search matches, plus their field names.
    count = notes kept after the limit, total = all the search matches."""
    limit, order = clean_limit(limit, order)
    ids, total = _query_ids(decks, search, limit, order)
    listed = [_note(n) for n in notes_info(ids[:LIST_NOTES])]
    by_id = {n["id"]: n for n in listed}
    listed = [by_id[i] for i in ids[:LIST_NOTES] if i in by_id]  # keep the chosen order
    sample = listed[:SAMPLE_NOTES]
    models = {}
    for n in sample:
        models[n["model"]] = models.get(n["model"], 0) + 1
    return {"count": len(ids), "total": total, "sample": [n["front"] for n in sample[:5]],
            "notes": [{"id": n["id"], "front": n["front"][:80], "back": n["back"][:80]} for n in listed],
            "fields": _field_names(sample), "models": list(models)}


# ---------- the AI writes the search ----------
SEARCH_SYSTEM = """You turn a description of Anki notes into an Anki search query.

Anki search syntax:
- Words match anywhere in any field: dog cat (both), dog OR cat, -dog (not), (a OR b) c, "exact phrase".
- A field: Front:dog means the WHOLE field is exactly "dog". Use * for anything: Front:*dog* contains dog.
  Front: (nothing after the colon) means the field is empty. Front:_* means it is not empty.
  Field names with spaces go in quotes: "Word Meaning:*x*". Field searches ignore case.
- Regex: "Front:re:^\\d+$" or re:pattern for any field. Without accents: nc:uber.
- Tags: tag:food, tag:grammar::* (with children), tag:none (no tags), -tag:food.
- Note type: note:Basic, "note:Japanese Card Format".
- Cards: is:new, is:learn, is:review, is:due, is:suspended, is:buried, flag:1 (red) to flag:7.
- Properties: prop:ivl>=30 (interval days), prop:due=1 (due tomorrow), prop:lapses>3, prop:reps>10,
  prop:ease<2.5. Added in the last n days: added:7. Edited: edited:7. Answered: rated:7, rated:7:1 (pressed Again).
- Media files are referenced inside fields: images as <img src="name.webp">, audio and video as [sound:name.mp3].
  So "has an mp3" is Media:*.mp3*, "has an image" is Media:*<img*.
- Escape a literal * or _ with a backslash, and a literal " with \\".

The app already limits the search to the decks the user chose, so never add deck:.
Use the note types and field names below; match the field the user means by its meaning.
Answer with the query and a one-line plain explanation of what it finds.

Note types and fields in the chosen decks (with one example value each):
{fields}
"""
SEARCH_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}, "explain": {"type": "string"}},
    "required": ["query", "explain"],
    "additionalProperties": False,
}


def _fields_context(decks):
    ids = _find_ids(full_query(decks, ""))
    notes = [_note(n) for n in notes_info(ids[:SAMPLE_NOTES])]
    by_model = {}
    for n in notes:
        m = by_model.setdefault(n["model"], {})
        for k, v in n["fields"].items():
            if not m.get(k) and v.strip():
                m[k] = v
            m.setdefault(k, "")
    lines = []
    for model, fields in by_model.items():
        lines.append(f'Note type "{model}":')
        for k, v in fields.items():
            lines.append(f"  - {k}: " + (json.dumps(v[:150], ensure_ascii=False) if v else "(empty in the sample)"))
    return "\n".join(lines) or "(no notes in these decks)"


def write_search(provider, settings, decks, text):
    text = (text or "").strip()
    if not text:
        raise MassError("Describe the notes you want first.")
    system = SEARCH_SYSTEM.format(fields=_fields_context(decks))
    user = "Which notes: " + text[:PROMPT_CHARS]
    for attempt in range(2):
        ans = llm.ask(provider, settings, system, user, SEARCH_SCHEMA, (), None, "anki_search",
                      '{"query":"...","explain":"..."}')
        q = str(ans.get("query") or "").strip()
        q = re.sub(r'(?i)(^|\s)-?"?deck:("[^"]*"|\S+)"?', " ", q).strip()  # the decks are added by the app
        try:
            count = len(_find_ids(full_query(decks, q)))
            return {"query": q, "explain": str(ans.get("explain") or ""), "count": count}
        except MassError as e:
            if attempt:
                raise
            user += f"\n\nYour query {q!r} was rejected by Anki ({e}). Write a valid one."


# ---------- actions ----------
def _row(n, **kw):
    return {"id": n["id"], "ver": n["ver"], "front": n["front"], "back": n["back"],
            "status": "change", "fields": {}, "files": {}, **kw}


def _changed(a, b):
    return (a or "").strip() != (b or "").strip()


# Find and replace
def replacer(find_text, repl, regex, case):
    if not find_text:
        raise MassError("Type what to find.")
    flags = 0 if case else re.I
    try:
        pat = re.compile(find_text if regex else re.escape(find_text), flags)
    except re.error as e:
        raise MassError(f"The pattern isn't valid: {e}")
    if regex:
        # people often write $1 for a group, as in most editors; Python wants \g<1>
        repl = re.sub(r"\$(\d+)", r"\\g<\1>", repl)
        try:
            pat.sub(repl, "")
        except (re.error, IndexError) as e:
            raise MassError(f"The replacement isn't valid: {e}")
        return lambda v: pat.sub(repl, v)
    return lambda v: pat.sub(lambda _m: repl, v)


def _do_replace(notes, opt):
    fn = replacer(opt.get("find", ""), opt.get("replace", ""), opt.get("regex"), opt.get("case"))
    want = opt.get("fields") or []
    rows, same = [], 0
    for n in notes:
        ch = {}
        for k, v in n["fields"].items():
            if want and k not in want:
                continue
            new = fn(v)
            if new != v:
                ch[k] = [v, new]
        if ch:
            rows.append(_row(n, fields=ch))
        else:
            same += 1
    return rows, {"same": same}


# Edit with AI
EDIT_SYSTEM = """You edit Anki notes in bulk, following the user's instructions.

Fields you may change, and the answer key for each:
{keys}
Other fields are shown for context only.

Rules:
- Change only what the instructions ask for. Keep everything else exactly as it is, character for
  character, including HTML tags, [sound:...] tags, image tags, furigana like 漢字[かんじ] and line breaks.
- If a note needs no change, return its fields unchanged. Never shorten or summarise a field unless asked.
- If a note does not have one of the fields, return "" for it.
- Answer for every note you are given, exactly once, using its "id".

The user's instructions:
{prompt}
"""


def _edit_schema(n):
    props = {"id": {"type": "string"}, **{f"f{i}": {"type": "string"} for i in range(n)}}
    return {
        "type": "object",
        "properties": {"notes": {"type": "array", "items": {
            "type": "object", "properties": props, "required": list(props), "additionalProperties": False}}},
        "required": ["notes"],
        "additionalProperties": False,
    }


def edit_batch(provider, settings, notes, fields, prompt, job):
    """Returns ({note_id: {field: new value}}, {note_id: reason})."""
    keys = {f"f{i}": f for i, f in enumerate(fields)}
    system = EDIT_SYSTEM.format(keys="\n".join(f'- {k} = "{f}"' for k, f in keys.items()), prompt=prompt.strip())
    schema = _edit_schema(len(fields))
    hint = '{"notes":[{"id":"n1",' + ",".join(f'"{k}":"..."' for k in keys) + "}]}"
    by_key = {f"n{i + 1}": n for i, n in enumerate(notes)}
    todo, done = list(by_key), {}
    for attempt in range(EDIT_RETRIES + 1):
        job.check()
        lines = [json.dumps({"id": k, "note_type": by_key[k]["model"], "fields": by_key[k]["fields"]}, ensure_ascii=False)
                 for k in todo]
        user = "NOTES (one JSON object per line):\n" + "\n".join(lines) + "\n"
        if attempt:
            user += "\nThese notes were missing from your previous answer, answer them: " + ", ".join(todo) + "\n"
        try:
            answer = llm.ask(provider, settings, system, user, schema, (), job, "anki_edits", hint)
        except ValueError:
            job.check()
            answer = {}
        except RuntimeError as e:
            job.check()
            if "did not return JSON" not in str(e):
                raise
            answer = {}
        items = answer.get("notes") if isinstance(answer, dict) else None
        for it in items if isinstance(items, list) else []:
            k = str(it.get("id", "")) if isinstance(it, dict) else ""
            if k not in todo or k in done:
                continue
            note = by_key[k]
            done[k] = {f: str(it.get(fk, "")) for fk, f in keys.items() if f in note["fields"] and isinstance(it.get(fk), str)}
        todo = [k for k in todo if k not in done]
        if not todo:
            break
    return ({by_key[k]["id"]: v for k, v in done.items()},
            {by_key[k]["id"]: "The AI didn't answer for this note." for k in todo})


def _do_edit(notes, opt, provider, settings, job):
    fields = [f for f in opt.get("fields") or [] if f]
    prompt = str(opt.get("prompt") or "")
    if not fields:
        raise MassError("Tick at least one field the AI may change.")
    if not prompt.strip():
        raise MassError("Write what the AI should change.")
    if len(prompt) > PROMPT_CHARS:
        raise MassError(f"The instructions are too long. Keep them under {PROMPT_CHARS} characters.")
    rows, targets = [], []
    for n in notes:
        if not any(f in n["fields"] for f in fields):
            continue
        if any(len(v) > EDIT_CHARS for v in n["fields"].values()):
            rows.append(_row(n, status="failed", reason=f"A field is longer than {EDIT_CHARS} characters, so it isn't sent to the AI."))
        else:
            targets.append(n)
    batches = [targets[i:i + EDIT_BATCH] for i in range(0, len(targets), EDIT_BATCH)]
    new, failed, error, done = {}, {}, None, 0
    _set_job(phase="ai", done=0, total=len(targets))
    with ThreadPoolExecutor(3 if provider == "openai" else 2) as pool:
        futures = {pool.submit(edit_batch, provider, settings, b, fields, prompt, job): b for b in batches}
        for f in as_completed(futures):
            try:
                good, bad = f.result()
            except llm.Cancelled:
                continue
            except Exception as e:
                if not job.cancelled:
                    error = str(e)
                    job.cancel()
                continue
            new.update(good)
            failed.update(bad)
            done += len(futures[f])
            _set_job(done=done)
    same = 0
    for n in targets:
        if n["id"] in failed:
            rows.append(_row(n, status="failed", reason=failed[n["id"]]))
        elif n["id"] in new:
            ch = {k: [n["fields"][k], v] for k, v in new[n["id"]].items() if _changed(n["fields"][k], v)}
            if ch:
                rows.append(_row(n, fields=ch))
            else:
                same += 1
    return rows, {"same": same, "sent": len(targets), "not_done": len(targets) - len(new) - len(failed), "error": error}


# Add tags
def _do_tag(notes, opt, provider, settings, job):
    mode = opt.get("mode")
    if mode not in autotag.MODES:
        raise MassError("Choose what to do with cards that already have tags.")
    tags = autotag.clean_tags(opt.get("tags"))
    try:
        mn, mx = autotag.check_options(tags, opt.get("min"), opt.get("max"))
    except autotag.TagError as e:
        raise MassError(str(e))
    prompt = str(opt.get("prompt") or "")
    if len(prompt) > PROMPT_CHARS:
        raise MassError(f"The tagging prompt is too long. Keep it under {PROMPT_CHARS} characters.")
    skipped = [n for n in notes if mode == "skip" and n["tags"]]
    targets = [n for n in notes if not (mode == "skip" and n["tags"])]
    _set_job(phase="ai")
    ai, failed, cached, error = autotag.find_tags(provider, settings, targets, tags, mn, mx, prompt, job,
                                                  lambda d, t: _set_job(done=d, total=t))
    rows, same = [], 0
    for n in targets:
        if n["id"] in failed:
            rows.append(_row(n, status="failed", reason=failed[n["id"]], tags=[n["tags"], n["tags"]]))
        elif n["id"] in ai:
            after, added, removed = autotag.plan(n, ai[n["id"]], mode)
            if added or removed:
                rows.append(_row(n, tags=[n["tags"], after], added=added, removed=removed))
            else:
                same += 1
    return rows, {"same": same, "skipped": len(skipped), "cached": cached, "sent": len(targets) - cached,
                  "not_done": len(targets) - len(ai) - len(failed), "error": error}


# Attach media clip
def _do_media(notes, opt, settings, job):
    key = settings.get("nadeshiko_api_key", "")
    if not key:
        raise MassError("Add your Nadeshiko API key in the Nadeshiko tab first.")
    target, word = opt.get("field") or "", opt.get("word_field") or ""
    if not target:
        raise MassError("Choose the field the clip goes into.")
    replace = bool(opt.get("replace"))
    cats = settings.get("mass_media_categories") or ["ANIME"]
    fallback = bool(settings.get("mass_media_fallback", True))
    missing = str(settings.get("mass_media_missing") or "")
    retry = bool(settings.get("mass_media_retry"))
    mine = nadeshiko.my_ids()
    counts = {"no_field": 0, "had_media": 0, "marked": 0, "same": 0}
    todo = []
    for n in notes:
        if target not in n["fields"]:
            counts["no_field"] += 1
        elif media.is_missing(n["fields"][target], missing):
            # searched before without luck, so it costs requests only when asked
            if retry:
                todo.append(n)
            else:
                counts["marked"] += 1
        elif n["fields"][target].strip() and not replace:
            counts["had_media"] += 1
        else:
            todo.append(n)
    _set_job(phase="media", done=0, total=len(todo))

    def one(n):
        job.check()
        w = n["fields"].get(word) if word in n["fields"] else next(iter(n["fields"].values()), "")
        headword, readings = wordmatch.parse(w)
        term = wordmatch.label(headword, readings)
        sid = media.sentence_id(n["fields"][target])
        c = media.segment(key, sid, mine, job.check, headword, readings) if sid else None
        if c:
            c["fixed"] = media.has_fix(n["fields"][target], c)     # don't undo an earlier fix
            return n, term, [c], True, []
        res = media.find(key, headword, cats, mine, fallback, job.check, readings)
        return n, term, res["candidates"], False, res["next"]

    rows, stop, done = [], None, 0
    furigana = bool(settings.get("mass_media_furigana"))
    with ThreadPoolExecutor(3) as pool:
        futures = {pool.submit(one, n): n for n in todo}
        for f in as_completed(futures):
            try:
                n, term, found, same, following = f.result()
                error = ""
            except llm.Cancelled:
                continue
            except media.MediaError as e:
                if not job.cancelled:  # bad key or limit reached: the rest would fail the same way
                    stop = str(e)
                    job.cancel()
                continue
            except Exception as e:
                n, term, found, same, following = futures[f], "", [], False, []
                error = f"Something went wrong: {e}"
            done += 1
            _set_job(done=done)
            row = _row(n, fields={target: [n["fields"][target], n["fields"][target]]},
                       media={"field": target, "term": term, "candidates": found, "idx": 0 if found else -1,
                              "same": same, "error": error, "next": following})
            _media_pick(row, furigana, missing)
            counts["same"] += row["status"] == "same"
            rows.append(row)
    order = {n["id"]: i for i, n in enumerate(todo)}
    rows.sort(key=lambda r: order[r["id"]])
    counts["reading"] = sum(r["status"] == "change" and r["media"]["idx"] == 0 and r["media"]["candidates"][0].get("match") == "reading"
                            and not r["media"]["candidates"][0].get("fixed") for r in rows)
    return rows, {**counts, "not_done": len(todo) - done, "error": stop}


def _media_pick(row, furigana, missing=""):
    """Set a media row's new field value from its chosen sentence (row["media"]["idx"], -1 = none).
    missing: text for the field when nothing was found ("" = leave the field as it is).
    A value the field already has makes the row "same": nothing to apply, but another sentence can be picked."""
    _media_value(row, furigana, missing)
    if row["status"] == "change" and not _changed(*row["fields"][row["media"]["field"]]):
        row.update(status="same", files={}, note="The card already has this.")


def _media_value(row, furigana, missing):
    md = row["media"]
    target = md["field"]
    old = row["fields"][target][0]
    c = md["candidates"][md["idx"]] if md["idx"] >= 0 else None
    if not c and missing.strip() and (md.get("none") or not md.get("error") and not md["candidates"]):
        row.update(status="change", reason="", fields={target: [old, media.missing_html(missing)]}, files={},
                   note="None of the sentences fit, so your placeholder goes in." if md.get("none")
                   else "No sentence found, so your placeholder goes in.")
        return
    if not c:
        reason = md.get("error") or ("Media removed." if md["candidates"] else None) or (f'No sentence found for "{md["term"]}".' if md["term"] else "The word field is empty.")
        row.update(status="failed", reason=reason, fields={target: [old, old]}, files={}, note="")
        return
    same = md.get("same") and md["idx"] == 0
    row.update(status="change", reason="", fields={target: [old, media.field_html(c, furigana)]},
               files={c["video_file"]: c["video"]},
               note="Same sentence as before, as a video clip" if same else
                    ("Your anime: " if c["mine"] else "Other title: ") + c["source"])


def _clean_candidate(c):
    """A sentence sent back by the page: only Nadeshiko clips with the fields the Media value needs."""
    if not isinstance(c, dict):
        raise MassError("Bad sentence.")
    video, name = str(c.get("video") or ""), str(c.get("video_file") or "")
    if not video.startswith(media.CDN) or not media.FILE_RE.fullmatch(name):
        raise MassError("Bad sentence.")
    keep = ("id", "ja", "ja_html", "ja_furi", "ja_ruby", "en", "en_machine", "image", "source", "category", "mine",
            "match", "shown", "fixed")
    out = {k: c.get(k) for k in keep}
    for k in ("ja_html", "en", "source"):
        out[k] = str(out[k] or "")
    fix = c.get("fix")
    if isinstance(fix, dict):
        out["fix"] = {k: fix.get(k) and str(fix[k]) for k in ("ja_html", "ja_furi", "ja_ruby", "label")}
        out["fix"].update(ja_html=str(fix.get("ja_html") or ""), text_changed=bool(fix.get("text_changed")))
    else:
        out["fix"] = None
    out["fixed"] = bool(out["fixed"])
    return {**out, "video": video, "video_file": name, "mine": bool(out["mine"])}


def pick(note_id, term, candidates, idx, furigana, searched=False, missing="", following=None, fixed=None,
         none=False):
    """Choose another sentence for one row of an Attach media clip preview.
    candidates: the row's own list, or a new search's (with its term, searched=True and following =
    what the search gave as "next"). fixed: turn the subtitle fix of the chosen sentence on or off.
    none: no sentence fits, so the field gets the missing text."""
    cands = [_clean_candidate(c) for c in candidates or []]
    idx = int(idx)
    if not -1 <= idx < len(cands) or (none and idx != -1):
        raise MassError("Bad sentence.")
    if none and not missing.strip():
        raise MassError('Type a text under "If no sentence is found" first.')
    with _lock:
        if JOB["running"] or JOB["action"] != "media":
            raise MassError("Preview the media clips first.")
        row = next((r for r in JOB["rows"] if r["id"] == int(note_id)), None)
        if not row or not row.get("media"):
            raise MassError("That note is not in the preview.")
        if row["status"] == "applied":
            raise MassError("Already applied. Preview again to change it.")
        md = row["media"]
        if searched:
            # "Other sentences" keeps the note's own sentence first
            same = bool(md.get("same")) and cands[:1] == md["candidates"][:1]
            md.update(term=str(term or ""), candidates=cands, same=same, searched=True, error="",
                      next=following or [])
        elif md["candidates"] != cands:
            raise MassError("Preview again: this row has changed.")
        md["idx"], md["none"] = idx, bool(none)
        if fixed is not None and idx >= 0:
            md["candidates"][idx]["fixed"] = bool(fixed)
        _media_pick(row, furigana, missing)
        return json.loads(json.dumps(row))


# ---------- background job ----------
def _set_job(**kw):
    with _lock:
        JOB.update(kw)


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _summary(action, total, rows, extra):
    change = sum(r["status"] == "change" for r in rows)
    failed = sum(r["status"] == "failed" for r in rows)
    parts = [f"Found {_plural(total, 'note')}."]
    if extra.get("skipped"):
        parts.append(f"Skipped {extra['skipped']} that already had tags.")
    if extra.get("no_field"):
        parts.append(f"{extra['no_field']} have no such field.")
    if extra.get("reading"):
        parts.append(f'{_plural(extra["reading"], "sentence")} may read the word differently: look for "Other reading".')
    if extra.get("had_media"):
        parts.append(f"{extra['had_media']} already have media (tick Replace to change them).")
    if extra.get("marked"):
        parts.append(f"{extra['marked']} had no sentence last time (tick Search again to try them).")
    if action in ("tag", "edit") and "sent" in extra:
        parts.append(f"{extra['sent']} sent to the AI" + (f", {extra['cached']} from earlier runs." if extra.get("cached") else "."))
    parts.append(f"{change} to change, {extra.get('same', 0)} already fine.")
    if failed:
        parts.append(f"{_plural(failed, 'note')} could not be done (see the table).")
    if extra.get("not_done"):
        parts.append(f"{extra['not_done']} not done yet.")
    return " ".join(parts)


def _run(action, provider, settings, decks, search, opt, skip, limit, order, job):
    try:
        _set_job(phase="read", done=0, total=0)
        ids = chosen_ids(decks, search, limit, order, skip)
        notes = [_note(n) for n in notes_info(ids)]
        if not notes:
            raise MassError("No notes match. Change the decks or the search, or tick some notes.")
        if action == "tag":
            rows, extra = _do_tag(notes, opt, provider, settings, job)
        elif action == "edit":
            rows, extra = _do_edit(notes, opt, provider, settings, job)
        elif action == "replace":
            rows, extra = _do_replace(notes, opt)
        else:
            rows, extra = _do_media(notes, opt, settings, job)
        error = extra.get("error")
        if error:
            result = {"kind": "bad", "message": error}
        elif job.cancelled:
            more = {"tag": " Tags found so far are saved, so the next run continues from here.",
                    "media": " The clips found so far are below and can be applied."}
            result = {"kind": "warn", "message": "Stopped." + more.get(action, "")}
        else:
            result = {"kind": "warn" if any(r["status"] == "failed" for r in rows) else "good", "message": ""}
        _set_job(rows=rows, summary=_summary(action, len(notes), rows, extra), result=result)
    except (MassError, anki.AnkiError, media.MediaError) as e:
        _set_job(rows=[], summary="", result={"kind": "bad", "message": str(e)})
    except Exception as e:
        _set_job(rows=[], summary="", result={"kind": "bad", "message": f"Something went wrong: {e}"})
    finally:
        _current["job"] = None
        _set_job(running=False, phase="")


def start(action, provider, settings, decks, search, opt, skip=(), limit=0, order="oldest"):
    """skip: IDs of notes the user unticked under the search. limit/order: keep only the first N notes."""
    skip = {int(i) for i in skip or []}
    limit, order = clean_limit(limit, order)
    if action not in ACTIONS:
        raise MassError("Choose what to do.")
    full_query(decks, search)  # checks the decks before starting
    if action == "replace":
        replacer(opt.get("find", ""), opt.get("replace", ""), opt.get("regex"), opt.get("case"))
    job = llm.Job()
    with _lock:
        if JOB["running"]:
            return False
        JOB.update(running=True, phase="start", done=0, total=0, result=None, rows=[], summary="",
                   action=action, options=opt, run=str(time.time()))
        _current["job"] = job
    threading.Thread(target=_run, args=(action, provider, settings, decks, search, opt, skip, limit, order, job), daemon=True).start()
    return True


def cancel():
    job = _current["job"]
    if job:
        job.cancel()
    return bool(job)


def _undo_info():
    u = _load_undo()
    return {"count": len(u["notes"]), "action": u.get("action", ""), "time": u.get("time", 0)} if u.get("notes") else None


def view():
    with _lock:
        out = json.loads(json.dumps(JOB))
        out["undo"] = _undo_info()
    out["wait"] = ratelimit.waiting() if out["running"] and out["phase"] == "media" else 0
    return out


# ---------- apply and undo ----------
def _multi(actions):
    """Run (action, params) pairs in chunks. Returns {index: error} for the ones that failed."""
    errors = {}
    for i in range(0, len(actions), APPLY_CHUNK):
        part = actions[i:i + APPLY_CHUNK]
        res = anki.invoke("multi", actions=[{"action": a, "version": 6, "params": p} for a, p in part])
        for j, r in enumerate(res or []):
            if isinstance(r, dict) and r.get("error"):
                errors[i + j] = str(r["error"])
    return errors


def _load_undo():
    try:
        with open(UNDO_PATH, encoding="utf-8") as f:
            u = json.load(f)
            return u if isinstance(u.get("notes"), list) else {"notes": []}
    except (OSError, ValueError, AttributeError):
        return {"notes": []}


def _save_undo(u):
    if not u.get("notes"):
        try:
            os.remove(UNDO_PATH)
        except OSError:
            pass
        return
    tmp = UNDO_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(u, f, ensure_ascii=False)
    os.replace(tmp, UNDO_PATH)


def _label(r):
    return (r.get("front") or str(r["id"]))[:40]


def apply(ids):
    """Write the previewed changes of the chosen notes into Anki."""
    want = {int(i) for i in ids}
    with _lock:
        if JOB["running"]:
            raise MassError("Wait until the preview has finished.")
        action, run, opt = JOB["action"], JOB["run"], JOB["options"]
        rows = [r for r in JOB["rows"] if r["status"] == "change" and r["id"] in want]
    if not rows:
        raise MassError("Nothing to apply.")
    fresh = {n["noteId"]: n for n in notes_info([r["id"] for r in rows])}
    errors, ok = [], []
    for r in rows:
        n = fresh.get(r["id"])
        if not n:
            errors.append(f"{_label(r)}: the note is gone from Anki.")
        elif version(n) != r["ver"]:
            errors.append(f"{_label(r)}: edited in Anki after the preview, so it was left alone. Preview again to include it.")
        else:
            ok.append(r)
    files = {}
    for r in ok:
        files.update(r.get("files") or {})
    saved, store_errors = media.store(anki.invoke, files)
    errors += store_errors
    for r in ok:
        for v in r["fields"].values():
            v[1] = media.rename(v[1], saved)
    actions, owner = [], []
    for r in ok:
        if r["fields"]:
            actions.append(("updateNoteFields", {"note": {"id": r["id"], "fields": {k: v[1] for k, v in r["fields"].items()}}}))
            owner.append(r)
        if "tags" in r:
            if opt.get("mode") == "add":  # addTags merges with whatever the note has now
                actions.append(("addTags", {"notes": [r["id"]], "tags": " ".join(r["added"])}))
            else:
                actions.append(("updateNoteTags", {"note": r["id"], "tags": r["tags"][1]}))
            owner.append(r)
    bad = _multi(actions) if actions else {}
    failed_ids = set()
    for i, e in bad.items():
        failed_ids.add(owner[i]["id"])
        errors.append(f"{_label(owner[i])}: {e}")
    done = [r for r in ok if r["id"] not in failed_ids]
    try:
        after = {n["noteId"]: version(n) for n in notes_info([r["id"] for r in done])}
    except anki.AnkiError:
        after = {}
    if action in ("tag", "media"):  # a clip or new tags don't change what the note is about
        autotag.update_versions({r["id"]: (r["ver"], after.get(r["id"])) for r in done})
    with _lock:
        u = _load_undo()
        if u.get("run") != run:
            u = {"run": run, "action": action, "notes": []}
        u["time"] = time.time()
        have = {e["id"] for e in u["notes"]}
        for r in done:
            if r["id"] in have:
                continue
            n = fresh[r["id"]]
            u["notes"].append({"id": r["id"], "ver": after.get(r["id"], ""),
                               "fields": {k: n["fields"][k]["value"] for k in r["fields"] if k in n["fields"]},
                               "tags": list(n.get("tags") or []) if "tags" in r else None})
        _save_undo(u)
        for r in JOB["rows"]:
            if r["id"] in {d["id"] for d in done} and r["status"] == "change":
                r["status"] = "applied"
                r["ver"] = after.get(r["id"], r["ver"])
    return {"applied": len(done), "errors": errors}


def undo():
    with _lock:
        if JOB["running"]:
            raise MassError("Wait until the preview has finished.")
        u = _load_undo()
    if not u.get("notes"):
        raise MassError("There is nothing to undo.")
    fresh = {n["noteId"]: n for n in notes_info([e["id"] for e in u["notes"]])}
    actions, owner, errors, todo = [], [], [], []
    for e in u["notes"]:
        n = fresh.get(e["id"])
        if not n:
            errors.append(f"Note {e['id']}: gone from Anki.")
        elif e.get("ver") and version(n) != e["ver"]:
            errors.append(f"{_note(n)['front'][:40] or e['id']}: edited in Anki after the apply, so it was left as it is now.")
        else:
            todo.append(e)
    for e in todo:
        if e.get("fields"):
            actions.append(("updateNoteFields", {"note": {"id": e["id"], "fields": e["fields"]}}))
            owner.append(e)
        if e.get("tags") is not None:
            actions.append(("updateNoteTags", {"note": e["id"], "tags": e["tags"]}))
            owner.append(e)
    bad = _multi(actions) if actions else {}
    failed = {owner[i]["id"] for i in bad}
    errors += [f"Note {owner[i]['id']}: {err}" for i, err in bad.items()]
    restored = {e["id"] for e in todo if e["id"] not in failed}
    try:
        now = {n["noteId"]: version(n) for n in notes_info(sorted(restored))}
    except anki.AnkiError:
        now = {}
    with _lock:
        u["notes"] = [e for e in u["notes"] if e["id"] in failed]  # only a failed restore can be tried again
        _save_undo(u)
        for r in JOB["rows"]:
            if r["id"] in restored and r["status"] == "applied":
                r["status"] = "change"
                r["ver"] = now.get(r["id"], r["ver"])
    return {"restored": len(restored), "errors": errors}
