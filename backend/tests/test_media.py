import subprocess

from app import media
from PIL import Image, ImageDraw, ImageFont


def test_ocr_and_descriptors():
    image = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(image).text(
        (20, 40),
        "AVENIDA PAULISTA 1337",
        font=ImageFont.truetype("DejaVuSans.ttf", 55),
        fill="black",
    )
    data = media.jpeg(image)
    assert media.signature(data) == "image"
    assert "PAULISTA" in media.ocr(data)
    assert media.compare(data, data) > 0.9
    assert len(media.descriptor(data)["embedding"]) > 100


def test_scene_selection(tmp_path):
    path = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=224x224:d=1:r=5",
            "-f",
            "lavfi",
            "-i",
            "color=white:s=224x224:d=1:r=5",
            "-filter_complex",
            "concat=n=2:v=1:a=0",
            "-c:v",
            "mpeg4",
            str(path),
        ],
        check=True,
    )
    assert media.signature(path.read_bytes()) == "video"
    frames, _, audio = media.decode(path, "video", 3)
    assert len(frames) == 2 and audio is None
    assert not list(tmp_path.glob("*.jpg"))
