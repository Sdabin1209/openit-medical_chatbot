import pytest
from jinja2.exceptions import SecurityError, UndefinedError

from openit.adapters.questionnaire.rendering import make_environment


def render(text: str, **context: object) -> str:
    return make_environment().from_string(text).render(context)


def test_filters_are_registered() -> None:
    assert render("{{ w | josa('을/를') }}{{ n | num }}{{ m | hm }}", w="소주", n=2.0, m=90) == (
        "를21시간 30분"
    )


def test_undefined_name_is_an_error() -> None:
    with pytest.raises(UndefinedError):
        render("{{ nothing }}")


def test_sandbox_blocks_unsafe_attributes() -> None:
    with pytest.raises(SecurityError):
        render("{{ x.__class__.__mro__ }}", x="s")
