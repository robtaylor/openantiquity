"""The fixtures behind `needs_mdbook` and `needs_d2`, which `tools.py` describes."""

from tests.docs.tools import gate

mdbook_installed = gate("mdbook")
d2_installed = gate("d2")
