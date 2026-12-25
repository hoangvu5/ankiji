# Third-party notices

Ankiji is MIT-licensed (see [LICENSE](LICENSE)). The files below are bundled with it under their own terms, not under Ankiji's license.

## app/static/_kanjicanvas.js

Used by the handwriting card of the Japanese note type. It bundles two things:

- **KanjiCanvas** (the recognition code), https://github.com/asdfjkl/kanjicanvas
  Copyright (c) 2019-2024 Dominik Klein. Copyright (c) 2020 Seth Clydesdale.
  Licensed under the MIT License (same text as Ankiji's [LICENSE](LICENSE), with these copyright holders).

- **Reference stroke patterns** generated from **KanjiVG**, https://kanjivg.tagaini.net
  Copyright (c) 2009-2026 Ulrich Apel.
  Licensed under Creative Commons Attribution-Share Alike 3.0, https://creativecommons.org/licenses/by-sa/3.0/
  Changes: strokes are sampled to points and normalized. Kanji beyond the first 2,213 were added from release r20260714 with `tools/add_kanji_patterns.js`.
  If you share a changed version of these patterns, it must use the same license.

## app/static/_ankiji_pitch.js

Draws the pitch accent marks on Japanese cards. The code is Ankiji's own (MIT). The word list at the end is not:

- **Kanjium** pitch accent list, https://github.com/mifunetoshiro/kanjium
  By Uros O. Licensed under Creative Commons Attribution-ShareAlike 4.0, https://creativecommons.org/licenses/by-sa/4.0/
  Changes: taken from `accents.txt` (commit 9ebca45) with `tools/update_pitch_data.py`. Readings are in hiragana, part-of-speech tags, repeated entries and one impossible accent were removed.
  If you share a changed version of this list, it must use the same license.

## Services Ankiji talks to

These are not bundled, Ankiji only calls them. Their own terms apply to your account:
AnkiConnect (Anki add-on 2055492159), OpenAI, Codex CLI, Claude Code, Nadeshiko (nadeshiko.co) and MyAnimeList.
