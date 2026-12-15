"""Run: .venv\\Scripts\\python -m unittest discover tests"""
import unittest
from unittest import mock

from app import media, wordmatch


def seg(sid, *tokens, name=()):
    """tokens: (surface, reading, dictionary form) or a plain string. name: surfaces tagged as names."""
    out, pos = [], 0
    for t in tokens:
        s, r, d = (t, t, t) if isinstance(t, str) else (t + (t[0],))[:3]
        tok = {"s": s, "r": r, "d": d, "b": pos, "e": pos + len(s),
               "posLabel": "Proper noun" if s in name else "Noun"}
        head = s.rstrip("ぁあいうえおかがきぎくけこさしすせそただちっつてとなにのはひふへほまみむめもゃやゅよらりるれろわをん")
        if wordmatch.has_kanji(s):
            tail = s[len(head):]
            tok["f"] = [{"t": head, "r": wordmatch.hira(r[:len(r) - len(tail)])}] + ([{"t": tail}] if tail else [])
        out.append(tok)
        pos += len(s)
    return {"publicId": sid, "mediaPublicId": "m", "textJa": {"content": "".join(t["s"] for t in out), "tokens": out},
            "textEn": {"content": "en"}, "urls": {"imageUrl": "i", "videoUrl": media.CDN + sid}}


def judge(term, readings, *tokens, **kw):
    ja = seg("x", *tokens, **kw)["textJa"]
    m = wordmatch.match(ja["content"], ja["tokens"], term, readings)
    return m and m["match"]


class Parse(unittest.TestCase):
    def test_reading_forms(self):
        for value, want in [
            ("生（なま）", ("生", ["なま"])),
            ("<b>生</b> (なま)", ("生", ["なま"])),
            ("角（かど、つの）", ("角", ["かど", "つの"])),
            ("食[た]べる", ("食べる", ["たべる"])),
            ("夜[よ]が 明[あ]ける", ("夜が明ける", ["よがあける"])),
            ("食べる[たべる]", ("食べる", ["たべる"])),
            ("テレビ（てれび）", ("テレビ", [])),
            ("生（raw）", ("生", [])),
            ("すると", ("すると", [])),
            ("", ("", [])),
        ]:
            self.assertEqual(wordmatch.parse(value), want, value)

    def test_typed_text_keeps_phrases(self):
        self.assertEqual(wordmatch.parse_typed(" 生（なま） "), ("生", ["なま"]))
        self.assertEqual(wordmatch.parse_typed("good morning"), ("good morning", []))
        self.assertEqual(wordmatch.parse_typed("なま"), ("なま", []))

    def test_label_round_trip(self):
        self.assertEqual(wordmatch.parse_typed(wordmatch.label("角", ["かど", "つの"])), ("角", ["かど", "つの"]))


