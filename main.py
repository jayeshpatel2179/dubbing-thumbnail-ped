"""Telegram bot entry point.

Usage in Telegram:
  • Text:            https://youtu.be/VIDEO_ID (es)
  • Photo + caption: attach the thumbnail, caption = https://youtu.be/VIDEO_ID (es)
  • Thumbnail only:  attach the thumbnail, caption = (es)
"""
import logging
import threading
import time

import config
import pipeline
import telegram_client as tg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

HELP = (
    "Send a YouTube link with the target language code in brackets at the end:\n"
    "https://youtu.be/VIDEO_ID (es)\n\n"
    "To translate the thumbnail too, attach the thumbnail image and put the link + (es) "
    "in the caption. Send only a photo with caption (es) to translate just the thumbnail."
)


def _image_file_id(msg: dict) -> str | None:
    if msg.get("photo"):
        return msg["photo"][-1]["file_id"]  # largest size
    doc = msg.get("document")
    if doc and str(doc.get("mime_type", "")).startswith("image/"):
        return doc["file_id"]  # sent "as file" = uncompressed, best quality
    return None


def _worker(chat_id, video_id, lang, file_id):
    try:
        thumb = tg.download_file(file_id) if file_id else None
        pipeline.run_job(chat_id, video_id, lang, thumb)
    except Exception as e:
        log.exception("Job failed")
        try:
            tg.send_message(chat_id, f"❌ Failed: {e}")
        except Exception:
            pass


def handle(msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    if config.TELEGRAM_ALLOWED_CHAT_IDS and str(chat_id) not in config.TELEGRAM_ALLOWED_CHAT_IDS:
        return
    text = msg.get("text") or msg.get("caption") or ""
    if text.strip().startswith("/start") or text.strip().startswith("/help"):
        tg.send_message(chat_id, HELP)
        return

    video_id, lang = pipeline.parse_request(text)
    file_id = _image_file_id(msg)
    if not lang or not (video_id or file_id):
        tg.send_message(chat_id, "Could not read your request.\n\n" + HELP)
        return

    tg.send_message(chat_id, "Your data received wait for 5-10 min")
    threading.Thread(target=_worker, args=(chat_id, video_id, lang, file_id), daemon=True).start()


def main() -> None:
    hook = tg.requests.get(f"{tg.API}/getWebhookInfo", timeout=30).json().get("result", {}).get("url")
    if hook:
        log.error("This bot token has a webhook set (probably the n8n Telegram Trigger): %s\n"
                  "Deactivate the n8n workflow, or use a different bot token, then restart.", hook)
        return
    log.info("Bot started, waiting for messages...")
    offset = None
    while True:
        try:
            for upd in tg.get_updates(offset):
                offset = upd["update_id"] + 1
                if "message" in upd:
                    handle(upd["message"])
        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("Polling error, retrying in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
