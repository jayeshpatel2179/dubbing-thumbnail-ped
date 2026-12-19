"""External API calls: RapidAPI, Deepgram, OpenAI (SEO), ElevenLabs, Trello."""
import json
import logging
import time

import requests
from openai import OpenAI

import config

log = logging.getLogger(__name__)
openai_client = OpenAI(api_key=config.OPENAI_API_KEY)

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://rapidapi.com/",
}


# ---------------------------------------------------------------- RapidAPI ---
def get_youtube_audio(video_id: str, max_tries: int = 10) -> dict:
    """Returns {"link": mp3_url, "title": video_title}. Polls until ready
    (the n8n flow did: request -> wait 30s -> request again)."""
    headers = {"x-rapidapi-key": config.RAPIDAPI_KEY, "x-rapidapi-host": config.RAPIDAPI_HOST}
    for attempt in range(1, max_tries + 1):
        r = requests.get(f"https://{config.RAPIDAPI_HOST}/dl",
                         params={"id": video_id}, headers=headers, timeout=60)
        r.raise_for_status()
        data = r.json()
        status = data.get("status")
        log.info("RapidAPI attempt %s: status=%s", attempt, status)
        if status == "ok" and data.get("link"):
            return {"link": data["link"], "title": data.get("title", "")}
        if status == "fail":
            raise RuntimeError(f"RapidAPI failed: {data.get('msg')}")
        time.sleep(30)
    raise TimeoutError("RapidAPI did not return an audio link in time")


def download_audio(url: str) -> bytes:
    r = requests.get(url, headers=BROWSER_HEADERS, timeout=300, allow_redirects=True)
    r.raise_for_status()
    return r.content


# ---------------------------------------------------------------- Deepgram ---
def transcribe(audio: bytes) -> str:
    params = {"model": config.DEEPGRAM_MODEL, "smart_format": "true",
              "punctuate": "true", "diarize": "true"}
    if config.DEEPGRAM_LANGUAGE:
        params["language"] = config.DEEPGRAM_LANGUAGE
    else:
        params["detect_language"] = "true"
    r = requests.post("https://api.deepgram.com/v1/listen", params=params,
                      headers={"Authorization": f"Token {config.DEEPGRAM_API_KEY}",
                               "Content-Type": "audio/mpeg"},
                      data=audio, timeout=600)
    r.raise_for_status()
    return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"]


# ------------------------------------------------------------ OpenAI (SEO) ---
SEO_SYSTEM = ("You are a YouTube SEO expert. Always respond with ONLY a JSON object: "
              '{"title": "...", "description": "..."}. No markdown, no extra text.')


def generate_title_description(lang: str, original_title: str, transcript: str) -> dict:
    prompt = (
        f"Target language code: {lang}\n\n"
        f"Original YouTube title: {original_title}\n\n"
        f"Transcript:\n{transcript[:60000]}\n\n"
        "Using the information above, generate:\n"
        "1. title: a translation of the original YouTube title into the target language "
        "(catchy, max 100 characters).\n"
        "2. description: a detailed SEO-optimized YouTube description in the target language, "
        "with relevant keywords, short paragraphs and hashtags at the end.\n\n"
        "Write ONLY in the target language."
    )
    resp = openai_client.chat.completions.create(
        model=config.OPENAI_TEXT_MODEL,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SEO_SYSTEM},
                  {"role": "user", "content": prompt}],
    )
    data = json.loads(resp.choices[0].message.content)
    return {"title": data.get("title", ""), "description": data.get("description", "")}


# -------------------------------------------------------------- ElevenLabs ---
EL_BASE = "https://api.elevenlabs.io/v1/dubbing"


def _el_headers(api_key: str) -> dict:
    return {"xi-api-key": api_key}


def credits_left(api_key: str) -> int | None:
    """Remaining credits, or None if they can't be read (e.g. key lacks user_read)."""
    try:
        r = requests.get("https://api.elevenlabs.io/v1/user/subscription",
                         headers=_el_headers(api_key), timeout=10)
        r.raise_for_status()
        data = r.json()
        return data["character_limit"] - data["character_count"]
    except Exception as e:
        log.warning("Could not read ElevenLabs credits: %s", e)
        return None


def submit_dub(audio: bytes, target_lang: str, api_key: str) -> str:
    r = requests.post(EL_BASE, headers=_el_headers(api_key),
                      files={"file": ("audio.mp3", audio, "audio/mpeg")},
                      data={"target_lang": target_lang, "source_lang": "auto",
                            "num_speakers": "0", "watermark": "false",
                            "dubbed_foreground_tracks_format": "mp3"},
                      timeout=600)
    r.raise_for_status()
    return r.json()["dubbing_id"]


def wait_for_dub(dubbing_id: str, api_key: str) -> None:
    waited = 0
    while waited <= config.DUB_MAX_WAIT_SEC:
        time.sleep(config.DUB_POLL_INTERVAL_SEC)
        waited += config.DUB_POLL_INTERVAL_SEC
        r = requests.get(f"{EL_BASE}/{dubbing_id}", headers=_el_headers(api_key), timeout=60)
        r.raise_for_status()
        status = r.json().get("status")
        log.info("Dub %s status: %s (%ss)", dubbing_id, status, waited)
        if status == "dubbed":
            return
        if status == "failed":
            raise RuntimeError(f"ElevenLabs dubbing failed: {r.json().get('error')}")
    raise TimeoutError("ElevenLabs dubbing took too long")


def download_dub(dubbing_id: str, lang: str, api_key: str) -> bytes:
    r = requests.get(f"{EL_BASE}/{dubbing_id}/audio/{lang}", headers=_el_headers(api_key),
                     params={"format": "mp3"}, timeout=600)
    r.raise_for_status()
    return r.content


# ------------------------------------------------------------------ Trello ---
def create_trello_card(name: str, description: str, attachment_path: str | None = None) -> str:
    auth = {"key": config.TRELLO_API_KEY, "token": config.TRELLO_TOKEN}
    r = requests.post("https://api.trello.com/1/cards",
                      params={**auth, "idList": config.TRELLO_LIST_ID},
                      data={"name": name[:16384], "desc": description[:16384]}, timeout=60)
    r.raise_for_status()
    card = r.json()
    if attachment_path:
        with open(attachment_path, "rb") as f:
            requests.post(f"https://api.trello.com/1/cards/{card['id']}/attachments",
                          params={**auth, "setCover": "true"},
                          files={"file": f}, timeout=120).raise_for_status()
    return card.get("shortUrl", "")
