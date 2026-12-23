from undertow import library
from undertow.util import clean_title, is_variant, norm, safe, tokens_match


def test_norm_latin_unchanged():
    assert norm("Beyoncé – Déjà Vu (feat. Someone) [Remastered]") == "beyonce deja vu"
    assert norm("AC/DC") == "ac dc"
    assert norm("  Mr. Brightside ") == "mr brightside"


def test_norm_keeps_other_scripts():
    assert norm("Кино") == "кино"
    assert norm("夜に駆ける") == "夜に駆ける"
    assert norm("Группа крови!") == "группа крови"
    assert norm("Кино") != norm("Алиса")


def test_norm_symbols_only_is_empty():
    assert norm("!!!") == ""
    assert norm(None) == ""


def test_tokens_and_variants_non_latin():
    assert tokens_match("Группа крови", "01 - Группа крови.flac")
    assert not tokens_match("Группа крови", "01 - Звезда по имени Солнце.flac")
    assert is_variant("Песня", "Песня (Live)")


def _lib(*rows):
    idx = {}
    for mid, title, artist in rows:
        idx.setdefault(clean_title(title), []).append((mid, norm(artist), 200))
    return idx


def test_match_non_latin_titles_do_not_collide():
    lib = _lib(("a", "Группа крови", "Кино"), ("b", "Звезда", "Кино"))
    assert library.match({"title": "Звезда", "artists": ["Кино"], "duration": 200}, lib) == "b"
    assert library.match({"title": "Пачка сигарет", "artists": ["Кино"], "duration": 200}, lib) is None


def test_match_never_uses_an_empty_key():
    lib = {"": [("x", "", 200)], "song": [("y", "", 200)]}
    assert library.match({"title": "!!!", "artists": ["???"], "duration": 200}, lib) is None
    assert library.match({"title": "Song", "artists": ["???"], "duration": 200}, lib) is None
    assert library.match({"title": "Song", "artists": [], "duration": 200}, lib) is None


def test_match_latin_still_works():
    lib = _lib(("a", "Halo - 2009 Remaster", "Beyoncé"))
    assert library.match({"title": "Halo", "artists": ["Beyonce"], "duration": 205}, lib) == "a"
    assert library.match({"title": "Halo", "artists": ["Other"], "duration": 205}, lib) is None


def test_safe_fits_in_a_file_name():
    assert safe("Artist - " + "x" * 200) == ("Artist - " + "x" * 200)[:120]
    long = safe("\u591c" * 120)
    assert len((long + ".flac").encode()) <= 255 and set(long) == {"\u591c"}
