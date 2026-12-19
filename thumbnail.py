"""Translates the text on a thumbnail into the target language.

Uses OpenAI's image edit model: it re-draws the same thumbnail, replacing
only the written text with its translation, and keeps faces, colors, layout
and font style.
"""
import base64
import io
import logging

import requests
from PIL import Image, ImageOps

import config
from services import openai_client

log = logging.getLogger(__name__)

LANG_NAMES = {
    "es": "Spanish", "en": "English", "hi": "Hindi", "fr": "French", "de": "German",
    "it": "Italian", "pt": "Portuguese", "ru": "Russian", "ja": "Japanese",
    "ko": "Korean", "zh": "Chinese", "ar": "Arabic", "tr": "Turkish", "id": "Indonesian",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "ta": "Tamil", "te": "Telugu",
    "bn": "Bengali", "mr": "Marathi", "ur": "Urdu", "vi": "Vietnamese", "fil": "Filipino",
}


def language_name(code: str) -> str:
    return LANG_NAMES.get(code.lower(), code)


def plan_sizes(w: int, h: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """(size to request from the model, final size), both in the source's own shape.

    Horizontal -> 1280 wide (16:9 gives 1280x720), vertical -> 1920 tall (9:16 gives 1080x1920).
    """
    ratio = min(max(w / h, 1 / 3), 3)  # the model accepts at most 3:1
    for standard in (16 / 9, 9 / 16):
        if abs(ratio / standard - 1) < 0.03:  # almost 16:9 / 9:16 -> make it exact
            ratio = standard
    gen_long, out_long = (1536, 1280) if ratio >= 1 else (2048, 1920)

    def size(long_side: int, step: int) -> tuple[int, int]:
        short = long_side * min(ratio, 1 / ratio)
        short = max(step, round(short / step) * step)
        return (long_side, short) if ratio >= 1 else (short, long_side)

    return size(gen_long, 16), size(out_long, 2)  # model needs multiples of 16


def fetch_youtube_thumbnail(video_id: str) -> bytes | None:
    for name in ("maxresdefault", "sddefault", "hqdefault"):
        r = requests.get(f"https://img.youtube.com/vi/{video_id}/{name}.jpg", timeout=30)
        if r.ok and len(r.content) > 2000:  # YouTube returns a tiny placeholder when missing
            if name == "maxresdefault":
                return r.content
            # The smaller versions are 4:3 with black bars -> cut back to 16:9
            img = Image.open(io.BytesIO(r.content)).convert("RGB")
            buf = io.BytesIO()
            ImageOps.fit(img, (img.width, round(img.width * 9 / 16))).save(buf, format="PNG")
            return buf.getvalue()
    return None


def translate_thumbnail(image_bytes: bytes, lang: str) -> tuple[bytes, str]:
    """Returns (image_bytes, extension) of the thumbnail with its text translated, in its original shape."""
    target = language_name(lang)

    # Normalise input to PNG for the API
    src = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    gen_size, out_size = plan_sizes(*src.size)
    buf = io.BytesIO()
    src.save(buf, format="PNG")
    buf.seek(0)
    buf.name = "thumbnail.png"

    prompt = (
        f"This is a YouTube thumbnail. Translate EVERY piece of written text on it into {target}. "
        f"Replace the original text with the {target} translation in exactly the same position, "
        "with the same font style, weight, size, color, outline, shadow and effects. "
        "Keep everything else IDENTICAL: people, faces, expressions, objects, background, "
        "colors, composition and aspect ratio. Do not add or remove any elements. "
        "Keep the translation short and punchy like a YouTube thumbnail, with correct spelling "
        f"and accents in {target}. Do not translate brand names or logos."
    )

    resp = openai_client.images.edit(
        model=config.OPENAI_IMAGE_MODEL,
        image=buf,
        prompt=prompt,
        size=f"{gen_size[0]}x{gen_size[1]}",
        quality=config.OPENAI_IMAGE_QUALITY,
    )
    out = Image.open(io.BytesIO(base64.b64decode(resp.data[0].b64_json))).convert("RGB")
    out = ImageOps.fit(out, out_size, Image.LANCZOS)  # scales without ever stretching

    result = io.BytesIO()
    out.save(result, format="PNG", optimize=True)
    ext = "png"
    # YouTube limit is 2 MB -> fall back to JPEG if PNG is too big
    if result.tell() > 2 * 1024 * 1024:
        result = io.BytesIO()
        out.save(result, format="JPEG", quality=92)
        ext = "jpg"
    return result.getvalue(), ext
