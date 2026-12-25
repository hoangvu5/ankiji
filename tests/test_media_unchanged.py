"""Update cards, Replace on: a note whose own sentence comes back unchanged can still get another one."""
import unittest
from unittest import mock

from app import massupdate, media
from tests.test_media_placeholder import TEXT, note, sentence


class Unchanged(unittest.TestCase):
    def setUp(self):
        self.own, self.other = sentence(1), sentence(2)
        s = {"nadeshiko_api_key": "k", "mass_media_missing": TEXT}
        with mock.patch.object(media, "segment", lambda *a, **k: dict(self.own)), \
                mock.patch.object(massupdate.nadeshiko, "my_ids", lambda: []):
            self.rows, self.extra = massupdate._do_media(
                [note(1, media.field_html(self.own, False))], {"field": "Media", "word_field": "Front", "replace": True},
                s, massupdate.llm.Job())
        p = mock.patch.object(massupdate, "JOB", {**massupdate.JOB, "running": False, "action": "media", "rows": self.rows})
        p.start()
        self.addCleanup(p.stop)

    def pick(self, cands, idx, **k):
        return massupdate.pick(1, "語1", cands, idx, False, missing=TEXT, **k)

    def test_kept_in_the_list_but_not_a_change(self):
        self.assertEqual(self.extra["same"], 1)
        self.assertEqual([(r["status"], r["files"]) for r in self.rows], [("same", {})])
        self.assertIn("0 to change, 1 already fine.", massupdate._summary("media", 1, self.rows, self.extra))

    def test_another_sentence_and_back(self):
        both = [self.own, self.other]
        self.assertEqual(self.pick(both, 1, searched=True)["status"], "change")
        self.assertEqual(self.pick(both, 0)["status"], "same")

    def test_placeholder_instead(self):
        row = self.pick([self.own], -1, none=True)
        self.assertEqual((row["status"], row["fields"]["Media"][1]), ("change", TEXT))


if __name__ == "__main__":
    unittest.main()
