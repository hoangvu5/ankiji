"""Cards the deck already has in another spelling. Anki itself only compares the first field exactly."""
import unittest
from unittest import mock

from app import anki, similar


def look(front, *deck):
    return similar.Index(deck).find(front)


class Find(unittest.TestCase):
    def test_same_word_written_another_way(self):
        for front, old in (("転勤（てんきん）", "転勤 (てんきん)"), ("やはり（やはり）", "やはり"), ("てから（てから）", "〜てから（〜てから）"),
                           ("食べる（たべる）", " 食[た]べる"), ("角（かど）", "<b>角</b>（かど、つの）")):
            self.assertEqual(look(front, "他（ほか）", old), ("duplicate", old), front)

    def test_similar(self):
        for front, old in (("点く（つく）", "つく（つく）"), ("ほとんど（ほとんど）", "殆ど（ほとんど）"), ("皿（さら）", "お皿（おさら）"),
                           ("焼肉（やきにく）", "焼き肉（やきにく）"), ("片づける（かたづける）", "片付ける（かたづける）"),
                           ("勉強する（べんきょうする）", "勉強（べんきょう）"), ("トンボ（トンボ）", "とんぼ")):
            self.assertEqual(look(front, old), ("similar", old), front)
            self.assertEqual(look(old, front), ("similar", front), old)

    def test_different_words(self):
        for front, old in (("角（つの）", "角（かど）"), ("測る（はかる）", "計る（はかる）"), ("追究（ついきゅう）", "追求（ついきゅう）"),
                           ("橋（はし）", "箸（はし）"), ("長（zhǎng）", "長（cháng）"), ("hello", "hello there"), ("し（し）", "詩（し）")):
            self.assertIsNone(look(front, old), front)

    def test_a_sure_match_wins(self):
        self.assertEqual(look("つく（つく）", "点く（つく）", "つく"), ("duplicate", "つく"))


class Check(unittest.TestCase):
    def run_check(self, fronts, deck):
        def invoke(action, **p):
            if action == "modelNames":
                return ["M"]
            if action == "modelFieldNames":
                return ["Front", "Back"]
            if action == "deckNames":
                return ["D"]
            if action == "findNotes":
                self.query = p["query"]
                return list(range(len(deck)))
            if action == "notesInfo":
                return [{"noteId": i, "fields": {"Front": {"value": deck[i]}, "Back": {"value": ""}}} for i in p["notes"]]
            if action == "canAddNotesWithErrorDetail":
                return [{"canAdd": True} if n["fields"]["Front"] not in deck
                        else {"canAdd": False, "error": "cannot create note because it is a duplicate"} for n in p["notes"]]
            raise AssertionError(action)
        with mock.patch.object(anki, "invoke", invoke):
            return anki.check([{"fields": [f, "x"]} for f in fronts], "D", "M", "forward", "deck")["results"]

    def test_states(self):
        got = self.run_check(["島（しま）", "箱（はこ）", "点く（つく）", "転勤（てんきん）"], ["箱（はこ）", "つく", "転勤 (てんきん)"])
        self.assertEqual(got, [{"state": "new"}, {"state": "duplicate"}, {"state": "similar", "match": "つく"},
                               {"state": "duplicate", "match": "転勤 (てんきん)"}])
        self.assertEqual(self.query, 'deck:"D" "note:M"')

    def test_within_the_batch(self):
        got = self.run_check(["お皿（おさら）", "皿（さら）", "皿 (さら)"], [])
        self.assertEqual(got, [{"state": "new"}, {"state": "similar", "match": "お皿（おさら）"}, {"state": "batch_duplicate"}])


class CleanFront(unittest.TestCase):
    def test_tilde(self):
        for given, want in (("〜てから（〜てから）", "てから（てから）"), ("～ながら", "ながら"), ("~ている（~ている）", "ている（ている）"),
                            ("~5 minutes", "~5 minutes")):
            self.assertEqual(similar.clean_front(given), want)


if __name__ == "__main__":
    unittest.main()
