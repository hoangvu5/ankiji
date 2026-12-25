# Progress

## 2026-12-25: Spot cards the deck already has in another spelling

The duplicate check now also catches the same word in another format, and marks look-alikes such as
点く / つく or お皿 / 皿 as "Similar", unticked but up to the user. Tildes are removed from generated
Japanese fronts. Single-kana words no longer get pitch marks. Verified with unit tests and in a
browser against a real deck of 2,953 notes.

## 2026-12-25: Pitch accent marks on Japanese cards

The answer side draws the pitch accent over the reading, looked up in Kanjium's list (124,134 entries)
by word and reading. Words not in the list say so. The ready-made Japanese note type has it; the Setup
guide adds it to, or removes it from, any other note type without touching notes. Verified with unit
tests, and in a browser with the real card templates and a fake AnkiConnect. Not verified yet: the
real Anki and AnkiMobile. Not built: audio.

## 2026-12-13: Many more kanji on the handwriting card

The handwriting file knew 2,213 kanji; it now has 6,441 from KanjiVG, still offline, including all of
JIS level 1 and 2. A kanji it still doesn't know can be written without grading. Kana stay filled in.
Verified in a browser with the real card and simulated writing (common, added, unknown, kana). Not
verified yet: real finger writing and AnkiMobile.

## 2026-12-07: Always load the newest page

After an update the app window kept showing the old page (Edge cached it). The page is now sent with
`Cache-Control: no-cache`, so the browser checks for a newer one every time. Verified with a test client.

## 2026-12-06: Placeholder when no media is found

Both media options (Create cards Fill media, Update cards Attach media clip) take an optional text such
as "Media not found" that goes in the field when Nadeshiko has no sentence. Update cards searches
notes holding it again next time. Verified with fake AnkiConnect and fake Nadeshiko, API and browser.
Not verified yet: applying to the real Anki.

## 2026-12-06: Wait for Nadeshiko's per-minute limit

All Nadeshiko requests share a limiter (140 a minute) and wait out a 429 instead of failing, so big
jobs slow down rather than stop halfway. Cancel in Update cards and the new Stop in Fill media end a
wait at once (was up to 18 s) and keep what was found. Verified with a fake Nadeshiko (lower limits,
429s) and fake AnkiConnect, API and browser. Not verified yet: real Nadeshiko 429 responses.

## 2026-12-06: Only N notes in Update cards

Under the Anki search, "Only [N] notes" with oldest added first, newest added first or random keeps
just that many of the matches (Anki search can't). Random picks the same notes for the same search.
Verified with a fake AnkiConnect: API (find, settings, preview with unticked notes) and browser. Not
verified yet: with the real Anki.

## 2026-12-04: Untick notes under the Update cards search

"Choose notes" under the Anki search lists the matching notes (first 1000) with checkboxes. Unticked
notes are left out of the preview. Verified with a fake AnkiConnect in the browser. Not verified yet:
with the real Anki.

## 2026-12-04: Pick the clip in Update cards

Attach media clip previews now use the same clip picker as Create cards (one shared
`clipPicker` in index.html): Next sentence, Remove and a search box per row, plus "Other
sentences" for rows that reused their old sentence. Rows with no sentence can be searched again
and become changes. Verified with a fake AnkiConnect and fake Nadeshiko, API and browser, both
tabs. Not verified yet: with the real Nadeshiko API and real Anki.

## 2026-12-04: Codex with a retired model

Codex failed when `~/.codex/config.toml` named a model OpenAI no longer offers the ChatGPT login
(`gpt-6.2-astra`). On a "model not supported" error the app now retries once with the top listed
model from `codex debug models`. Verified with a real `codex exec` call (fell back to
`gpt-6.1-terra`).

## 2026-11-19: Auto-tag page

Done (plans/auto-tag.md): generic `llm.ask`, Auto-tag tab, validation and retries, cache by
note ID + modified time, preview and apply. Verified with a fake AnkiConnect and a fake AI.

Not verified yet: against the real Anki (`multi`, `addTags`, `updateNoteTags`, `notesInfo.mod`)
and real AI providers for tagging.

## 2026-11-19: Nadeshiko media as one video clip

Fill media now puts one `.mp4` (`urls.videoUrl`, picture and sound together) in the Media field as
`[sound:nadeshiko_<id>.mp4]`, instead of a `.webp` image plus an `.mp3`. The review table previews
the clip. Verified with the real Nadeshiko API and a fake AnkiConnect (only the used `.mp4` is
stored). Not verified yet: playback in the user's real Anki desktop and AnkiMobile.

## 2026-11-19: Mass update page

Done (plans/mass-update.md): the Auto-tag tab became Mass update. Decks plus an Anki search the AI
can write, then one action (add tags, edit with AI, find and replace, attach media clip), preview
with before/after, apply, and undo of the last apply. Verified with a fake AnkiConnect, fake AI and
fake Nadeshiko, and in the browser (light and dark).

Not verified yet: against the real Anki (`updateNoteFields`, `findNotes` with AI-written searches)
and real AI providers for search writing and editing.

## 2026-11-19: Clips missing on the iPhone

Anki saved the mixed-case clip names (`nadeshiko_14nq3br9-eY2.mp4`) in lowercase, so the cards
pointed at names that exist only on case-insensitive Windows: Check Media showed 90 missing and 90
unused. Clip names are now lowercase (with the capitals encoded so the sentence ID can be read
back), and cards use the name Anki returns. The existing notes need a one-time repair.

## 2026-11-20: Update cards tab

Mass update is now called Update cards. Its media action has its own kinds of media, "use other
titles" and furigana choices instead of sharing the ones under Options in Create cards (an old
settings file copies those over once). Verified with a scratch test (settings carry-over, the action
uses its own values) and in the browser (saves separately, Create cards unchanged).

## 2026-12-15: Reading-aware sentence search

Sentences that read the word the way the card does now come first, with 50 results per request, a
search by reading, and a "More sentences" button in both tabs (`app/wordmatch.py`, `media.find`).
A sentence with another reading is kept last and marked "Other reading". Verified with unit tests,
real Nadeshiko searches for 30 problem words, and in the browser against the real Anki (preview
only, nothing applied).

A "Fix subtitle" button writes the card's word into the subtitle with the card's kanji and reading
(など becomes 等[など]), and can be undone. A later preview keeps fixes already on a card.

When no sentence fits, a button puts the "no sentence found" text in the field. Update cards now
skips notes that already hold that text, unless "Search again for notes that already say this" is on.

With Replace on, notes whose sentence comes back unchanged now stay in the preview, so another
sentence can be picked for them. They used to be dropped as "already fine".

Known limits: meaning is not checked, and some words have no sentence on Nadeshiko (多雨, 回心).
