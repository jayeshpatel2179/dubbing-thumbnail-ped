# YouTube → ElevenLabs Dub → Trello (+ Thumbnail Translation)

Python version of the n8n workflow `YouTube → ElevenLabs Dub → Trello.json`, with one new step: translating the text on the thumbnail.

## Setup
```
python -m pip install -r requirements.txt
copy .env.example .env      # then fill in your keys
python main.py
```

## How to use it in Telegram
1. Send a YouTube link, e.g. `https://youtu.be/VIDEO_ID`. To translate your own thumbnail, attach the image and put the link in the caption. Send only a photo to translate just the thumbnail.
2. The bot shows three buttons: **🇫🇷 French**, **🇵🇹 Portuguese** and **🇪🇸 Spanish**. Tap one.
3. The bot shows your ElevenLabs accounts with the credits left on each. Tap the one to dub with. (Skipped for thumbnail-only requests, or if only one account is set.)
4. The job starts. You get the thumbnail first, then the dubbed audio and the title and description.

Shortcut: end the message with the code (`(fr)`, `(pt)` or `(es)`) to skip the language buttons.

Accounts are set in `.env` as `ELEVENLABS_ACCOUNT_1_NAME` / `ELEVENLABS_ACCOUNT_1_KEY`, then `_2_`, `_3_` and so on. Restart the bot after changing them.

Tip: send the thumbnail **as a file** (not compressed) for the best quality.

## Flow
1. Telegram message → "Your data received wait for 5-10 min"
2. Thumbnail → OpenAI `gpt-image-2.6-flare` redraws it with the text in the target language → sent back in the same shape (1280x720 horizontal, 1080x1920 vertical)
3. RapidAPI (youtube-mp36) → mp3 link (polls until ready) → download
4. Deepgram → transcript
5. OpenAI → translated title + SEO description (JSON)
6. ElevenLabs → submit dub → poll every 150 s → download dubbed mp3
7. Trello card (title, description, translated thumbnail as cover)
8. Telegram ← dubbed audio + title/description
9. Telegram ← ElevenLabs credits used for this dub and credits left

Each job's files are saved in `output/<timestamp>_<videoid>_<lang>/`.

## Files
- `config.py`: reads `.env`
- `main.py`: Telegram polling bot; each request runs in its own thread
- `pipeline.py`: the flow
- `services.py`: RapidAPI, Deepgram, OpenAI, ElevenLabs, Trello
- `thumbnail.py`: thumbnail text translation
- `telegram_client.py`: Telegram Bot API helpers
