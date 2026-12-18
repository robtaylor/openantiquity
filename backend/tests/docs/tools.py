"""The programs CI's Docs job installs for the tests that read documents, and the gate for each.

A test that needs one carries its mark: it skips where the program isn't on the `PATH`, and fails where
the run says it must have it. CI's Docs job installs both and sets each variable to `1`, so there a
missing program fails the job. No other value counts. Both are read as the test starts, not when a file
is loaded. `conftest.py` beside this file makes the fixtures the marks name.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable

import pytest

# Each program, and the variable that says a run must have it.
REQUIRED = {"mdbook": "DOCS_REQUIRE_MDBOOK", "d2": "DOCS_REQUIRE_D2"}


def fixture_name(program: str) -> str:
    return f"{program}_installed"


def gate(program: str) -> Callable[[], None]:
    """The fixture for `program`: it skips the test, fails it, or lets it run."""
    variable = REQUIRED[program]

    @pytest.fixture(name=fixture_name(program))
    def installed() -> None:
        if shutil.which(program) is not None:
            return
        if os.environ.get(variable) == "1":
            pytest.fail(f"{program} isn't on the PATH, and {variable}=1 says this run must have it")
        pytest.skip(f"{program} isn't installed here, so the tests that need it go untested")

    return installed


needs_mdbook = pytest.mark.usefixtures(fixture_name("mdbook"))
needs_d2 = pytest.mark.usefixtures(fixture_name("d2"))
