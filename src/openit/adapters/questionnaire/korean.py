"""Korean particle and number formatting helpers.

Generic text functions, independent of any questionnaire. Written with Unicode
syllable arithmetic: no maintained PyPI library covers both words and numbers.
"""

_HANGUL_FIRST = 0xAC00
_HANGUL_LAST = 0xD7A3

# Whether the Korean reading of each digit (영일이삼사오육칠팔구) ends in a
# final consonant (batchim).
_DIGIT_HAS_BATCHIM = (True, True, False, True, False, False, True, True, True, False)
# Position within a 4-digit group: 십, 백, 천 all end in a final consonant.
# Group units 만, 억, 조, 경: 조 alone has none.
_GROUP_HAS_BATCHIM = (True, True, True, False, True)


def _has_batchim(char: str) -> bool | None:
    """True/False for a Hangul syllable, None for anything else."""
    if _HANGUL_FIRST <= ord(char) <= _HANGUL_LAST:
        return (ord(char) - _HANGUL_FIRST) % 28 != 0
    return None


def _pick(pair: str, batchim: bool) -> str:
    with_batchim, without_batchim = pair.split("/")
    return with_batchim if batchim else without_batchim


def _strip_trailing_note(word: str) -> str:
    word = word.rstrip()
    if word.endswith(")") and "(" in word:
        return word[: word.rindex("(")].rstrip()
    return word


def josa(word: str, pair: str) -> str:
    """Pick the particle of `pair` ("을/를" etc.) for the last syllable of `word`.

    A trailing parenthesised note is ignored. A non-Hangul ending takes the
    second (no final consonant) form.
    """
    base = _strip_trailing_note(word)
    batchim = _has_batchim(base[-1]) if base else None
    return _pick(pair, bool(batchim))


def _integer_has_batchim(value: int) -> bool:
    if value == 0:
        return _DIGIT_HAS_BATCHIM[0]
    position = 0
    while value % 10 == 0:
        value //= 10
        position += 1
    if position == 0:
        return _DIGIT_HAS_BATCHIM[value % 10]
    if position % 4 != 0:
        return True  # 십, 백, 천
    return _GROUP_HAS_BATCHIM[min(position // 4, len(_GROUP_HAS_BATCHIM) - 1)]


def num_josa(n: float, pair: str) -> str:
    """Pick the particle for the spoken Korean reading of `n`.

    Integers are judged by the last non-zero place (or its unit when the ones
    digit is 0); decimals by their last decimal digit.
    """
    text = num(abs(n))
    last_decimal = _DIGIT_HAS_BATCHIM[int(text[-1])] if "." in text else None
    batchim = _integer_has_batchim(int(text)) if last_decimal is None else last_decimal
    return _pick(pair, batchim)


def num(n: float) -> str:
    """Shortest notation: "3" for integral values, otherwise "2.5"."""
    if float(n).is_integer():
        return str(int(n))
    return repr(float(n))


def hm(minutes: int) -> str:
    """Format minutes as "30분", "1시간" or "1시간 30분"."""
    hours, rest = divmod(minutes, 60)
    if hours == 0:
        return f"{rest}분"
    if rest == 0:
        return f"{hours}시간"
    return f"{hours}시간 {rest}분"
