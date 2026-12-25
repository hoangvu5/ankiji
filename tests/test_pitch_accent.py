"""Pitch accent marks: looking up the accent (the card's own JavaScript, run in Node) and adding
the marks to note types already in Anki. Run: .venv\\Scripts\\python -m unittest discover tests"""
import json
import re
import shutil
import subprocess
import unittest

from app import notetypes

NODE = shutil.which("node")
RUN = """
const w = {};
new Function("window", require("fs").readFileSync(process.argv[1], "utf8"))(w);
const words = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(words.map(x => w.AnkijiPitch.render(x))));
"""


def render(*words):
    r = subprocess.run([NODE, "-e", RUN, notetypes.pitch_path()], input=json.dumps(words).encode(),
                       capture_output=True, check=True)
    return json.loads(r.stdout)


def marks(html):
    """High part in <>, a drop as !, then the number: は<し>!2"""
    html = re.sub(r'<span class="pa-h pa-d">(.*?)</span>', r"{\1}!", html)
    html = re.sub(r'<span class="pa-h">(.*?)</span>', r"{\1}", html)
    return re.sub(r"<[^>]*>", "", html).replace("{", "<").replace("}", ">")


@unittest.skipUnless(NODE, "needs Node")
class Lookup(unittest.TestCase):
    def check(self, cases):
        self.assertEqual(dict(zip(cases, map(marks, render(*cases)))), cases)

    def test_accent_follows_the_reading_on_the_card(self):
        self.check({"角（かど）": "<か>!ど1", "角（つの）": "つ<の>!2", "箸（はし）": "<は>!し1",
                    "橋（はし）": "は<し>!2", "端（はし）": "は<し>0"})

    def test_drop_in_the_middle_and_small_kana(self):
        self.check({"食べる（たべる）": "た<べ>!る2", "共産党（きょうさんとう）": "きょ<うさんとう>0",
                    "社会（しゃかい）": "<しゃ>!かい1"})

    def test_several_accents_and_readings(self):
        self.check({"表紙（ひょうし）": "ひょ<うし>!3 / ひょ<うし>0", "角（かど、つの）": "<か>!ど1、つ<の>!2"})

    def test_other_ways_to_write_the_reading(self):
        self.check({"生[なま]": "<な>!ま1", "食[た]べる": "た<べ>!る2", " 踏[ふ]み 台[だい]": "ふ<みだい>0",
                    "角(カド)": "<カ>!ド1"})

    def test_kana_words(self):
        self.check({"カメラ": "<カ>!メラ1", "きれい": "<き>!れい1"})

    def test_never_guesses(self):
        self.check({"角（ほげ）": "ほげno accent data", "はし": "はしno accent data", "し（し）": "しno accent data"})
        self.assertEqual(render("角", "长（cháng）", "", "<b>x</b>"), ["", "", "", ""])


class FakeAnki:
    def __init__(self, fields, templates):
        self.fields, self.templates, self.files = fields, templates, []

    def __call__(self, action, **p):
        if action == "modelNames":
            return ["Mine"]
        if action == "modelFieldNames":
            return self.fields
        if action == "modelTemplates":
            return {k: dict(v) for k, v in self.templates.items()}
        if action == "storeMediaFile":
            self.files.append(p["filename"])
            return p["filename"]
        if action == "updateModelTemplates":
            for name, t in p["model"]["templates"].items():
                self.templates[name].update(t)
            return None
        raise AssertionError(action)


class ExistingNoteType(unittest.TestCase):
    def setUp(self):
        self.before = {"Card 1": {"Front": "{{Word}}", "Back": "{{Word}}<hr>{{Meaning}}"},
                       "Card 2": {"Front": "{{Meaning}}", "Back": "{{Word}}"}}
        self.anki = FakeAnki(["Word", "Meaning"], {k: dict(v) for k, v in self.before.items()})

    def test_added_to_every_back_with_the_first_field(self):
        notetypes.set_pitch("Mine", True, self.anki)
        for name, t in self.anki.templates.items():
            self.assertEqual(t["Front"], self.before[name]["Front"])
            self.assertTrue(t["Back"].startswith(self.before[name]["Back"]))
            self.assertIn("{{text:Word}}", t["Back"])
        self.assertEqual(self.anki.files, [notetypes.PITCH_FILE])

    def test_twice_is_the_same_as_once(self):
        notetypes.set_pitch("Mine", True, self.anki)
        once = {k: dict(v) for k, v in self.anki.templates.items()}
        notetypes.set_pitch("Mine", True, self.anki)
        self.assertEqual(self.anki.templates, once)

    def test_remove_restores_the_templates(self):
        notetypes.set_pitch("Mine", True, self.anki)
        notetypes.set_pitch("Mine", False, self.anki)
        self.assertEqual(self.anki.templates, self.before)

    def test_unknown_note_type(self):
        with self.assertRaises(ValueError):
            notetypes.set_pitch("Other", True, self.anki)

    def test_ready_made_types(self):
        for kind, n in (("japanese", 1), ("mandarin", 0)):
            for t in notetypes.NOTE_TYPES[kind]["templates"]:
                self.assertEqual(t["back"].count(notetypes.PITCH_START), n)
                self.assertNotIn(notetypes.PITCH_START, t["front"])


if __name__ == "__main__":
    unittest.main()
