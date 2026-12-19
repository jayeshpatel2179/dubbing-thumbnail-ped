"""The full flow (same order as the n8n workflow, plus thumbnail translation).

Telegram message -> ack -> [thumbnail translate] -> RapidAPI mp3 -> download ->
Deepgram transcript -> OpenAI title/description -> ElevenLabs dub -> poll ->
Trello card -> send dubbed audio + title/description (+ thumbnail) to Telegram
"""
import logging
import os
import re
import time

import config
import services
import telegram_client as tg
import thumbnail

log = logging.getLogger(__name__)

VIDEO_ID_RE = re.compile(r"(?:youtu\.be/|v=|shorts/|embed/)([a-zA-Z0-9_-]{11})")
LANG_RE = re.compile(r"\(([A-Za-z-]+)\)\s*$")


def parse_request(text: str) -> tuple[str | None, str | None]:
    """'https://youtu.be/XXXX (es)' -> ('XXXX', 'es')"""
    text = (text or "").strip()
    vid = VIDEO_ID_RE.search(text)
    lang = LANG_RE.search(text)
    return (vid.group(1) if vid else None, lang.group(1).lower() if lang else None)


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name)[:60] or "video"


def credits_message(name: str, before: int | None, after: int | None) -> str:
    """Summary sent at the end of a job. `used` is the balance difference, so it also
    includes anything else that spent credits on the same account during the dub."""
    lines = [f"💳 ElevenLabs account: {name}"]
    if after is None:
        lines.append("Could not read the credit balance.")
        return "\n".join(lines)
    if before is not None and before >= after:  # before < after = monthly reset happened mid-job
        lines.append(f"Used for this dub: {before - after:,} credits")
    lines.append(f"Credits left: {after:,}")
    return "\n".join(lines)


def run_job(chat_id, video_id: str | None, lang: str, thumb_bytes: bytes | None,
            account: dict | None = None) -> None:
    """account = the chosen entry of config.ELEVENLABS_ACCOUNTS (None for thumbnail-only jobs)."""
    job_dir = os.path.join(config.WORK_DIR, f"{int(time.time())}_{video_id or 'thumb'}_{lang}")
    os.makedirs(job_dir, exist_ok=True)

    # ---------- 1. Thumbnail (independent: a failure here won't stop the dub) ----------
    thumb_path = None
    try:
        if thumb_bytes is None and video_id and config.THUMBNAIL_FROM_YOUTUBE_IF_MISSING:
            thumb_bytes = thumbnail.fetch_youtube_thumbnail(video_id)
        if thumb_bytes:
            tg.send_message(chat_id, f"🖼 Translating thumbnail text to {thumbnail.language_name(lang)}...")
            with open(os.path.join(job_dir, "thumbnail_original.jpg"), "wb") as f:
                f.write(thumb_bytes)
            data, ext = thumbnail.translate_thumbnail(thumb_bytes, lang)
            thumb_path = os.path.join(job_dir, f"thumbnail_{lang}.{ext}")
            with open(thumb_path, "wb") as f:
                f.write(data)
            tg.send_photo(chat_id, thumb_path, caption=f"Thumbnail ({lang})")
            tg.send_document(chat_id, thumb_path, caption="Full-quality file for YouTube upload")
    except Exception as e:
        log.exception("Thumbnail failed")
        tg.send_message(chat_id, f"⚠️ Thumbnail translation failed: {e}")

    if not video_id:
        return  # thumbnail-only request

    # ---------- 2. Audio from YouTube ----------
    info = services.get_youtube_audio(video_id)
    original_title = info["title"]
    audio = services.download_audio(info["link"])
    with open(os.path.join(job_dir, "original.mp3"), "wb") as f:
        f.write(audio)
    log.info("Downloaded audio: %s (%d bytes)", original_title, len(audio))

    # ---------- 3. Transcript ----------
    transcript = services.transcribe(audio)
    with open(os.path.join(job_dir, "transcript.txt"), "w", encoding="utf-8") as f:
        f.write(transcript)

    # ---------- 4. SEO title + description ----------
    seo = services.generate_title_description(lang, original_title, transcript)
    seo_text = f"Title - {seo['title']}\n\nDescription - {seo['description']}"
    with open(os.path.join(job_dir, "seo.txt"), "w", encoding="utf-8") as f:
        f.write(seo_text)

    # ---------- 5. ElevenLabs dubbing ----------
    tg.send_message(chat_id, "🎙 Dubbing started, this takes a few minutes...")
    account = account or config.ELEVENLABS_ACCOUNTS[0]
    log.info("Dubbing with ElevenLabs account: %s", account["name"])
    # A dub can only be read back by the account that created it -> same key for all 3 calls
    credits_before = services.credits_left(account["key"])
    dubbing_id = services.submit_dub(audio, lang, account["key"])
    services.wait_for_dub(dubbing_id, account["key"])
    dubbed = services.download_dub(dubbing_id, lang, account["key"])
    dub_path = os.path.join(job_dir, f"{_safe(seo['title'] or original_title)}_{lang}.mp3")
    with open(dub_path, "wb") as f:
        f.write(dubbed)

    # ---------- 6. Trello card ----------
    try:
        card_url = services.create_trello_card(original_title, seo_text, thumb_path)
        log.info("Trello card: %s", card_url)
    except Exception as e:
        log.exception("Trello failed")
        tg.send_message(chat_id, f"⚠️ Trello card failed: {e}")

    # ---------- 7. Send results ----------
    tg.send_audio(chat_id, dub_path, title=seo["title"] or original_title)
    tg.send_message(chat_id, seo_text)

    # ---------- 8. Credits used / left ----------
    credits_after = services.credits_left(account["key"])
    tg.send_message(chat_id, credits_message(account["name"], credits_before, credits_after))
    log.info("Job done -> %s", job_dir)
