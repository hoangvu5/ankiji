"""Finds cards the deck already has in another spelling: 転勤 (てんきん) for 転勤（てんきん）, つく for 点く.
Anki's own check only sees first fields that are exactly the same. Japanese only."""
import html
import re
from collections import defaultdict

from .wordmatch import _kanji_re, _kana_only, has_kanji, hira, parse

TILDE = "〜～~"


def clean_front(front):
    """No 〜 on Japanese cards: it makes the same grammar point look like a new one."""
    return re.sub(f"[{TILDE}]", "", front) if re.search("[ぁ-ヺ]", front or "") else front


def _word(front):
    """(word, readings), or None when it isn't Japanese or the reading is unknown."""
    word, readings = parse(clean_front(front))
    if not has_kanji(word):
        readings = [hira(word)] if _kana_only.fullmatch(word) else []
    return (word, readings) if readings else None


def _core(text):
    """Without the polite お or ご in front and する behind: お皿 -> 皿, 勉強する -> 勉強."""
    text = re.sub(r"(?<=..)を?する$", "", text)
    return re.sub(r"^[おご御](?=.)", "", text)


def _alike(a, b):
    """Do two spellings that sound the same look like one word? 焼肉 / 焼き肉 yes, 計る / 測る no."""
    if min(len(a), len(b)) == 1 and not (has_kanji(a) and has_kanji(b)):
        return False    # one kana sounds like too many words: し and 詩
    ka, kb = _kanji_re.findall(a), _kanji_re.findall(b)
    return set(ka) <= set(kb) or set(kb) <= set(ka)     # a word in kana has none, so it matches any


class Index:
    def __init__(self, fronts=()):
        self.by_reading = defaultdict(list)
        for f in fronts:
            self.add(f)

    def add(self, front):
        w = _word(front)
        for r in w[1] if w else ():
            for key in {r, _core(r)}:
                self.by_reading[key].append((front, w[0], r))

    def find(self, front):
        """("duplicate" or "similar", the front already there), or None."""
        w = _word(front)
        if not w:
            return None
        word, close = w[0], None
        for r in w[1]:
            for old, old_word, old_r in self.by_reading[r] + self.by_reading[_core(r)]:
                if word == old_word and r == old_r:
                    return "duplicate", old
                if close is None and (_alike(word, old_word) if r == old_r else _core(word) == _core(old_word)):
                    close = "similar", old
        return close


def plain(front):
    return html.unescape(re.sub(r"<[^>]+>", "", front or "")).strip()
