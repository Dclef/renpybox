"""Agent 看图前的图片准备。策略在这里冻结，调用方只拿到不可变结果。"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps


INPUT_MAX_BYTES = 20 * 1024 * 1024
OUTPUT_MAX_BYTES = 1024 * 1024
MAX_EDGE = 1568
QUALITY = 85
MAX_IMAGES_PER_MESSAGE = 4
IMAGE_CHARS_FOR_BUDGET = 1000

_IMAGE_ERROR_TEXT = {
    "IMAGE_INPUT_TOO_LARGE": "图片为空或超过 20MB。",
    "UNSUPPORTED_IMAGE": "不支持的图片格式。",
    "IMAGE_DECODE_FAILED": "图片解码失败。",
    "IMAGE_ENCODE_TOO_LARGE": "图片压缩后仍然超过 1MB。",
}


class ImageError(Exception):
    """图片准备失败。``code`` 给调用方分支，``str()`` 是内部中文说明。"""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(_IMAGE_ERROR_TEXT.get(code, code))


@dataclass(frozen=True)
class AgentImage:
    """一次准备的固定结果。进入会话后按值持有，不再指向任何缓存。"""

    data_url: str
    mime_type: str
    data: str
    width: int
    height: int
    original_width: int
    original_height: int
    name: str
    ref: str = ""

    def openai_part(self) -> dict[str, Any]:
        return {"type": "image_url", "image_url": {"url": self.data_url}}

    def anthropic_part(self) -> dict[str, Any]:
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": self.mime_type,
                "data": self.data,
            },
        }

    def google_part(self) -> Any:
        try:
            from google.genai import types

            return types.Part.from_bytes(
                data=base64.b64decode(self.data),
                mime_type=self.mime_type,
            )
        except Exception:
            return {"inline_data": {"mime_type": self.mime_type, "data": self.data}}


def read_image_head(raw: bytes) -> str | None:
    """用魔数判断格式。认不出就返回 None，不要交给解码器试开。"""

    if not isinstance(raw, (bytes, bytearray)):
        return None
    data = bytes(raw)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"BM"):
        return "bmp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def prepare_image(raw: bytes, *, name: str = "") -> AgentImage:
    """把原始字节收成一张 webp。空输入、超限、无法解码都抛 ``ImageError``。"""

    if not raw or len(raw) > INPUT_MAX_BYTES:
        raise ImageError("IMAGE_INPUT_TOO_LARGE")
    if read_image_head(raw) is None:
        raise ImageError("UNSUPPORTED_IMAGE")
    try:
        image, original_width, original_height = _decode_image(raw)
    except ImageError:
        raise
    except Exception as exc:
        raise ImageError("IMAGE_DECODE_FAILED") from exc
    encoded = _encode_within_limit(image)
    payload = base64.b64encode(encoded).decode("ascii")
    width, height = image.size
    return AgentImage(
        data_url=f"data:image/webp;base64,{payload}",
        mime_type="image/webp",
        data=payload,
        width=width,
        height=height,
        original_width=original_width,
        original_height=original_height,
        name=name,
    )


def prepare_image_file(path: Path, *, name: str = "") -> AgentImage:
    file_path = Path(path)
    return prepare_image(file_path.read_bytes(), name=name or file_path.name)


def _decode_image(raw: bytes) -> tuple[Image.Image, int, int]:
    with Image.open(io.BytesIO(raw)) as opened:
        try:
            opened.seek(0)
        except EOFError:
            pass
        frame = opened.copy()
    oriented = ImageOps.exif_transpose(frame) or frame
    original_width, original_height = oriented.size
    has_alpha = oriented.mode in {"RGBA", "LA", "PA"} or (
        oriented.mode == "P" and "transparency" in oriented.info
    )
    image = oriented.convert("RGBA" if has_alpha else "RGB")
    if max(original_width, original_height) > MAX_EDGE:
        scale = MAX_EDGE / float(max(original_width, original_height))
        image = image.resize(
            (
                max(1, int(round(original_width * scale))),
                max(1, int(round(original_height * scale))),
            ),
            Image.Resampling.LANCZOS,
        )
    return image, original_width, original_height


def _encode_within_limit(image: Image.Image) -> bytes:
    encoded = b""
    for quality in (QUALITY, 70, 55, 40):
        buffer = io.BytesIO()
        image.save(buffer, format="WEBP", quality=quality, method=6)
        encoded = buffer.getvalue()
        if len(encoded) <= OUTPUT_MAX_BYTES:
            return encoded
    raise ImageError("IMAGE_ENCODE_TOO_LARGE")
