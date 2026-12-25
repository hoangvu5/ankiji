import copy
import json
import os
import threading
import uuid
from typing import List

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from . import anki, autotag, extract, llm, massupdate, media, nadeshiko, notetypes, ratelimit, similar, wordmatch
from .prompts import DEFAULT_PROMPTS
from .paths import STATIC_DIR, data

SETTINGS_PATH = data("settings.json")

DEFAULTS = {
    "provider": "openai",
    "openai_api_key": "",
    "openai_model": "gpt-5.4-mini",
    "codex_model": "",
    "claude_model": "",
    "prompts": DEFAULT_PROMPTS,
    "active_prompt": DEFAULT_PROMPTS[0]["name"],
    "delivery": "ankiconnect",
    "deck": "Default",
    "model": "Basic",
    "manual_fields": "Front, Back",
    "direction": "forward",
    "dup_scope": "deck",
    "pdf_mode": "auto",
    "theme": "system",
    "nadeshiko_api_key": "",
    "mal_profile": "",
    "media_field": "Media",
    "media_search_field": "",
    "media_categories": ["ANIME"],
    "media_fallback": True,
    "media_furigana": False,
    "media_missing": "",       # put in the field when no sentence is found ("" = leave it empty)
    "autotag_tags": [],
    "autotag_min": 1,
    "autotag_max": 3,
    "autotag_decks": [],
    "autotag_mode": "add",
    "autotag_prompt": "",
    "mass_action": "tag",
    "mass_describe": "",
    "mass_search": "",
    "mass_limit": 0,
    "mass_order": "oldest",
    "edit_fields": [],
    "edit_prompt": "",
    "replace_find": "",
    "replace_with": "",
    "replace_fields": [],
    "replace_regex": False,
    "replace_case": False,
    "media_replace": False,
    "mass_media_categories": ["ANIME"],
    "mass_media_fallback": True,
    "mass_media_furigana": False,
    "mass_media_missing": "",
    "mass_media_retry": False,   # search again for notes that already hold mass_media_missing
}

RESET_GROUPS = {
    "anki": ["delivery", "deck", "model", "manual_fields", "direction", "dup_scope"],
    "ai": ["provider", "openai_model", "codex_model", "claude_model"],
    "prompt": ["prompts", "active_prompt"],
    "key": ["openai_api_key"],
    "display": ["theme", "pdf_mode"],
    "nadeshiko": ["nadeshiko_api_key", "mal_profile"],
    "media": ["media_field", "media_search_field", "media_categories", "media_fallback", "media_furigana", "media_missing"],
    "mass": ["autotag_tags", "autotag_min", "autotag_max", "autotag_decks", "autotag_mode", "autotag_prompt",
             "mass_action", "mass_describe", "mass_search", "mass_limit", "mass_order", "edit_fields", "edit_prompt", "replace_find",
             "replace_with", "replace_fields", "replace_regex", "replace_case", "media_replace",
             "mass_media_categories", "mass_media_fallback", "mass_media_furigana", "mass_media_missing",
             "mass_media_retry"],
}

_lock = threading.Lock()
IMAGES = {}  # id -> {"name", "b64"}
JOBS = {}    # generation job id -> llm.Job, so a running generation can be cancelled


def load_settings():
    s = copy.deepcopy(DEFAULTS)
    saved = {}
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:
            pass
    for k in ("categories", "fallback", "furigana"):
        # Update cards used to share these with Create cards: start from what the user had chosen there
        if f"media_{k}" in saved and f"mass_media_{k}" not in saved:
            saved[f"mass_media_{k}"] = saved[f"media_{k}"]
    s.update(saved)
    if not s["prompts"]:
        s["prompts"] = copy.deepcopy(DEFAULT_PROMPTS)
    if s["active_prompt"] not in [p["name"] for p in s["prompts"]]:
        s["active_prompt"] = s["prompts"][0]["name"]
    return s


