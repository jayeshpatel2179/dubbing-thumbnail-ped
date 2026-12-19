"""Telegram bot entry point.

Usage in Telegram:
  1. Send a YouTube link (optionally attach the thumbnail with the link as caption),
     or just a thumbnail photo.
  2. Tap a language button: French / Portuguese / Spanish.
  3. Tap the ElevenLabs account to dub with (skipped for thumbnail-only requests).
  4. The job starts.

Shortcut: add the code at the end, e.g. "https://youtu.be/VIDEO_ID (es)", to skip the language buttons.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import config
import pipeline
import services
import telegram_client as tg



class _RedactingFormatter(logging.Formatter):
    """Hides API keys in logs (request errors contain the full URL, including tokens)."""
    SECRETS = [s for s in (config.TELEGRAM_BOT_TOKEN, config.TRELLO_API_KEY, config.TRELLO_TOKEN,
                           config.RAPIDAPI_KEY, config.DEEPGRAM_API_KEY, config.OPENAI_API_KEY,
                           *(a["key"] for a in config.ELEVENLABS_ACCOUNTS)) if s]

    def format(self, record):
        text = super().format(record)
        for secret in self.SECRETS:
            text = text.replace(secret, "***")
        return text


_handler = logging.StreamHandler()
_handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_handler])
log = logging.getLogger("bot")

# Languages offered as buttons: (code sent to ElevenLabs, button label)
LANGUAGES = [
    ("fr", "🇫🇷 French"),
    ("pt", "🇵🇹 Portuguese"),
    ("es", "🇪🇸 Spanish"),
]
LANG_LABELS = dict(LANGUAGES)

HELP = (
    "Send a YouTube link and choose a language (French, Portuguese or Spanish), "
    "then choose the ElevenLabs account to dub with.\n\n"
    "To translate the thumbnail too, attach the thumbnail image and put the link in the caption. "
    "Send only a photo to translate just the thumbnail."
)

# Requests waiting for a button tap: (chat_id, prompt message_id) -> {video_id, file_id, lang}
_pending: dict[tuple, dict] = {}


def _image_file_id(msg: dict) -> str | None:
    if msg.get("photo"):
        return msg["photo"][-1]["file_id"]  # largest size
    doc = msg.get("document")
    if doc and str(doc.get("mime_type", "")).startswith("image/"):
        return doc["file_id"]  # sent "as file" = uncompressed, best quality
    return None


def _worker(chat_id, video_id, lang, file_id, account):
    try:
        thumb = tg.download_file(file_id) if file_id else None
        pipeline.run_job(chat_id, video_id, lang, thumb, account)
    except Exception as e:
        log.exception("Job failed")
        try:
            tg.send_message(chat_id, f"❌ Failed: {e}")
        except Exception:
            pass


def _start_job(chat_id, video_id, lang, file_id, account=None) -> None:
    tg.send_message(chat_id, "Your data received wait for 5-10 min")
    threading.Thread(target=_worker, args=(chat_id, video_id, lang, file_id, account), daemon=True).start()


def _account_buttons() -> list[list[tuple[str, str]]]:
    """One button per ElevenLabs account, showing its remaining credits."""
    accounts = config.ELEVENLABS_ACCOUNTS
    with ThreadPoolExecutor(len(accounts)) as pool:
        credits = list(pool.map(lambda a: services.credits_left(a["key"]), accounts))
    return [[(a["name"] if c is None else f"{a['name']} ({c:,} left)", f"acc:{i}")]
            for i, (a, c) in enumerate(zip(accounts, credits))]


def _needs_account(video_id) -> bool:
    return bool(video_id) and len(config.ELEVENLABS_ACCOUNTS) > 1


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

    if lang:  # shortcut "(es)" given -> no need to ask for the language
        if not _needs_account(video_id):
            _start_job(chat_id, video_id, lang, file_id)
            return
        prompt = tg.send_buttons(chat_id, f"Language: {LANG_LABELS.get(lang, lang)}\n"
                                          "Choose the ElevenLabs account:", _account_buttons())
    else:
        what = "video" if video_id else "thumbnail"
        if video_id and file_id:
            what = "video + thumbnail"
        prompt = tg.send_buttons(chat_id, f"Got your {what}. Choose the language:",
                                 [[(label, f"lang:{code}") for code, label in LANGUAGES]])
    _pending[(chat_id, prompt["message_id"])] = {"video_id": video_id, "file_id": file_id, "lang": lang}


def handle_callback(cb: dict) -> None:
    msg = cb.get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    kind, _, value = cb.get("data", "").partition(":")
    if not chat_id or not _allowed(chat_id) or kind not in ("lang", "acc"):
        tg.answer_callback(cb["id"])
        return
    message_id = msg["message_id"]
    req = _pending.get((chat_id, message_id))
    if req is None:  # already started, or bot restarted since the buttons were sent
        tg.answer_callback(cb["id"], "This request expired, please send the link again.")
        return
    if (kind == "lang") != (req["lang"] is None):  # late second tap on the previous buttons
        tg.answer_callback(cb["id"])
        return

    if kind == "lang":
        label = LANG_LABELS.get(value, value)
        tg.answer_callback(cb["id"], label)
        if _needs_account(req["video_id"]):
            tg.edit_message_text(chat_id, message_id,
                                 f"Language: {label}\nChoose the ElevenLabs account:", _account_buttons())
            req["lang"] = value
            return
        req["lang"], account, summary = value, None, f"Language: {label}"
    else:
        account = config.ELEVENLABS_ACCOUNTS[int(value)]
        tg.answer_callback(cb["id"], account["name"])
        summary = f"Language: {LANG_LABELS.get(req['lang'], req['lang'])}\nAccount: {account['name']}"

    del _pending[(chat_id, message_id)]
    try:
        tg.edit_message_text(chat_id, message_id, summary)
    except Exception:  # cosmetic only, still start the job
        log.exception("Could not update the prompt message")
    _start_job(chat_id, req["video_id"], req["lang"], req["file_id"], account)


def main() -> None:
    hook = tg.requests.get(f"{tg.API}/getWebhookInfo", timeout=30).json().get("result", {}).get("url")
    if hook:
        log.error("This bot token has a webhook set (probably the n8n Telegram Trigger): %s\n"
                  "Deactivate the n8n workflow, or use a different bot token, then restart.", hook)
        return
    log.info("ElevenLabs accounts: %s", ", ".join(a["name"] for a in config.ELEVENLABS_ACCOUNTS))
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
