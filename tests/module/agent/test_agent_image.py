import base64
import io
import sys

import pytest
from PIL import Image

from module.Agent.AgentImage import (
    INPUT_MAX_BYTES,
    ImageError,
    prepare_image,
    prepare_image_file,
    read_image_head,
)


def _png(mode: str, size: tuple[int, int], color) -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_read_image_head_recognizes_five_magics_and_rejects_unknown() -> None:
    assert read_image_head(b"\x89PNG\r\n\x1a\n" + b"rest") == "png"
    assert read_image_head(b"\xff\xd8\xff\xe0rest") == "jpeg"
    assert read_image_head(b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP") == "webp"
    assert read_image_head(b"BM" + b"rest") == "bmp"
    assert read_image_head(b"GIF87a") == "gif"
    assert read_image_head(b"GIF89a") == "gif"
    assert read_image_head(b"not an image") is None
    assert read_image_head(b"") is None
    assert read_image_head(b"II*\x00not-a-png") is None


def test_prepare_image_scales_long_edge_to_1568() -> None:
    image = prepare_image(_png("RGB", (2000, 1000), (10, 20, 30)), name="wide.png")

    assert (image.width, image.height) == (1568, 784)
    assert (image.original_width, image.original_height) == (2000, 1000)
    assert image.mime_type == "image/webp"
    assert image.name == "wide.png"
    assert image.data_url.startswith("data:image/webp;base64,")


def test_prepare_image_keeps_alpha_and_takes_gif_first_frame() -> None:
    transparent = prepare_image(_png("RGBA", (8, 8), (1, 2, 3, 0)))
    opened = Image.open(io.BytesIO(base64.b64decode(transparent.data)))
    assert "A" in opened.mode
    assert opened.getpixel((0, 0))[3] == 0

    first = Image.new("RGB", (4, 4), (255, 0, 0))
    second = Image.new("RGB", (4, 4), (0, 0, 255))
    gif = io.BytesIO()
    first.save(gif, format="GIF", save_all=True, append_images=[second], duration=80, loop=0)
    prepared = prepare_image(gif.getvalue(), name="anim.gif")
    pixel = Image.open(io.BytesIO(base64.b64decode(prepared.data))).convert("RGB").getpixel((0, 0))
    assert pixel[0] > 200
    assert pixel[2] < 40


def test_prepare_image_rejects_empty_oversized_and_undecodable_bytes() -> None:
    with pytest.raises(ImageError) as empty:
        prepare_image(b"")
    assert empty.value.code == "IMAGE_INPUT_TOO_LARGE"
    assert "20MB" in str(empty.value)

    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * INPUT_MAX_BYTES
    with pytest.raises(ImageError) as too_big:
        prepare_image(oversized)
    assert too_big.value.code == "IMAGE_INPUT_TOO_LARGE"

    with pytest.raises(ImageError) as unsupported:
        prepare_image(b"this is not an image at all")
    assert unsupported.value.code == "UNSUPPORTED_IMAGE"

    with pytest.raises(ImageError) as broken:
        prepare_image(b"\x89PNG\r\n\x1a\nnot-really-png")
    assert broken.value.code == "IMAGE_DECODE_FAILED"
    assert "解码" in str(broken.value)


def test_prepare_image_file_uses_filename(tmp_path) -> None:
    path = tmp_path / "icon.png"
    path.write_bytes(_png("RGB", (3, 5), (9, 9, 9)))

    image = prepare_image_file(path)

    assert image.name == "icon.png"
    assert (image.width, image.height) == (3, 5)


def test_vendor_parts_and_google_import_fallback(monkeypatch) -> None:
    image = prepare_image(_png("RGB", (2, 2), (4, 5, 6)), name="dot.png")

    assert image.openai_part() == {
        "type": "image_url",
        "image_url": {"url": image.data_url},
    }
    assert image.anthropic_part() == {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/webp",
            "data": image.data,
        },
    }

    monkeypatch.setitem(sys.modules, "google.genai", None)
    assert image.google_part() == {
        "inline_data": {"mime_type": "image/webp", "data": image.data},
    }
