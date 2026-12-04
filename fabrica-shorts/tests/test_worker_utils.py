import pytest

from utils import format_timestamp, parse_script


def test_format_timestamp_rounds_milliseconds():
    assert format_timestamp(61.9996) == "00:01:02,000"


def test_parse_script_accepts_required_fields():
    result = parse_script(
        '{"titulo":"Hola","locucion":"Texto","busqueda_video":"ocean"}'
    )
    assert result["titulo"] == "Hola"


@pytest.mark.parametrize("raw", ["[]", "{}", "not json", '{"titulo":"x"}'])
def test_parse_script_rejects_invalid_payload(raw):
    with pytest.raises((ValueError, TypeError)):
        parse_script(raw)
