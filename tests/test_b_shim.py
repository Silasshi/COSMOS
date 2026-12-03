"""`dr`: the deduction modules seen as one namespace, for tests that exercise several steps together.
Setting an attribute sets it in every module that has it, so a patched helper is seen by every step."""

from cosmos import schema as cosmos_schema
from construction.b_deduction import (card, change_lists, common, design, image_reading, retrieval, screening,
                                      selection, text_derivation)

MODULES = (common, text_derivation, retrieval, screening, image_reading, change_lists, design, selection, card)


class Namespace:
    def __getattr__(self, name):
        for m in MODULES:
            if hasattr(m, name):
                return getattr(m, name)
        if hasattr(cosmos_schema, name):
            return getattr(cosmos_schema, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        hit = [m for m in MODULES if hasattr(m, name)]
        if not hit:
            raise AttributeError(name)
        for m in hit:
            setattr(m, name, value)


dr = Namespace()


def patch(monkeypatch, name, value):
    """Set a helper in every deduction module that has it through monkeypatch, so that each module gets its own value back
    after the test (monkeypatch cannot restore an attribute set through the namespace)."""
    hit = [m for m in MODULES if hasattr(m, name)]
    if not hit:
        raise AttributeError(name)
    for m in hit:
        monkeypatch.setattr(m, name, value)
