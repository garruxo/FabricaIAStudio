import struct

import pytest

from flashforge_profile import prepare_profile


def write_stl(path, extent):
    path.write_bytes(bytes(80) + struct.pack("<I12fH", 1, 0, 0, 1, 0, 0, 0,
                                            *extent, 1, 0, 0, 0))


def test_exact_build_volume_is_allowed(tmp_path):
    path = tmp_path / "piece.stl"
    write_stl(path, (220, 220, 220))
    profile = prepare_profile(path, "0.6", "PETG-CF")
    assert profile["part_dimensions_mm"] == (220, 220, 220)
    assert profile["selected_nozzle_mm"] == 0.6
    assert profile["selected_material"] == "PETG-CF"


@pytest.mark.parametrize("extent", [(221, 100, 10), (100, 221, 10), (100, 100, 221), (2, 1, 0), (float("nan"), 1, 1)])
def test_bad_dimensions_are_rejected(tmp_path, extent):
    path = tmp_path / "piece.stl"
    write_stl(path, extent)
    with pytest.raises(ValueError):
        prepare_profile(path, "0.4", "PLA")


@pytest.mark.parametrize("nozzle,material", [("1.0", "PLA"), ("0.4", "ABS")])
def test_unknown_selections_are_rejected(tmp_path, nozzle, material):
    with pytest.raises(ValueError, match="Selecciona"):
        prepare_profile(tmp_path / "piece.stl", nozzle, material)
