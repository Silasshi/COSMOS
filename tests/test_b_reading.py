"""The reading checks accept only closed-set answers and grid cells."""

from test_b_shim import dr

QS = [{"id": "q1", "kind": "locate", "question": "", "options": []},
      {"id": "q2", "kind": "whole", "question": "", "options": ["left", "right", "unclear"]}]


def test_reading_checks():
    ok = {"answers": [{"q": "q1", "cells": ["A1", "h6"], "answer": ""}, {"q": "q2", "cells": [], "answer": "Left"}]}
    assert dr.check_read_locate(ok, QS, 8, 6) == []
    bad = {"answers": [{"q": "q1", "cells": ["I1"], "answer": ""}, {"q": "q2", "cells": [], "answer": "up"}]}
    errs = dr.check_read_locate(bad, QS, 8, 6)
    assert any("outside the grid" in e for e in errs) and any("must be one of" in e for e in errs)
    assert any("exactly once" in e for e in dr.check_read_locate({"answers": ok["answers"][:1]}, QS, 8, 6))
    pairs = [("q3", "A1"), ("q3", "B2")]
    opts = {"q3": ["yes", "no", "unclear"]}
    assert dr.check_read_cells({"answers": [{"q": "q3", "cell": "a1", "answer": "yes"},
                                           {"q": "q3", "cell": "B2", "answer": "unclear"}]}, pairs, opts) == []
    assert dr.check_read_cells({"answers": [{"q": "q3", "cell": "A1", "answer": "yes"}]}, pairs, opts)
    assert dr.check_sources({"labels": [{"n": 1, "label": "other"}, {"n": 2, "label": "reports-condition"}]}, 2) == []
    assert dr.check_sources({"labels": [{"n": 1, "label": "guess"}]}, 2)
    assert dr.split_sentences("Taken in May. The dunes therefore formed early. (c) Someone") == [
        "Taken in May.", "The dunes therefore formed early.", "(c) Someone"]