class Match(unittest.TestCase):
    def test_same_kanji_other_reading(self):
        self.assertEqual(judge("生", ["なま"], ("高校生", "コウコウセイ"), "に"), "reading")
        self.assertEqual(judge("故郷", ["ふるさと"], ("故郷", "コキョウ")), "reading")
        self.assertEqual(judge("度", ["たび"], ("何度も", "ナンドモ")), "reading")

    def test_right_reading(self):
        self.assertEqual(judge("生", ["なま"], ("生", "ナマ"), "たこ"), "word")
        self.assertEqual(judge("角", ["かど", "つの"], ("角", "ツノ")), "word")
        self.assertEqual(judge("火山", ["かざん"], ("火山弾", "カザンダン")), "part")
        self.assertEqual(judge("小川", ["おがわ"], ("小川", "オガワ"), "さん", name=("小川",)), "name")

    def test_conjugated(self):
        self.assertEqual(judge("炊く", ["たく"], "今", ("炊いて", "タイテ", "炊く")), "word")
        self.assertEqual(judge("委託する", ["いたくする"], ("委託された", "イタクサレタ", "委託")), "word")
        self.assertEqual(judge("生む", ["うむ"], ("生み出す", "ウミダス")), "part")
        self.assertIsNone(judge("終える", ["おえる"], ("終わる", "オワル")))

    def test_noun_ending_in_kana_is_not_a_verb(self):
        self.assertIsNone(judge("流れ", ["ながれ"], ("流して", "ナガシテ", "流す")))

    def test_kana_and_other_spelling(self):
        self.assertEqual(judge("等", ["など"], "ペン", ("など", "ナド")), "kana")
        self.assertEqual(judge("踏台", ["ふみだい"], ("踏み台", "フミダイ")), "word")
        self.assertIsNone(judge("多雨", ["たう"], ("多摩", "タマ")))
        self.assertIsNone(judge("原", ["はら"], ("腹", "ハラ")))

    def test_kana_card(self):
        self.assertEqual(judge("すると", [], ("すると", "スルト"), "金田一"), "word")
        self.assertEqual(judge("すると", [], ("びっくりすると", "ビックリスルト")), "part")
        self.assertEqual(judge("なま", [], ("生", "ナマ")), "kanji")

    def test_no_word_analysis(self):
        self.assertIsNotNone(wordmatch.match("生たこ", [], "生", ["なま"]))
        self.assertIsNone(wordmatch.match("たこ", [], "生", ["なま"]))


class Fix(unittest.TestCase):
    def fix(self, term, readings, *tokens):
        s = seg("AbCdEfGhIjKl", *tokens)
        how = wordmatch.match(s["textJa"]["content"], s["textJa"]["tokens"], term, readings)
        return media._candidate(s, {}, set(), how, term, readings)

    def furi(self, *a):
        c = self.fix(*a)
        return c["fix"] and c["fix"]["ja_furi"]

    def test_kana_becomes_kanji_with_its_reading(self):
        c = self.fix("等", ["など"], "ペン", ("など", "ナド"), "ない")
        self.assertEqual(c["fix"]["ja_furi"], "ペン<b> 等[など]</b>ない")
        self.assertEqual(c["fix"]["ja_html"], "ペン<b>等</b>ない")
        self.assertEqual(c["fix"]["label"], "等[など]")
        self.assertEqual(self.furi("麦", ["むぎ"], ("ムギ", "ムギ")), "<b> 麦[むぎ]</b>")

    def test_kana_verb_keeps_its_ending(self):
        self.assertEqual(self.furi("掘る", ["ほる"], "あなを", ("ほった", "ホッタ", "ほる")), "あなを<b> 掘[ほ]った</b>")

    def test_wrong_reading_is_replaced_everywhere(self):
        self.assertEqual(self.furi("明日", ["あした"], ("明日", "アス"), "は", ("明日", "アス"), "も"),
                         "<b> 明日[あした]</b>は<b> 明日[あした]</b>も")

    def test_okurigana_and_phrases(self):
        self.assertEqual(self.furi("摘み", ["つまみ"], ("摘み", "ツミ"), "です"), "<b> 摘[つま]み</b>です")
        self.assertEqual(wordmatch.annotate("取り組む", "とりくむ"),
                         [{"t": "取", "r": "と"}, {"t": "り"}, {"t": "組", "r": "く"}, {"t": "む"}])
        self.assertIsNone(wordmatch.annotate("取り組む", "がんばる"))

    def test_other_words_are_left_alone(self):
        self.assertIsNone(self.furi("生", ["なま"], ("高校生", "コウコウセイ")))
        self.assertIsNone(self.furi("生", ["なま"], ("生", "ナマ")))
        self.assertIsNone(self.furi("生", [], ("生", "セイ")))

    def test_field_uses_the_fix_only_when_chosen(self):
        c = self.fix("市場", ["いちば"], ("市場", "シジョウ"), "へ")
        self.assertIn("市場[しじょう]", media.field_html(c, True))
        self.assertIn("市場[いちば]", media.field_html({**c, "fixed": True}, True))

    def test_a_fix_already_on_the_card_is_kept(self):
        c = self.fix("市場", ["いちば"], ("市場", "シジョウ"), "へ")
        self.assertTrue(media.has_fix("[sound:x.mp4]<br><b> 市場[いちば]</b>へ<br>en", c))
        self.assertFalse(media.has_fix("[sound:x.mp4]<br><b> 市場[しじょう]</b>へ<br>en", c))


