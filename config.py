"""Loads every setting from the .env file (or the real environment)."""
import os
from dotenv import load_dotenv

load_dotenv()


def _req(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (set it in .env)")
    return value


def _opt(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# --- Telegram ---------------------------------------------------------------
TELEGRAM_BOT_TOKEN = _req("TELEGRAM_BOT_TOKEN")
# Optional: comma-separated chat ids allowed to use the bot (empty = anyone)
TELEGRAM_ALLOWED_CHAT_IDS = {c.strip() for c in _opt("TELEGRAM_ALLOWED_CHAT_IDS").split(",") if c.strip()}

# --- RapidAPI (youtube-mp36) -------------------------------------------------
RAPIDAPI_KEY = _req("RAPIDAPI_KEY")
RAPIDAPI_HOST = _opt("RAPIDAPI_HOST", "youtube-mp36.p.rapidapi.com")

# --- Deepgram -----------------------------------------------------------------
DEEPGRAM_API_KEY = _req("DEEPGRAM_API_KEY")
DEEPGRAM_MODEL = _opt("DEEPGRAM_MODEL", "nova-2")
# Language of the ORIGINAL video (e.g. hi, en). Empty = auto-detect.
DEEPGRAM_LANGUAGE = _opt("DEEPGRAM_LANGUAGE", "hi")

# --- OpenAI -------------------------------------------------------------------
OPENAI_API_KEY = _req("OPENAI_API_KEY")
OPENAI_TEXT_MODEL = _opt("OPENAI_TEXT_MODEL", "gpt-4.1")
OPENAI_IMAGE_MODEL = _opt("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare")
OPENAI_IMAGE_QUALITY = _opt("OPENAI_IMAGE_QUALITY", "high")

# --- ElevenLabs ---------------------------------------------------------------


def _elevenlabs_accounts() -> list[dict]:
    """Reads ELEVENLABS_ACCOUNT_<n>_NAME / _KEY for n = 1..20.
    Falls back to the single ELEVENLABS_API_KEY if no numbered account is set."""
    accounts = []
    for n in range(1, 21):
        key = _opt(f"ELEVENLABS_ACCOUNT_{n}_KEY")
        if key:
            accounts.append({"name": _opt(f"ELEVENLABS_ACCOUNT_{n}_NAME") or f"Account {n}", "key": key})
    return accounts or [{"name": "Default", "key": _req("ELEVENLABS_API_KEY")}]


ELEVENLABS_ACCOUNTS = _elevenlabs_accounts()
DUB_POLL_INTERVAL_SEC = int(_opt("DUB_POLL_INTERVAL_SEC", "150"))
DUB_MAX_WAIT_SEC = int(_opt("DUB_MAX_WAIT_SEC", "3600"))

# --- Trello -------------------------------------------------------------------
TRELLO_API_KEY = _req("TRELLO_API_KEY")
TRELLO_TOKEN = _req("TRELLO_TOKEN")
TRELLO_LIST_ID = _req("TRELLO_LIST_ID")

# --- Thumbnail ----------------------------------------------------------------
# If the user sends a YouTube link WITHOUT attaching a thumbnail, fetch the
# video's own thumbnail from YouTube and translate it anyway (true/false).
THUMBNAIL_FROM_YOUTUBE_IF_MISSING = _opt("THUMBNAIL_FROM_YOUTUBE_IF_MISSING", "true").lower() == "true"
THUMBNAIL_OUTPUT_SIZE = (1280, 720)  # YouTube recommended size

# --- Misc ---------------------------------------------------------------------
WORK_DIR = _opt("WORK_DIR", "output")
