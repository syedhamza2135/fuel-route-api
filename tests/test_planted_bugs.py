"""The list of planted bugs has to fit the code, or `scripts/plant_bugs.py` would plant nothing."""

from pathlib import Path

import pytest

from .planted_bugs import BUGS

ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("file", BUGS)
def test_every_bug_has_one_place_to_go(file):
    code = (ROOT / file).read_text(encoding="utf-8")
    fits = {what: code.count(right) for what, (right, _) in BUGS[file].items()}
    assert fits == dict.fromkeys(BUGS[file], 1)
