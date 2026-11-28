import pytest

from openit.adapters.questionnaire.korean import hm, josa, num, num_josa


@pytest.mark.parametrize(
    ("word", "pair", "expected"),
    [
        ("와인", "을/를", "을"),
        ("맥주", "을/를", "를"),
        ("양주(위스키 등)", "을/를", "를"),
        ("막걸리", "이/가", "가"),
        ("막걸리", "은/는", "는"),
        ("와인", "과/와", "과"),
        ("abc", "을/를", "를"),
        ("", "을/를", "를"),
    ],
)
def test_josa(word: str, pair: str, expected: str) -> None:
    assert josa(word, pair) == expected


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (0.5, "가"),
        (1, "이"),
        (1.5, "가"),
        (2, "가"),
        (3, "이"),
        (4, "가"),
        (5, "가"),
        (6, "이"),
        (7, "이"),
        (8, "이"),
        (9, "가"),
        (10, "이"),
        (20, "이"),
        (100, "이"),
        (1000, "이"),
        (10000, "이"),
        (0, "이"),
        (2.0, "가"),
        (0.3, "이"),
    ],
)
def test_num_josa(n: float, expected: str) -> None:
    assert num_josa(n, "이/가") == expected


def test_num_josa_other_pair() -> None:
    assert num_josa(3, "은/는") == "은"
    assert num_josa(2, "을/를") == "를"


@pytest.mark.parametrize(("n", "expected"), [(3.0, "3"), (2.5, "2.5"), (10, "10"), (0.5, "0.5")])
def test_num(n: float, expected: str) -> None:
    assert num(n) == expected


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(30, "30분"), (60, "1시간"), (90, "1시간 30분"), (120, "2시간")],
)
def test_hm(minutes: int, expected: str) -> None:
    assert hm(minutes) == expected
