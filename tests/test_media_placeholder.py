"""The "no sentence found" text in Update cards: who is searched again, and setting it by hand."""
import unittest
from unittest import mock

from app import massupdate, media

TEXT = "Media not found"


def note(i, value):
    return {"id": i, "ver": 1, "tags": [], "front": f"語{i}", "back": "", "fields": {"Front": f"語{i}", "Media": value}}


def sentence(i):
    return {"id": f"s{i}", "ja": "語", "ja_html": "語", "ja_furi": None, "ja_ruby": None, "en": "", "en_machine": False,
            "image": "", "video": media.CDN + "x", "video_file": media.clip_name("AbCdEfGhIjK" + str(i)), "source": "",
            "category": "", "mine": False, "match": "word", "shown": "", "fix": None, "fixed": False}


class Placeholder(unittest.TestCase):
    def preview(self, notes, found=(), replace=False, **settings):
        searched = []

        def find(key, term, *a, **k):
            searched.append(term)
            return {"candidates": list(found), "where": "none", "next": []}
        s = {"nadeshiko_api_key": "k", "mass_media_missing": TEXT, **settings}
        with mock.patch.object(media, "find", find), mock.patch.object(massupdate.nadeshiko, "my_ids", lambda: []):
            rows, extra = massupdate._do_media(notes, {"field": "Media", "word_field": "Front", "replace": replace}, s,
                                               massupdate.llm.Job())
        return rows, extra, searched

    def test_marked_notes_are_not_searched_again(self):
        for replace in (False, True):
            _, extra, searched = self.preview([note(1, TEXT), note(2, "")], replace=replace)
            self.assertEqual(searched, ["語2"])
            self.assertEqual(extra["marked"], 1)

    def test_unless_asked(self):
        _, extra, searched = self.preview([note(1, f"<div>{TEXT}</div>"), note(2, "[sound:a.mp4]")], mass_media_retry=True)
        self.assertEqual(searched, ["語1"])
        self.assertEqual((extra["marked"], extra["had_media"]), (0, 1))

    def test_set_by_hand_and_taken_back(self):
        rows, _, _ = self.preview([note(1, "")], found=[sentence(1)])
        job = {**massupdate.JOB, "running": False, "action": "media", "rows": rows}
        with mock.patch.object(massupdate, "JOB", job):
            row = massupdate.pick(1, "語1", [sentence(1)], -1, False, missing=TEXT, none=True)
            self.assertEqual((row["status"], row["fields"]["Media"][1], row["files"]), ("change", TEXT, {}))
            row = massupdate.pick(1, "語1", [sentence(1)], 0, False, missing=TEXT)
            self.assertIn("[sound:", row["fields"]["Media"][1])
            row = massupdate.pick(1, "語1", [sentence(1)], -1, False, missing=TEXT)
            self.assertEqual(row["status"], "failed")       # Remove still leaves the note as it was

    def test_nothing_to_set_without_a_text(self):
        rows, _, _ = self.preview([note(1, "")], found=[sentence(1)], mass_media_missing="")
        with mock.patch.object(massupdate, "JOB", {**massupdate.JOB, "running": False, "action": "media", "rows": rows}):
            with self.assertRaises(massupdate.MassError):
                massupdate.pick(1, "語1", [sentence(1)], -1, False, missing=" ", none=True)


if __name__ == "__main__":
    unittest.main()