def save_settings(s):
    with _lock, open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def public(s):
    p = {k: v for k, v in s.items() if k not in ("openai_api_key", "nadeshiko_api_key")}
    key = s.get("openai_api_key") or os.environ.get("OPENAI_API_KEY", "")
    p["openai_key_hint"] = f"…{key[-4:]}" if key else ""
    nade = s.get("nadeshiko_api_key", "")
    p["nadeshiko_key_hint"] = f"…{nade[-4:]}" if nade else ""
    return p


app = FastAPI(title="Ankiji")


@app.get("/")
def index():
    # Without this, Edge can keep showing the old page for hours after an update
    return FileResponse(os.path.join(STATIC_DIR, "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/icon.png")
def icon():
    return FileResponse(os.path.join(STATIC_DIR, "icon.png"), media_type="image/png")


@app.get("/api/settings")
def get_settings():
    return public(load_settings())


@app.post("/api/settings")
def set_settings(data: dict = Body(...)):
    s = load_settings()
    for k, v in data.items():
        if k in ("openai_api_key", "nadeshiko_api_key") and not v:
            continue  # blank field = keep existing key
        if k == "prompts":
            v = [{"name": str(p.get("name", "")).strip()[:80], "text": str(p.get("text", ""))}
                 for p in v if isinstance(p, dict) and str(p.get("name", "")).strip()]
            if not v:
                continue
        if k == "autotag_tags":
            v = autotag.clean_tags(v)
        if k in ("autotag_min", "autotag_max"):
            try:
                v = max(0, int(v))
            except (TypeError, ValueError):
                continue
        if k == "autotag_mode" and v not in autotag.MODES:
            continue
        if k == "mass_action" and v not in massupdate.ACTIONS:
            continue
        if k in ("media_missing", "mass_media_missing"):
            v = str(v or "")[:media.MISSING_CHARS]
        if k == "mass_order" and v not in massupdate.ORDERS:
            continue
        if k == "mass_limit":
            try:
                v = max(0, int(v or 0))
            except (TypeError, ValueError):
                continue
        if k in DEFAULTS:
            s[k] = v
    if data.get("clear_openai_key"):
        s["openai_api_key"] = ""
    save_settings(s)
    return public(s)


@app.post("/api/settings/reset")
def reset_settings(data: dict = Body(...)):
    s = load_settings()
    for g in data.get("groups", []):
        for k in RESET_GROUPS.get(g, []):
            s[k] = copy.deepcopy(DEFAULTS[k])
    save_settings(s)
    return public(s)


@app.get("/api/provider/check")
def provider_check(provider: str):
    return llm.check_provider(provider, load_settings())


@app.post("/api/extract")
async def do_extract(files: List[UploadFile] = File(default=[]), pasted: str = Form(""), pdf_mode: str = Form("auto")):
    texts, images, warnings = [], [], []
    if pasted.strip():
        texts.append(pasted.strip())
    for f in files:
        data = await f.read()
        t, im, w = extract.extract_file(f.filename or "file", data, pdf_mode)
        texts += t
        images += im
        warnings += w
    out_imgs = []
    for im in images:
        iid = uuid.uuid4().hex
        IMAGES[iid] = im
        out_imgs.append({"id": iid, "name": im["name"], "thumb": extract.make_thumb(im["b64"])})
    return {"text": "\n\n".join(texts), "images": out_imgs, "warnings": warnings}


@app.post("/api/generate")
def do_generate(data: dict = Body(...)):
    s = load_settings()
    provider = data.get("provider") or s["provider"]
    fields = [f for f in (data.get("fields") or []) if f] or ["Front", "Back"]
    images = [IMAGES[i] for i in data.get("image_ids", []) if i in IMAGES]
    instructions = data.get("instructions", "")
    # The media field is filled later from Nadeshiko, so the AI must leave it alone.
    skip = data.get("media_field") if data.get("media_field") in fields[1:] else None
    if skip:
        instructions += f'\n\nAlways leave the field "{skip}" as an empty string. The app fills it later.'
    job_id = str(data.get("job_id") or uuid.uuid4().hex)
    job = JOBS[job_id] = llm.Job()
    try:
        cards = llm.generate(provider, s, fields, instructions, data.get("text", ""), images, job)
    except llm.Cancelled:
        raise HTTPException(409, "Cancelled.")
    except Exception as e:
        raise HTTPException(400, str(e))
    finally:
        JOBS.pop(job_id, None)
    for c in cards:
        c["fields"][0] = similar.clean_front(c["fields"][0])
    if skip:
        j = fields.index(skip)
        for c in cards:
            c["fields"][j] = ""
    return {"cards": cards, "fields": fields}


@app.post("/api/generate/cancel")
def cancel_generate(data: dict = Body(...)):
    job = JOBS.get(str(data.get("job_id")))
    if job:
        job.cancel()
    return {"cancelled": bool(job)}


@app.get("/api/anki/status")
def anki_status():
    return anki.status()


@app.get("/api/anki/fields")
def anki_fields(model: str, direction: str = "forward"):
    try:
        models = anki.invoke("modelNames")
        used, _ = anki.resolve([], model, direction, models)
        try:
            templates = list(anki.invoke("modelTemplates", modelName=model).keys())
        except anki.AnkiError:
            templates = []
        return {"fields": anki.fields_for(model), "send_as": used, "templates": templates}
    except anki.AnkiError as e:
        raise HTTPException(400, str(e))


@app.get("/api/notetypes")
def notetype_list():
    return notetypes.public()


@app.get("/api/notetypes/handwriting")
def notetype_handwriting():
    return FileResponse(notetypes.handwriting_path(), media_type="application/javascript",
                        filename=notetypes.HANDWRITING_FILE)


@app.get("/api/notetypes/pitch")
def notetype_pitch():
    return FileResponse(notetypes.pitch_path(), media_type="application/javascript", filename=notetypes.PITCH_FILE)


@app.post("/api/anki/pitch")
def anki_pitch(data: dict = Body(...)):
    try:
        return {"message": notetypes.set_pitch(str(data.get("model") or ""), bool(data.get("on")), anki.invoke)}
    except (anki.AnkiError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/anki/create-notetype")
def anki_create_notetype(data: dict = Body(...)):
    kind = data.get("kind")
    if kind not in notetypes.NOTE_TYPES:
        raise HTTPException(400, "Unknown note type.")
    try:
        return {"message": notetypes.create(kind, anki.invoke), "name": notetypes.NOTE_TYPES[kind]["name"]}
    except anki.AnkiError as e:
        raise HTTPException(400, str(e))


MEDIA_STOPPED = set()  # Fill media runs the page stopped; their searches still waiting give up


class _Stopped(Exception):
    pass


@app.post("/api/media/find")
def media_find(data: dict = Body(...)):
    s = load_settings()
    text = str(data.get("text") or "")
    term, readings = wordmatch.parse(text) if data.get("clean", True) else wordmatch.parse_typed(text)
    run = str(data.get("run") or "")

    def check():
        if run and run in MEDIA_STOPPED:
            raise _Stopped()
    try:
        check()
        out = media.find(s["nadeshiko_api_key"], term, data.get("categories") or [], nadeshiko.my_ids(),
                         bool(data.get("fallback")), check, readings, data.get("next"),
                         [str(i) for i in data.get("seen") or []])
    except media.MediaError as e:
        raise HTTPException(400, str(e))
    except _Stopped:
        raise HTTPException(409, "Stopped.")
    return {"term": wordmatch.label(term, readings), **out}


@app.post("/api/media/stop")
def media_stop(data: dict = Body(...)):
    if len(MEDIA_STOPPED) > 100:
        MEDIA_STOPPED.clear()
    MEDIA_STOPPED.add(str(data.get("run") or ""))
    return {"stopped": True}


@app.get("/api/media/status")
def media_status():
    s = load_settings()
    return {"has_key": bool(s["nadeshiko_api_key"]), "my_anime": len(nadeshiko.my_ids()), "wait": ratelimit.waiting()}


def _args(d):
    return d["cards"], d.get("deck") or "Default", d.get("model") or "Basic", d.get("direction", "forward"), d.get("dup_scope", "deck")


@app.post("/api/anki/check")
def anki_check(data: dict = Body(...)):
    try:
        return anki.check(*_args(data))
    except anki.AnkiError as e:
        raise HTTPException(400, str(e))


@app.post("/api/anki/add")
def anki_add(data: dict = Body(...)):
    try:
        return anki.add(*_args(data), media_files=data.get("media_files"))
    except anki.AnkiError as e:
        raise HTTPException(400, str(e))


@app.post("/api/export/tsv")
def export_tsv(data: dict = Body(...)):
    cards, deck, model, direction, _ = _args(data)
    n = max([len(data.get("fields") or [])] + [len(c["fields"]) for c in cards] + [2])
    _, text = anki.to_tsv(cards, deck, model, direction, n)
    safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in deck).strip() or "cards"
    return Response(text.encode("utf-8"), media_type="text/tab-separated-values; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe}-anki-import.txt"'})


@app.get("/api/nadeshiko/state")
def nadeshiko_state():
    return nadeshiko.view()


@app.post("/api/nadeshiko/sync")
def nadeshiko_sync():
    s = load_settings()
    if not s["mal_profile"].strip():
        raise HTTPException(400, "Paste your MyAnimeList profile link first.")
    if not nadeshiko.start_sync(s["nadeshiko_api_key"], s["mal_profile"]):
        raise HTTPException(409, "An update is already running.")
    return nadeshiko.view()


@app.post("/api/nadeshiko/search-again")
def nadeshiko_search_again(data: dict = Body(...)):
    s = load_settings()
    if not s["nadeshiko_api_key"]:
        raise HTTPException(400, "Add your Nadeshiko API key first.")
    if not nadeshiko.search_again(s["nadeshiko_api_key"], data["id"]):
        raise HTTPException(409, "An update is already running.")
    return nadeshiko.view()


@app.post("/api/nadeshiko/use")
def nadeshiko_use(data: dict = Body(...)):
    nadeshiko.set_use(data["id"], data["use"])
    return nadeshiko.view()


def _mass_call(fn, *args):
    try:
        return fn(*args)
    except (massupdate.MassError, anki.AnkiError, media.MediaError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/mass/write-search")
def mass_write_search(data: dict = Body(...)):
    s = load_settings()
    try:
        return _mass_call(massupdate.write_search, data.get("provider") or s["provider"], s, data.get("decks"), data.get("text"))
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/mass/find")
def mass_find(data: dict = Body(...)):
    return _mass_call(massupdate.find, data.get("decks"), data.get("search", ""), data.get("limit"), data.get("order"))


@app.post("/api/mass/start")
def mass_start(data: dict = Body(...)):
    s = load_settings()
    try:
        started = _mass_call(massupdate.start, data.get("action"), data.get("provider") or s["provider"], s,
                             data.get("decks"), data.get("search", ""), data.get("options") or {}, data.get("skip"),
                             data.get("limit"), data.get("order"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Bad note list.")
    if not started:
        raise HTTPException(409, "A preview is already running.")
    return massupdate.view()


@app.get("/api/mass/state")
def mass_state():
    return massupdate.view()


@app.post("/api/mass/cancel")
def mass_cancel():
    return {"cancelled": massupdate.cancel()}


@app.post("/api/mass/apply")
def mass_apply(data: dict = Body(...)):
    try:
        ids = [int(i) for i in data.get("ids") or []]
    except (TypeError, ValueError):
        raise HTTPException(400, "Bad note list.")
    return {**_mass_call(massupdate.apply, ids), "state": massupdate.view()}


@app.post("/api/mass/pick")
def mass_pick(data: dict = Body(...)):
    s = load_settings()
    try:
        return _mass_call(massupdate.pick, data.get("id"), data.get("term"), data.get("candidates"),
                          data.get("idx", 0), bool(s.get("mass_media_furigana")),
                          bool(data.get("searched")), s.get("mass_media_missing") or "", data.get("next"), data.get("fixed"),
                          bool(data.get("none")))
    except (TypeError, ValueError):
        raise HTTPException(400, "Bad sentence.")


@app.post("/api/mass/undo")
def mass_undo():
    return {**_mass_call(massupdate.undo), "state": massupdate.view()}
