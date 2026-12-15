"""Tiny Telegram Bot API client (long polling) using requests."""
import logging
import requests

import config

log = logging.getLogger(__name__)
API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
FILE_API = f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}"
MAX_TEXT = 4096


def get_updates(offset: int | None, timeout: int = 50) -> list[dict]:
    params = {"timeout": timeout, "allowed_updates": '["message"]'}
    if offset is not None:
        params["offset"] = offset
    r = requests.get(f"{API}/getUpdates", params=params, timeout=timeout + 10)
    r.raise_for_status()
    return r.json().get("result", [])


def send_message(chat_id, text: str) -> None:
    # Telegram rejects messages longer than 4096 chars -> split them.
    for i in range(0, len(text), MAX_TEXT):
        requests.post(f"{API}/sendMessage",
                      data={"chat_id": chat_id, "text": text[i:i + MAX_TEXT]},
                      timeout=30).raise_for_status()


def send_audio(chat_id, path: str, title: str = "") -> None:
    with open(path, "rb") as f:
        requests.post(f"{API}/sendAudio",
                      data={"chat_id": chat_id, "title": title[:64]},
                      files={"audio": f}, timeout=300).raise_for_status()


def send_photo(chat_id, path: str, caption: str = "") -> None:
    with open(path, "rb") as f:
        requests.post(f"{API}/sendPhoto",
                      data={"chat_id": chat_id, "caption": caption[:1024]},
                      files={"photo": f}, timeout=120).raise_for_status()


def send_document(chat_id, path: str, caption: str = "") -> None:
    with open(path, "rb") as f:
        requests.post(f"{API}/sendDocument",
                      data={"chat_id": chat_id, "caption": caption[:1024]},
                      files={"document": f}, timeout=120).raise_for_status()


def download_file(file_id: str) -> bytes:
    r = requests.get(f"{API}/getFile", params={"file_id": file_id}, timeout=30)
    r.raise_for_status()
    file_path = r.json()["result"]["file_path"]
    r = requests.get(f"{FILE_API}/{file_path}", timeout=120)
    r.raise_for_status()
    return r.content
