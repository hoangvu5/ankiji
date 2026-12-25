# Ankiji - project notes for AI agents

An open-source (MIT) Windows app that turns study material (PDFs, photos, Word, PowerPoint, text) into Anki flashcards with an AI, sends them into Anki without duplicates, and adds anime example sentences from Nadeshiko. Started for Japanese kanji/vocab study (e.g. 3rd-grade kanji worksheets with vertical text and furigana); a Mandarin prompt and note type exist too. Users are often not technical. Contributor guide: CONTRIBUTING.md.

## Project rules (follow these)

- **Never use em dashes or en dashes** in UI text, messages, README or replies. Use "-", commas, colons or rewording.
- Windows only: Windows Python, PowerShell, Edge app window. Programs installed inside WSL are invisible to the app.
- Keep it simple to use: the default path should be the easiest one, and UI text short and plain.
- Plan first and ask questions when a request is ambiguous; otherwise just do it.
- When explaining things, be short and practical. If asked not to code, only explain.
- Conventional Commits, one branch and PR per change. Never commit settings.json, caches, keys or personal data.

## Maintainer's machine

- C: is low on space; the project lives on D: at `D:\VSCode\AI\anki-card-maker` (the GitHub repo may be renamed to ankiji).

## Run

- Double-click `start.bat` (creates `.venv`, installs `requirements.txt` once, then runs `run.py`).
- `run.py` starts uvicorn on **http://127.0.0.1:8770** (in a thread, app object imported directly) and opens an **app window**: Edge (or Chrome) with `--app=URL --user-data-dir=<data>/browser-profile`. Its own profile makes the window its own process; when it closes, the server stops. Already running = just open another window. No Edge/Chrome = normal browser and keep serving. `run.py --browser` = normal browser. Env `ANKIJI_PORT` overrides the port (used for testing the .exe while the user's own copy holds 8770).
- Windowed .exe has no console: `run.py` redirects stdout/stderr to `app-log.txt` and shows errors in a MessageBox. `llm.py` passes `CREATE_NO_WINDOW` to every subprocess so Codex/Claude don't flash consoles.

## Packaging (desktop app for a low-tech friend)

