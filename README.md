# YouTube → ElevenLabs Dub → Trello (+ Thumbnail Translation)

Python version of the n8n workflow `YouTube → ElevenLabs Dub → Trello.json`, with one new step: translating the text on the thumbnail.

## Setup
```
python -m pip install -r requirements.txt
copy .env.example .env      # then fill in your keys
python main.py
```

## How to use it in Telegram
| Send | Result |
|---|---|
| `https://youtu.be/VIDEO_ID (es)` | Dubbed audio, title and description, a Trello card, and the video's YouTube thumbnail translated |
| **Photo** + caption `https://youtu.be/VIDEO_ID (es)` | Same, but it translates *your* thumbnail |
| **Photo** + caption `(es)` | Thumbnail only |

Tip: send the thumbnail **as a file** (not compressed) for the best quality.

## Flow
1. Telegram message → "Your data received wait for 5-10 min"
2. Thumbnail → OpenAI `gpt-image-2.6-flare` redraws it with the text in the target language → 1280x720 sent back
3. RapidAPI (youtube-mp36) → mp3 link (polls until ready) → download
4. Deepgram → transcript
5. OpenAI → translated title + SEO description (JSON)
6. ElevenLabs → submit dub → poll every 150 s → download dubbed mp3
7. Trello card (title, description, translated thumbnail as cover)
8. Telegram ← dubbed audio + title/description

Each job's files are saved in `output/<timestamp>_<videoid>_<lang>/`.

## Files
- `config.py`: reads `.env`
- `main.py`: Telegram polling bot; each request runs in its own thread
- `pipeline.py`: the flow
- `services.py`: RapidAPI, Deepgram, OpenAI, ElevenLabs, Trello
- `thumbnail.py`: thumbnail text translation
- `telegram_client.py`: Telegram Bot API helpers
