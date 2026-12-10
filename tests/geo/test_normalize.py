import pytest

from planner.geo.normalize import gazetteer_keys, normalize_place_name


@pytest.mark.parametrize(
    "raw,strip,expected",
    [
        ("St. Louis city", True, "SAINT LOUIS"),
        ("Big Cabin town", True, "BIG CABIN"),
        ("Ft. Worth", False, "FORT WORTH"),
        ("Mt Vernon", False, "MOUNT VERNON"),
        ("Winston-Salem city", True, "WINSTON SALEM"),
        ("  tomah  ", False, "TOMAH"),
        ("Juneau city and borough", True, "JUNEAU"),
        ("Town", True, "TOWN"),
        ("Coeur d'Alene city", True, "COEUR DALENE"),
        ("Indianapolis city (balance)", True, "INDIANAPOLIS"),
        ("Augusta-Richmond County consolidated government (balance)", True, "AUGUSTA"),
    ],
)
def test_normalize(raw, strip, expected):
    assert normalize_place_name(raw, strip_lsad=strip) == expected


def test_lsad_not_stripped_from_csv_names():
    assert normalize_place_name("Carson City", strip_lsad=False) == "CARSON CITY"


def test_metropolitan_government_reduced_to_city():
    assert normalize_place_name("Nashville-Davidson metropolitan government (balance)", True) == "NASHVILLE"


def test_gazetteer_keys_include_unstripped_variant():
    assert gazetteer_keys("Carson City") == ["CARSON", "CARSON CITY"]
    assert gazetteer_keys("Tomah city") == ["TOMAH", "TOMAH CITY"]
    assert gazetteer_keys("Abanda CDP") == ["ABANDA", "ABANDA CDP"]


def test_gazetteer_keys_double_city_suffix():
    assert "BOISE" in gazetteer_keys("Boise City city")