class Find(unittest.TestCase):
    def run_find(self, pages, term="生", readings=("なま",), **kw):
        """pages: {(search, cursor): (segments, next cursor)}"""
        calls = []

        def post(key, body, **_):
            calls.append((body["query"]["search"], body.get("cursor")))
            segs, cur = pages.get(calls[-1], ([], None))
            return {"segments": list(segs), "includes": {}, "pagination": {"hasMore": bool(cur), "cursor": cur}}
        with mock.patch.object(media, "_post", post):
            return media.find("k", term, ["ANIME"], [], True, readings=list(readings), **kw), calls

    def test_right_reading_first_and_wrong_kept_last(self):
        bad = [seg(f"b{i}", ("高校生", "コウコウセイ")) for i in range(5)]
        res, _ = self.run_find({("生", None): (bad, None), ("なま", None): ([seg("g", ("生", "ナマ"))], None)})
        self.assertEqual(res["candidates"][0]["id"], "g")
        self.assertEqual(res["candidates"][0]["match"], "word")
        self.assertEqual(len(res["candidates"]), 6)
        self.assertEqual(res["candidates"][-1]["shown"], "高校生（こうこうせい）")

    def test_good_word_costs_one_request(self):
        _, calls = self.run_find({("生", None): ([seg(f"g{i}", ("生", "ナマ")) for i in range(3)], "c")})
        self.assertEqual(calls, [("生", None)])

    def test_longer_words_do_not_end_the_search(self):
        pages = {("火山", None): ([seg(f"p{i}", ("火山弾", "カザンダン")) for i in range(5)], None)}

        def post(key, body, **_):
            if body["filters"].get("media"):
                return {"segments": list(pages[("火山", None)][0])}
            return {"segments": [seg("w", ("火山", "カザン"))]}
        with mock.patch.object(media, "_post", post):
            res = media.find("k", "火山", ["ANIME"], ["m"], True, readings=["かざん"])
        self.assertEqual(res["candidates"][0]["id"], "w")

    def test_more_skips_seen_and_follows_the_cursor(self):
        first = [seg(f"g{i}", ("生", "ナマ")) for i in range(3)]
        pages = {("生", None): (first, "c"), ("生", "c"): ([first[0], seg("new", ("生", "ナマ"))], None)}
        res, _ = self.run_find(pages)
        seen = [c["id"] for c in res["candidates"]]
        more, _ = self.run_find(pages, resume=res["next"], seen=seen)
        self.assertEqual([c["id"] for c in more["candidates"]], ["new"])

    def test_more_reaches_sentences_cut_from_the_first_list(self):
        pages = {("生", None): ([seg(f"g{i}", ("生", "ナマ")) for i in range(50)], None)}
        res, _ = self.run_find(pages)
        self.assertEqual(len(res["candidates"]), media.FIRST)
        more, _ = self.run_find(pages, resume=res["next"], seen=[c["id"] for c in res["candidates"]])
        self.assertEqual(len(more["candidates"]), 50 - media.FIRST)

    def test_more_ends(self):
        res, seen = self.run_find({})[0], []
        for _ in range(5):
            if not res["next"]:
                break
            res, _c = self.run_find({}, resume=res["next"], seen=seen)
        self.assertEqual(res["next"], [])

    def test_bad_resume_is_refused(self):
        for bad in ("x", [1], [{"s": "evil"}], [{"s": "other", "c": 5}]):
            with self.assertRaises(media.MediaError):
                self.run_find({}, resume=bad)


if __name__ == "__main__":
    unittest.main()
