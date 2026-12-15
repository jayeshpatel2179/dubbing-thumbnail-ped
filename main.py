"""Telegram bot entry point.

Usage in Telegram:
  1. Send a YouTube link (optionally attach the thumbnail with the link as caption),
     or just a thumbnail photo.
  2. Tap a language button: French / Portuguese / Spanish.
  3. The job starts.

Shortcut: add the code at the end, e.g. "https://youtu.be/VIDEO_ID (es)", to skip the buttons.
"""
import logging
import threading
import time

import config
import pipeline
import telegram_client as tg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

# Languages offered as buttons: (code sent to ElevenLabs, button label)
LANGUAGES = [
    ("fr", "🇫🇷 French"),
    ("pt", "🇵🇹 Portuguese"),
    ("es", "🇪🇸 Spanish"),
]
LANG_LABELS = dict(LANGUAGES)

HELP = (
    "Send a YouTube link and choose a language: French, Portuguese or Spanish.\n\n"
    "To translate the thumbnail too, attach the thumbnail image and put the link in the caption. "
    "Send only a photo to translate just the thumbnail."
)

# Requests waiting for a language choice: prompt message_id -> request
_pending: dict[int, dict] = {}
_pending_lock = threading.Lock()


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


def _start_job(chat_id, video_id, lang, file_id) -> None:
    tg.send_message(chat_id, "Your data received wait for 5-10 min")
    threading.Thread(target=_worker, args=(chat_id, video_id, lang, file_id), daemon=True).start()


def _allowed(chat_id) -> bool:
    return not config.TELEGRAM_ALLOWED_CHAT_IDS or str(chat_id) in config.TELEGRAM_ALLOWED_CHAT_IDS


def handle_message(msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    if not _allowed(chat_id):
        return
    text = msg.get("text") or msg.get("caption") or ""
    if text.strip().startswith(("/start", "/help")):
        tg.send_message(chat_id, HELP)
        return

    video_id, lang = pipeline.parse_request(text)
    file_id = _image_file_id(msg)
    if not (video_id or file_id):
        tg.send_message(chat_id, "Could not find a YouTube link or thumbnail.\n\n" + HELP)
        return

    if lang:  # shortcut "(es)" given -> no need to ask
        _start_job(chat_id, video_id, lang, file_id)
        return

    what = "video" if video_id else "thumbnail"
    if video_id and file_id:
        what = "video + thumbnail"
    prompt = tg.send_buttons(chat_id, f"Got your {what}. Choose the language:",
                             [[(label, f"lang:{code}") for code, label in LANGUAGES]])
    with _pending_lock:
        _pending[prompt["message_id"]] = {"video_id": video_id, "file_id": file_id}


def handle_callback(cb: dict) -> None:
    msg = cb.get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    data = cb.get("data", "")
    if not chat_id or not _allowed(chat_id) or not data.startswith("lang:"):
        tg.answer_callback(cb["id"])
        return
    lang = data.split(":", 1)[1]
    with _pending_lock:
        req = _pending.pop(msg["message_id"], None)
    if req is None:  # already chosen, or bot restarted since the buttons were sent
        tg.answer_callback(cb["id"], "This request expired, please send the link again.")
        return
    tg.answer_callback(cb["id"], LANG_LABELS.get(lang, lang))
    tg.edit_message_text(chat_id, msg["message_id"], f"Language: {LANG_LABELS.get(lang, lang)}")
    _start_job(chat_id, req["video_id"], lang, req["file_id"])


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
                try:
                    if "message" in upd:
                        handle_message(upd["message"])
                    elif "callback_query" in upd:
                        handle_callback(upd["callback_query"])
                except Exception:
                    log.exception("Failed to handle update")
        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("Polling error, retrying in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
