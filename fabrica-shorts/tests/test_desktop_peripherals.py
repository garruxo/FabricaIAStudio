import pytest

import desktop_peripherals as peripherals


def test_cups_checks_queue_and_pdf_before_submission(monkeypatch, tmp_path):
    commands = []
    def run(args):
        commands.append(args)
        return ("printer Epson is idle" if args == ["lpstat", "-p"]
                else "request id is Epson-14 (1 file(s))")
    monkeypatch.setattr(peripherals, "command", run)
    path = tmp_path / "test.pdf"
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="PDF"):
        peripherals.print_pdf("Epson", path)
    assert len(commands) == 1
    path.write_bytes(b"%PDF-1.7")
    assert peripherals.print_pdf("Epson", path) == "Epson-14"
    assert commands[-1] == ["lp", "-d", "Epson", "--", str(path)]