- `build.bat` -> PyInstaller **onedir**, `--windowed`, icon `assets/icon.ico`, static files added as `app/static`. Output `dist\Ankiji\Ankiji.exe` and `dist\Ankiji.zip` (~60 MB). It deletes settings.json, nadeshiko_cache.json, autotag_cache.json, massupdate_undo.json, app-log.txt and browser-profile from the dist folder so the user's key never ships, and copies README.md, LICENSE (as LICENSE.txt) and THIRD_PARTY_NOTICES.md in, because MIT and CC BY-SA need their notices shipped with copies.
- Dependencies are pinned exactly: app packages in `requirements.txt`, PyInstaller in `requirements-build.txt` (which includes the first; `build.bat` installs it). `.github/dependabot.yml` opens grouped PRs for minor/patch pip bumps weekly and Actions bumps monthly, with `build:` / `ci:` commit prefixes. `.github/workflows/dependabot-automerge.yml` merges Dependabot PRs whose update-type (from dependabot/fetch-metadata; for groups the biggest one) is minor or patch, then runs `gh workflow run release.yml`, because a merge made with GITHUB_TOKEN does not trigger the push workflow. Majors wait for a person; PRs are not built before merging, but the release build fails (and keeps the old release) if a bump breaks the build.
- GitHub (private repo): `.github/workflows/release.yml` runs `build.bat` on `windows-latest` (Python 3.14) on every push to main and replaces the release tagged `latest` with the new `Ankiji.zip`. `build.bat` checks `CI` (set by GitHub): uses plain `python` and a no-op instead of `pause` (NOT `rem`: it would comment out `exit /b 1)` and break parsing). `.gitattributes` forces CRLF for .bat files.
- `.gitignore` keeps out everything personal: settings.json (API keys, MAL username), nadeshiko_cache.json, browser-profile/, logs, .venv, build/, dist/, .claude/.
- Chose Edge app mode over pywebview: no extra deps (pythonnet on Python 3.14 was a risk), downloads (TSV) and clipboard just work.
- `app/paths.py`: `STATIC_DIR` (bundle, `sys._MEIPASS`) and `DATA_DIR` (next to the .exe, or the project root from source; falls back to `%LOCALAPPDATA%\Ankiji` if the folder isn't writable). All runtime files go through `paths.data()`.
- Tested: exe starts, serves fresh settings, closing the window ends the process. Not yet tested on another PC (SmartScreen / antivirus warnings expected, README covers them).
- Port 8765 is reserved for AnkiConnect, so never use it for the app.
- Reinstall deps after changing requirements: delete `.venv\installed.flag` and run `start.bat`.

## Files

```
start.bat            Windows launcher (finds py/python, venv, pip install, runs run.py)
run.py               uvicorn + open browser
requirements.txt     fastapi, uvicorn, python-multipart, pymupdf, python-docx, python-pptx, pillow, pillow-heif, openai, requests
settings.json        created at runtime; holds all saved choices AND the OpenAI API key. Never commit it (add to .gitignore).
app/server.py        FastAPI routes, settings load/save/reset, in-memory image store
app/extract.py       file -> text + images
app/llm.py           card generation via 3 providers, chunking, de-dupe
app/massupdate.py    Update cards tab (was Mass update): search, actions (tags, AI edit, find and replace, media), preview, apply, undo
app/autotag.py       tagging for Update cards: AI tags from the user's list, validation, cache
massupdate_undo.json created at runtime; old fields and tags of the last apply
autotag_cache.json   created at runtime; AI tags per note (note ID + modified time)
app/nadeshiko.py     MAL list reading, Nadeshiko search, cache, background job (Nadeshiko tab)
app/ratelimit.py     shared Nadeshiko request pacing (150 a minute), cancellable waits
app/wordmatch.py     does a sentence use the card's word with the card's reading (ranks Nadeshiko results)
tests/               unit tests for the sentence search and the "no sentence found" text (python -m unittest discover tests)
app/media.py         example sentences (video clip + JA/EN subs) from Nadeshiko for the Media field
app/paths.py         bundle vs data folders (source run and packaged .exe)
app/prompts.py       built-in card prompts (the user's Japanese one, and a Mandarin one for a Vietnamese HSK 1-2 learner)
app/notetypes.py     ready-made note types (Japanese Card Format, Mandarin Card Format): fields, templates, CSS, one-click create
app/static/_kanjicanvas.js  KanjiCanvas handwriting lib + patterns (MIT), copied from the user's Anki media folder
app/static/_ankiji_pitch.js  pitch accent lookup and drawing, with the Kanjium list (CC BY-SA 4.0) at the end
tools/update_pitch_data.py  rebuilds that list from Kanjium's accents.txt (run by hand)
app/similar.py       finds cards already in the deck in another spelling (Japanese)
tests/test_similar_cards.py  similar and duplicate spellings, and removing the tilde
tests/test_pitch_accent.py  accent lookup (needs Node) and adding marks to a note type
tools/add_kanji_patterns.js  adds the KanjiVG kanji the handwriting file lacks (Node, run by hand)
build.bat            builds the .exe and dist\Ankiji.zip
assets/icon.ico      app icon (made with Pillow)
nadeshiko_cache.json created at runtime; every anime already searched, plus the user's ticks
app/anki.py          AnkiConnect calls, duplicate check, direction logic, TSV export
app/static/index.html  the whole UI (vanilla HTML/CSS/JS, no build step)
README.md            user-facing guide
```

## How it works

1. **Extract** (`POST /api/extract`): PDFs via PyMuPDF. PDF mode `auto` uses page text if a page has >= 40 chars, otherwise renders the page to an image; `images` always renders; `text` text only. Photos are EXIF-rotated, shrunk to 2000 px long side, JPEG q85. Images are kept in a server-side dict (`IMAGES`, by uuid) and the UI gets thumbnails + ids. Scanned worksheets have no text layer, so they go to the AI as images (vision). This was a deliberate choice: OCR handles vertical Japanese + furigana badly.
2. **Generate** (`POST /api/generate`): text is chunked (12k chars) and images grouped (6 per call); each part is one AI call, run in a thread pool; results merged and de-duped by normalized first field.
   - **Cancel**: the page sends a `job_id`; while running, the Generate button becomes Cancel, which aborts the fetch and calls `POST /api/generate/cancel`. `llm.Job` kills CLI processes with `taskkill /T /F` (codex.cmd starts node, which starts the binary) and closes the OpenAI client; parts not started yet are skipped, and the route answers 409 "Cancelled.". Tested with a slow fake CLI: stopped in under 2 s, no child left.
   - The AI fills the **actual fields of the chosen Anki note type**. Fields are passed as `f0..fN` keys (safe JSON keys) with a mapping in the system prompt; a strict JSON schema is built per request.
   - The system prompt tells the AI the first field is the duplicate key and must be short and consistently formatted.
   - The user's card prompt decides content/format. Default prompt is a placeholder the user will replace.
3. **Review** in a table (editable cells, tags, include checkbox, status badge, optional HTML preview).
4. **Send**: AnkiConnect (default) or download a TSV import file.

## AI providers (dropdown "AI")

| value | what | notes |
|---|---|---|
| `openai` | OpenAI API, Chat Completions with `response_format: json_schema` (strict) and image `data:` URLs | key from settings or `OPENAI_API_KEY`. Default model `gpt-5.4-mini` (user wanted cheap but capable). Don't send `temperature` (reasoning models reject it). |
| `codex` | user's **ChatGPT subscription** via Codex CLI `codex exec` | `-i img` flags go FIRST (the flag can swallow later args), then `--skip-git-repo-check --sandbox read-only --output-schema schema.json -o out.json [-m model] -`, prompt via stdin (avoids Windows .cmd quoting problems). Strips OPENAI_API_KEY/CODEX_API_KEY from env so the ChatGPT login is used. If the model (from settings or `~/.codex/config.toml`) is rejected as not supported, retries once with the top listed model from `codex debug models`. |
| `claude` | user's **Claude subscription** via Claude Code `claude -p --input-format stream-json --output-format stream-json --verbose --max-turns 2` | one stream-json user message with base64 image blocks + text (system text is put inside the message, not as a CLI arg, for Windows quoting safety). Reads the `type: result` event; uses `structured_output` if present else parses JSON from the text. Strips ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN so the subscription login is used. |

Windows CLI detection (`_search_path` in llm.py): PATH is **re-read from the registry on every check** (HKCU + HKLM Environment) plus common install dirs (`%APPDATA%\npm`, `%USERPROFILE%\.local\bin`, Codex/WinGet dirs). Reason: tools installed after the app started were not detected. The UI has a "Check again" link. Codex check also runs `codex login status` and reports "installed but not signed in".

Install notes for the user (Windows):
- Codex: `irm https://chatgpt.com/codex/install.ps1 | iex` FAILS in old Windows PowerShell 5.1 ("property 'OSArchitecture' cannot be found"). Use `npm install -g @openai/codex` (needs Node.js) or run the installer in PowerShell 7 (`winget install Microsoft.PowerShell`). Then `codex login` -> Sign in with ChatGPT. As of the last session, Codex was still being installed on Windows (earlier it was only installed in WSL, which the app can't see).
- Claude Code: `irm https://claude.ai/install.ps1 | iex`, then run `claude` once to log in (Git for Windows is optional since 2026).

## Anki

- Uses the **AnkiConnect** add-on (code `2055492159`) at `http://127.0.0.1:8765`, API version 6. Calls are made from the Python backend (no CORS issues).
- On load and on "Recheck" the UI fetches `deckNames`, `modelNames`; on note type change it fetches `modelFieldNames` and `modelTemplates` (number of cards per note).
- **Deck picker is a `<select>`** of all decks plus "+ New deck..." (shows a text input). It used to be an input+datalist, which hid other decks because the browser filters suggestions by the typed value. New decks are created with `createDeck` on send.
- **Duplicates**: Anki compares the **first field** within the same note type. Check uses `canAddNotesWithErrorDetail` (fallback `canAddNotes`); add uses `addNote` one by one with `allowDuplicate: false` and `duplicateScope` = deck (with `duplicateScopeOptions.deckName`) or collection (user choice). Within-batch repeats are flagged too. Duplicates are unticked automatically and re-checked whenever deck / note type / direction / scope changes and after sending.
- **Similar cards** (`app/similar.py`, Japanese only): Anki's check needs the first field to be exactly equal, so `anki.check` also compares every new card with the deck's fronts by word and reading (about 2 s for 3,000 notes). Same word and reading in another format (転勤 (てんきん), やはり / やはり（やはり）, a tilde) = `duplicate`. Same sound and a matching spelling (点く / つく, お皿 / 皿, 焼肉 / 焼き肉, 勉強する / 勉強) = `similar` with `match`: unticked once, and a tick the user puts back is kept. 計る / 測る and 角 with two readings stay separate. A single kana is never similar to anything. The AI never sees the deck: the check is local, so deck size doesn't matter.
- Generation removes tildes from the first field of Japanese cards (`similar.clean_front`).
- **Card direction** (important, the user asked what it means): which cards Anki creates is decided by the note type's templates, not by the app.
  - `forward` "Use the note type's own cards" = default and recommended. The user's own custom note type already has 2 templates (both directions), so this gives both cards.
  - `backward` "Swap the first two fields" = swaps field 1 and 2 on send.
  - `both` "Add reverse cards (Basic only)" = sends "Basic" notes as "Basic (and reversed card)". Disabled in the UI when the selected note type has 2+ templates.
- Without AnkiConnect, the user types the note type name and its field names (comma-separated), and gets a TSV with headers `#separator:tab`, `#html:true`, `#notetype:`, `#deck:`, `#tags column:N`. Tell them to set **Existing notes = Preserve** in File > Import.

## Settings (settings.json)

- Everything autosaves (debounced) and reloads next session: provider, delivery, deck, note type, manual fields, direction, duplicate scope, PDF mode, card prompts (`prompts` + `active_prompt`, saved as you type), theme, model names, OpenAI key. "Extra instructions for this batch" is intentionally NOT saved.
- API keys (OpenAI, Nadeshiko) are never sent back to the browser; only `*_key_hint` (last 4 chars) tells the page one is saved. A saved key shows as dots: the field holds the stand-in `KEY_MASK`, and sending that (or blank) back means keep the saved key.
- **Reset settings** button opens a `<dialog>` with groups (`RESET_GROUPS` in server.py): `anki`, `ai`, `prompt`, `key`, `display`. `POST /api/settings/reset {groups:[...]}` restores DEFAULTS for those keys.

## UI

- Single page, sections: 1 Material, 2 Prompt, 3 Destination, 4 Generation, 5 Review, then send. The "setup guide for this AI" link under the AI dropdown only shows when the provider check fails. AI settings in a slide-out drawer.
- **Theme**: System (default, follows Windows) / Light / Dark, via CSS variables on `:root`, dark under `prefers-color-scheme` guarded by `:root:not([data-theme="light"])` and under `:root[data-theme="dark"]`. Saved in settings and cached in localStorage (applied in `<head>` to avoid a flash).
- Paste a screenshot anywhere (Ctrl+V) to add it as material.
- `GET /` sends `Cache-Control: no-cache`: without it Edge kept showing the old page after an update (heuristic caching from Last-Modified). The ETag keeps the check cheap.
- Generating again asks whether to append to or replace the cards in the review list.

## Nadeshiko tab

- Reads Watching (status 1) and Completed (status 2) from MAL's public `myanimelist.net/animelist/{user}/load.json`, paged by `offset` until an empty page. No MAL key. A private or missing list returns 400.
- Nadeshiko: `POST https://api.nadeshiko.co/v1/search/media` `{query, take}` with a Bearer key. Limits: 150 requests a minute, 5,000 a month, which is why the cache exists.
- **Rate limit** (`app/ratelimit.py`): every Nadeshiko request in the app (anime lookup, Fill media, Update cards media) takes a slot first, at most 140 in any 60 s, shared across threads. A 429 pauses everyone for `Retry-After` (else 20 s) and retries (6 tries); a 429 mentioning quota or month is the monthly limit and fails at once. `acquire(check)` sleeps in 0.25 s steps and calls `check()` so Cancel/Stop end a wait at once. `ratelimit.waiting()` (seconds, 0 when nobody waits) shows as "Waiting for Nadeshiko's limit" in `GET /api/media/status` (`wait`) and the Update cards state (`wait`).
- Each update: fetch MAL, drop cached anime no longer listed, then search only entries with `searched: false`. A failed or empty MAL read changes nothing. Errors and 5xx leave an entry unsearched for retry; "not on Nadeshiko" is cached (per-row "Search again" overrides).
- Runs in a background thread; the page polls `GET /api/nadeshiko/state`. The cache is saved after each anime.
- **Not yet verified with a real Nadeshiko key.** Result fields (`media[].publicId`, `nameRomaji`, `nameEn`, `nameJa`) come from the user's original HTML tool. The MAL side was tested against the real site.

## Media from Nadeshiko ("Fill media" above the review table)

- `POST https://api.nadeshiko.co/v1/search` with `query {search, exactMatch}`, `filters {category, contentRating [SAFE, SUGGESTIVE], languages: [] (match Japanese only, otherwise "xyz" matched English subs), media.include}`, `include: ["media"]`, `take 50` (the most allowed, same cost as 10), `cursor` for the next page (`pagination {hasMore, cursor}`). Segment has `textJa.content/highlight` (highlight uses `<em>` and can contain other spans: strip all tags, keep em as `<b>`), `textEn.content/isMachineTranslated`, `urls.imageUrl/audioUrl` (public CDN `cdn.nadeshiko.co`, webp + mp3, no auth). Full spec is embedded in nadeshiko.co/docs/api (redoc `__redoc_definition`).
- Steps: exact search in "my anime" (ticked rows in the Nadeshiko tab, max 100 include ids) if ANIME is a chosen kind; then, if fallback is on (or no anime ticked), everything with `preferMedia` = my ids; stop at 3 sentences with the plain word. If nothing usable, repeat with `exactMatch: false` (other forms). Still under 3 and the card has a reading: search the reading in kana, which finds the word in kana and skips other readings of the kanji. Human subtitles and short lines first within each rank.
- **Reading-aware ranking** (`wordmatch.match`, from `textJa.tokens`: `s` surface, `d` dictionary form, `r` katakana reading, `f` ruby, `posLabel`), best first: `word` (also conjugated or another spelling, 踏み台 for 踏台), `name` (tagged Proper noun), `part` (of a longer word), `kana` / `kanji` (written the other way), `reading` (same kanji, read differently: 高校生 for 生（なま）) and `loose`. Lines without the word are dropped. `reading` is kept last, not dropped, because Nadeshiko's readings can be wrong (市場 as しじょう when いちば is said). Each candidate carries `match` and `shown`; the picker says "Other reading", "Part of a longer word" or "Written in kana here", and both tabs count "Other reading" in their summary. A sentence Update cards reuses is judged too.
- The word and its readings come from a chosen field via `wordmatch.parse` (`生（なま）`, `生[なま]`, `食[た]べる`, several readings `角（かど、つの）`; strips HTML, takes the first of a list). No reading on the card: no reading check. The picker's search box shows and accepts `生（なま）` (`parse_typed`), so `term` in the API is that label.
- **Fix subtitle** (button in the picker, both tabs): `wordmatch.fix` rewrites whole uses of the card's word to the card's kanji and reading (`など` -> `等[など]`, `市場[しじょう]` -> `市場[いちば]`, `ほった` -> `掘[ほ]った`); longer words (高校生) are left alone. Each candidate carries `fix {ja_html, ja_furi, ja_ruby, label, text_changed}` or null, and `fixed` (the user's choice) decides which line `field_html` / `mediaHtml` use. Never automatic: the app can't hear the clip. With furigana off, only kana -> kanji is offered. Update cards sends `fixed` through `/api/mass/pick`, and a reused sentence whose field already has the fix starts as fixed (`media.has_fix`), so a new preview doesn't undo it.
- **More sentences**: a first search returns at most 20 (`FIRST`) plus `next` (searches that can go on: `{s: scope, x: exact, k: kana, c: cursor}`). The page sends `next` and the IDs it has (`seen`) back to `/api/media/find`; up to 3 requests per click, stopping at the first usable new sentence. Update cards keeps `next` in the row's `media` and passes it through `/api/mass/pick`.
- Checked against the real API (2026-12-15). Limits: the meaning is not checked (もよう "pattern" or "it seems"), and a wrong Nadeshiko reading can rank a sentence too high or too low.
- Field value: `[sound:<clip_name>]<br>JA<br>EN`, where `media.clip_name` = `nadeshiko_<segId lowercased>_<3 hex: which letters were capitals>.mp4` (Anki on Windows saved mixed-case names in lowercase, so cards pointed at names the iPhone could not find; `media.sentence_id` reads the ID back). Clips are stored with `media.store`, and the cards use the name `storeMediaFile` returns. One clip from `urls.videoUrl` (picture and sound together, about 60-80 KB; every category has one). `[sound:]` is how Anki attaches video: AnkiMobile plays it on the card, desktop Anki in its own player. The review table previews it with `<video>` (poster = `imageUrl`). Old notes with `.webp` + `.mp3` still match `FILE_RE`. The browser keeps the candidates per card (Previous and Next sentence cycle without a new request). On send the page passes `media_files {filename: cdn url}`; `anki.add` stores only files used by the notes via `storeMediaFile {filename, url}` (only cdn.nadeshiko.co URLs). TSV export has no media.
- Furigana option (`media_furigana`, default off, reset group `media`, "Add furigana to the Japanese line" under Options): the JA line is built from `textJa.tokens` (`b`/`e` offsets, `f` = ruby pieces `{t, r}`) in Anki's format (` 食[た]べました`, ASCII brackets, space before each reading piece; search highlight kept as `<b>`). Candidates carry `ja_furi` (field) and `ja_ruby` (`<ruby>` preview), both None when a line has no tokens, which falls back to the plain line. Used by Fill media and by the Update cards media action (its own `mass_media_furigana`). The Japanese note type shows `{{furigana:Media}}` (Anki leaves `[sound:]` alone) and a tap on the box toggles `.hide-furi rt { visibility: hidden }`. Not yet checked against real Nadeshiko tokens.
- **Placeholder when nothing is found** (`media_missing`, default "" = leave empty, reset group `media`; Update cards has its own `mass_media_missing`, group `mass`; max 200 chars, HTML-escaped by `media.missing_html`): only when the search found nothing and had no error (not after Remove). In Create cards `applyMedia` writes it and changing the text rewrites cards already searched. In Update cards `_media_pick` makes such a row a change to the placeholder; a field holding only the placeholder (`media.is_missing`) is skipped next time, even with Replace, unless `mass_media_retry` ("Search again for notes that already say this", default off) is on. The picker's `Set "<text>"` button puts the placeholder in when sentences were found but none fits (`media.none`, `none` in `/api/mass/pick`); it only shows when the text is set. The ready-made Japanese note type shows the text instead of Get clip.
- Fill media runs 3 page workers; while running the button is **Stop**. Each `/api/media/find` carries the run id; `POST /api/media/stop {run}` makes that run's waiting searches answer 409, those cards keep what they had, and cards already found stay filled.
- Generate passes `media_field`; the server tells the AI to leave it empty and blanks it afterwards.
- Settings: `media_field` (default "Media"), `media_search_field` ("" = first), `media_categories` (["ANIME"]), `media_fallback` (true). Reset group `media`.
- Tested with the real key: 練習, 食べた, 走る found in the user's anime; nonsense words return nothing. Send path tested with a fake AnkiConnect only (real Anki was open, not written to).

## Update cards tab (`app/massupdate.py`, tagging in `app/autotag.py`)

Shown as "Update cards"; code and settings still say mass (`massTab`, `mass_*`).

Changes many notes already in Anki at once. Flow: decks, which notes (Anki search), one action, preview, apply ticked rows, undo.

- **Which notes**: `full_query` = `(deck:"A" OR deck:"B") (search)` (subdecks included; `\ " * _` escaped in deck names). Blank search = every note in the decks. `POST /api/mass/find` returns count, 5 sample fronts, the field names (from the first 300 notes) and `notes [{id, front, back}]` (first 1000). Under the search, "Choose notes" lists them with checkboxes, all ticked; unticked IDs (`state.mass.skip`, kept across re-finds while still listed) go to `POST /api/mass/start` as `skip` and are left out of the preview. Notes past the first 1000 are always included. Anki's own error is shown for bad syntax. The page re-runs find on deck or search changes (debounced).
- **Only N notes** (Anki search has no "top N"): `mass_limit` (0 = all) and `mass_order` (`oldest` / `newest` by note ID = time added, or `random` seeded by the full query so Find and the preview keep the same notes). `limit_ids` cuts the list before `skip` is applied; find and start both take `limit`, `order`. Find returns `count` (kept) and `total` (matched). Reset group `mass`.
- **Write search with AI** (`POST /api/mass/write-search {provider, decks, text}`): `llm.ask` with an Anki search cheat sheet plus the note types, fields and one sample value per field of the chosen decks; returns `{query, explain, count}`. Any `deck:` it writes is stripped (the app adds the decks). A query Anki rejects is sent back to the AI once with the error.
- **Actions** (`mass_action`), one background job with polling (`GET /api/mass/state`), Cancel via `llm.Job`:
  - `tag`: the old Auto-tag. `autotag_tags` (cleaned: spaces -> `_`, case-insensitive unique), `autotag_min`/`autotag_max` (0 <= min <= max, 1 <= max <= tags), `autotag_mode` (`add` / `overwrite` / `skip`), `autotag_prompt` (max 4000, after the rules, which still win). 30 notes per call, schema enum (skipped above 500 tags), `check_answer`, bad notes retried twice with the reason. Cache `autotag_cache.json` `{notes: {id: {ver, sig, tags}}}`, `ver` = notesInfo `mod` (content hash if missing), `sig` = tags + min + max + prompt. Saved after every batch.
  - `edit`: `edit_fields` (the AI may change only these) and `edit_prompt`. The AI gets every field of the note (raw HTML), 10 notes per call, keys `f0..fN` like card generation, told to keep everything else character for character. Missing notes retried twice. Notes with a field over 4000 chars are not sent. Whitespace-only changes count as unchanged.
  - `replace`: `replace_find`, `replace_with`, `replace_regex` (`$1` is turned into `\g<1>`), `replace_case`, `replace_fields` (none = all). Works on field HTML, no AI.
  - `media`: target field (`media_field`) and word field (`media_search_field`), shared with Create cards; kinds, fallback and furigana are its own (`mass_media_categories`, `mass_media_fallback`, `mass_media_furigana`), separate from Create cards; an old settings file copies the Create cards values over once. Empty fields get a clip; with `media_replace`, filled fields too: a `nadeshiko_<id>.(webp|mp3|mp4)` name is looked up with `GET /v1/media/segments/{id}` (same sentence, as mp4; 404 = gone), otherwise a new search. Value from `media.field_html` (same format as Fill media). Each media row keeps `media {field, term, candidates, idx, same, searched, error}` and the After column shows the same clip picker as Fill media (`clipPicker` / `wireClipPicker` in index.html: Previous, Next sentence, Remove, search box). A pick or a row search goes through `POST /api/mass/pick {id, term, candidates, idx, searched}`, which checks each candidate (cdn.nadeshiko.co video, clip name matching `FILE_RE`) and rebuilds the row server-side, so a failed row can become a change. A value the field already has gives a `same` row (nothing to apply, not ticked), kept in the preview so another sentence can be picked; "Show N notes already fine" hides them and starts off above 50. A row that reused its old sentence has one candidate; "Other sentences" searches its word only when clicked (saves Nadeshiko requests) and keeps the old sentence first.
- **Rows**: `{id, ver, front, back, status (change / failed / applied, or same), fields: {name: [before, after]}, tags: [before, after], added, removed, files, note, reason}`. The page shows a before/after diff (changed middle marked, never splitting an HTML tag).
- **Apply** (`POST /api/mass/apply {ids}`): re-reads the notes and skips any whose `mod` changed since the preview. Stores clips first (`storeMediaFile`, cdn.nadeshiko.co only), then `multi` with `updateNoteFields` and/or `addTags` (Add) / `updateNoteTags`. For `tag` and `media` the tag cache gets the new `mod`. The page warns to close Anki's Browse window (a note open there can keep its old text).
- **Undo** (`POST /api/mass/undo`): `massupdate_undo.json` `{run, action, time, notes: [{id, ver (after apply), fields (old values of changed fields), tags (old, or null)}]}`. Applying more rows of the same preview adds to it; a new preview's apply replaces it. Undo skips notes edited after the apply, restores the rest and clears the file. Added clip files stay in Anki's media folder (Tools > Check Media removes unused ones).
- Settings reset group `mass` covers all of the above except the shared target and word fields.
- Tested with a fake AnkiConnect (with a small search), fake AI and fake Nadeshiko (scratch harness), plus the real segment endpoint once. Not yet tried against the real Anki (`updateNoteFields`, `multi`, `findNotes` with the AI's queries) or real AI providers.

## Named prompts

- Settings `prompts: [{name, text}]` + `active_prompt`; defaults ("Japanese", "Mandarin") come from `app/prompts.py`. Reset group `prompt` restores the two built-ins. (Migrations from the old single `default_prompt` and the long prompt names were removed once the only old settings file had been converted.)
- Section 2 has a dropdown plus New (copy of current) / Rename / Delete (uses `prompt()` / `confirm()`). Generation uses the textarea, which shows the active prompt.

## Ready-made note types

- `notetypes.py` holds the user's Japanese templates (pasted by the user) with ONE change: "Get clip" calls the shareable Shortcut "Ankiji Nadeshiko" instead of the user's personal "Nadeshiko Clip"; "Browse" links to nadeshiko.co.
- Handwriting kanji: `_kanjicanvas.js` (5.5 MB) has 6,441 patterns, all of JIS level 1 and 2. The first 2,213 (`KanjiCanvas.commonKanji`) are the original KanjiCanvas set; the rest come from KanjiVG via `tools/add_kanji_patterns.js`. The card compares a common kanji with the common ones only, because the rare lookalikes lowered recognition (top 5 from 97% to 94% on distorted test writing). A kanji without a pattern is written but not graded: Done shows it in gray behind the writing, and it is left out of "You wrote". Kana, digits and Latin letters are filled in, never written. The repeat mark (as in 人々) is written.
- Mandarin: same Card 1; Card 2 is meaning -> recall (no handwriting: KanjiCanvas only has Japanese kanji); no Nadeshiko link (Japanese only). CSS adds Chinese fonts.
- `POST /api/anki/create-notetype {kind}` -> `createModel` (skips if the name exists) and, for Japanese, `storeMediaFile _kanjicanvas.js`. `GET /api/notetypes` feeds the guide's copy boxes; `GET /api/notetypes/handwriting` downloads the JS for manual setup.
- Tested with a fake AnkiConnect only (did not create models in the user's real Anki).

## Pitch accent

- Must be accurate (the user's requirement): only dictionary accents, never a guess. A voice that picks its own accent (Edge, OpenAI) was rejected for the same reason. Audio is not built; the idea is Google Cloud TTS, which takes the accent in SSML (`yomigana`, `^` and `!`), untested.
- The card looks the word up itself in `_ankiji_pitch.js` (3.5 MB, in Anki's media folder), so no field is needed and old cards get the marks too. `notetypes.PITCH_TEMPLATE` loads it on the answer side only and draws over `.hw-reading`, or in its own line if the template has none.
- Lookup is word + reading (`角（かど）` 1, `角（つの）` 2). A kanji word without a reading shows nothing. A kana-only word that isn't listed is used only if every listed word with that sound has the same accent. A single kana never gets marks (the particle し is not the listed noun). All accents of a word are shown (表紙 3 / 0); part-of-speech tags in the list are dropped.
- `POST /api/anki/pitch {model, on}` -> `notetypes.set_pitch` adds, updates or removes the block between `PITCH_START` and `PITCH_END` on every back template (`updateModelTemplates`), using the note type's first field. Changing the block: click Add again.

## Setup guide tab

Step-by-step for low-tech users: AnkiWeb account + phone sync, Anki + AnkiConnect, note type (one-click or by hand with template copy boxes, and a note that an AI can customize templates), OpenAI API, ChatGPT (Node.js + `npm install -g @openai/codex` in **Command Prompt**, avoiding PowerShell's npm.ps1 execution-policy block), Claude (`irm https://claude.ai/install.ps1 | iex`, no Git needed), Nadeshiko. Copy buttons on commands. Section 4 shows "<AI> setup guide" next to Check again when the AI is not ready, which jumps to the selected provider's section.

## API routes

`GET /` page · `GET/POST /api/settings` · `POST /api/settings/reset` · `GET /api/provider/check?provider=` · `POST /api/extract` (multipart: files, pasted, pdf_mode) · `POST /api/generate` · `GET /api/anki/status` · `GET /api/anki/fields?model=` · `POST /api/anki/check` · `POST /api/anki/add` · `POST /api/export/tsv` · `GET /api/nadeshiko/state` · `POST /api/nadeshiko/sync` · `POST /api/nadeshiko/search-again` · `POST /api/nadeshiko/use` · `POST /api/media/find {text, clean, categories, fallback, run, next, seen}` · `POST /api/media/stop {run}` · `GET /api/media/status` · `GET /api/notetypes` · `GET /api/notetypes/handwriting` · `POST /api/anki/create-notetype` · `GET /api/notetypes/pitch` · `POST /api/anki/pitch {model, on}` · `POST /api/mass/write-search {provider, decks, text}` · `POST /api/mass/find {decks, search, limit, order}` · `POST /api/mass/start {action, provider, decks, search, options, skip, limit, order}` · `GET /api/mass/state` · `POST /api/mass/cancel` · `POST /api/mass/pick {id, term, candidates, idx, searched, next, fixed, none}` · `POST /api/mass/apply {ids}` · `POST /api/mass/undo`

## Testing approach used so far

- A fake AnkiConnect server (simple `http.server` on 8765 implementing version, deckNames, modelNames, modelFieldNames, modelTemplates, canAddNotesWithErrorDetail, createDeck, addNote) and fake `codex` / `claude` scripts on PATH, then Playwright driving the UI end to end (light + dark, persistence, reset, new deck, duplicates).
- **Not yet verified against the real services**: real OpenAI API call, real `codex exec` (esp. `-o`/`--output-schema` behaviour and `login status` output), real `claude -p` stream-json with images, and the user's real Anki/custom note type. If something fails, check these first.

## Ideas not built yet

- Progress per part during long generations (currently one request with an elapsed-time spinner).
- Sending existing deck fronts to the AI so it avoids generating cards that already exist.
- Auto-fill media right after generating (now it's a click).

## iPhone clips (Shortcut "Ankiji Nadeshiko")

- The Japanese note type's back shows "Get clip" (runs `shortcuts://run-shortcut?name=Ankiji Nadeshiko&input=text&text=<word>`; the user's own note type still calls their original "Nadeshiko Clip") and "Browse" when Media is empty. The Mandarin one has neither (Nadeshiko is Japanese only).
- The user's Shortcut (read from its iCloud link, never stored): Text = search JSON with the anime `include` list typed in, POST /v1/search take 1 with `Authorization: Bearer <key>` in the headers of 2 "Get contents of URL" actions; if no segment, same search without the filter; if still none, notify "No clip on Nadeshiko" and open `anki://`. Otherwise download `urls.videoUrl` as `<word>.mp4` to Files (On My iPhone), copy "\nJA\nEN" (tags stripped) to the clipboard, open `anki://`. The user attaches the video and pastes the subtitles in AnkiMobile.
- Sharing: the shared copy "Ankiji Nadeshiko" (`CLIP_SHORTCUT_LINK` in index.html, https://www.icloud.com/shortcuts/d20bacb214db4ce9b3b19e48302ebed1) starts with two Text actions, "API key" and "Anime JSON", holding placeholders; both requests use them as chips. No Import Questions (the user could not add them), so the guide says to replace the two boxes. Checked on 2026-11-11: no API key, no anime IDs inside. iCloud links are snapshots: re-share after edits. Check a link without a phone: `GET https://www.icloud.com/shortcuts/api/records/<id>` gives `fields.shortcut.value.downloadURL`, an unsigned binary plist (plistlib); search the parsed values, because non-ASCII strings are UTF-16 in the file.
