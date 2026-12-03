from cosmos.canonical import canonical


def test_nfc_composition():
    # decomposed "e" + combining acute -> composed e-acute
    assert canonical("cafe" + chr(0x0301)) == "caf" + chr(0x00E9)


def test_nbsp_becomes_plain_space():
    assert canonical("Boyle's" + chr(0x00A0) + "law") == "Boyle's law"


def test_whitespace_folds_to_single_space():
    assert canonical("a b\n\nc\td  e") == "a b c d e"


def test_strip():
    assert canonical("  x  ") == "x"


def test_quote_from_canonical_page_is_substring():
    page = canonical("Light is refracted.\nThe bow forms   by dispersion of light.")
    quote = canonical("The bow forms by dispersion of light.")
    assert quote in page
