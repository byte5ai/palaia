"""A write the add-on service could not save (a full disk) is told in the
reader's language for every kind of change it can fail on (issue 718)."""

from typing import get_args, get_type_hints

import pytest

from palaia_hub.i18n import LOCALES, use_locale
from palaia_hub.market import install


@pytest.mark.parametrize("what", get_args(get_type_hints(install._not_saved)["what"]))
def test_every_kind_of_change_has_its_sentence(what: str) -> None:
    full = OSError(28, "No space left on device")
    said = set()
    for locale in LOCALES:
        with use_locale(locale):
            text = install._not_saved(full, what)  # type: ignore[arg-type]
        assert "No space left on device" in text
        said.add(text)
    assert len(said) == len(LOCALES)
