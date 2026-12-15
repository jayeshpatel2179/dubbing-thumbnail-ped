"""Translates the text on a thumbnail into the target language.

Uses OpenAI's image edit model: it re-draws the same thumbnail, replacing
only the written text with its translation, and keeps faces, colors, layout
and font style.
"""
import base64
import io
import logging

import requests
from PIL import Image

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


def fetch_youtube_thumbnail(video_id: str) -> bytes | None:
    for name in ("maxresdefault", "sddefault", "hqdefault"):
        r = requests.get(f"https://img.youtube.com/vi/{video_id}/{name}.jpg", timeout=30)
        if r.ok and len(r.content) > 2000:  # YouTube returns a tiny placeholder when missing
            return r.content
    return None


def translate_thumbnail(image_bytes: bytes, lang: str) -> tuple[bytes, str]:
    """Returns (image_bytes, extension) of the 1280x720 thumbnail with its text translated."""
    target = language_name(lang)

    # Normalise input to PNG for the API
    src = Image.open(io.BytesIO(image_bytes)).convert("RGB")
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
        size="1536x1024",
        quality=config.OPENAI_IMAGE_QUALITY,
    )
    out = Image.open(io.BytesIO(base64.b64decode(resp.data[0].b64_json))).convert("RGB")
    out = out.resize(config.THUMBNAIL_OUTPUT_SIZE, Image.LANCZOS)

    result = io.BytesIO()
    out.save(result, format="PNG", optimize=True)
    ext = "png"
    # YouTube limit is 2 MB -> fall back to JPEG if PNG is too big
    if result.tell() > 2 * 1024 * 1024:
        result = io.BytesIO()
        out.save(result, format="JPEG", quality=92)
        ext = "jpg"
    return result.getvalue(), ext
