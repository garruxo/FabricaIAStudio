import json
import shutil
import subprocess

import pytest

from desktop_media import prepare_reference


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requiere FFmpeg")
@pytest.mark.parametrize(("extension", "source", "expected"), [
    ("png", ["-f", "lavfi", "-i", "color=blue:s=64x48", "-frames:v", "1", "-threads", "1"], "png"),
    ("mp4", ["-f", "lavfi", "-i", "testsrc2=s=64x48:r=12", "-t", "1", "-c:v", "libx264"], "h264"),
    ("wav", ["-f", "lavfi", "-i", "sine=frequency=440:duration=1"], "pcm_s16le"),
])
def test_prepares_real_reference_without_overwriting(tmp_path, extension, source, expected):
    original = tmp_path / ("entrada." + extension)
    destination = tmp_path / ("salida." + extension)
    subprocess.run(["ffmpeg", "-v", "error", *source, str(original)], check=True)
    assert prepare_reference(original, destination) == destination
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(destination)])
    stream = json.loads(probe)["streams"][0]
    assert stream["codec_name"] == expected
    if extension == "wav":
        assert stream["sample_rate"] == "48000"
    else:
        assert (stream["width"], stream["height"]) == (64, 48)
    before = destination.read_bytes()
    with pytest.raises(FileExistsError):
        prepare_reference(original, destination)
    assert destination.read_bytes() == before
