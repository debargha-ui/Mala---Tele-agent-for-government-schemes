# Mala — Tele-agent for government benefits

Mala answers a regular phone number. A caller speaks Hindi, Bengali or Tamil (mixed with English is fine),
finds out which schemes they qualify for, and gets the form filled in from their spoken answers. Documents
come from DigiLocker (one consent, one OTP) or from a photo taken through a one-time SMS link. Mala reads
everything back, submits, and confirms by voice and SMS.

## Start it with one command

```bash
docker compose up --build
```

Open **http://localhost:8000**. The main screen lets you call Mala in your browser: speak (Chrome or Edge),
type, or use the keypad, and she replies aloud. No keys or `.env` file are needed: the page shows
"key not set" for the phone line and Claude, and everything else works. DigiLocker and government
submission are mocked.

Without Docker: `pip install -r requirements.txt && uvicorn mala.server:app --port 8000`.

## Try it in the terminal

```bash
pip install -r requirements.txt
python simulate.py --demo   # scripted call: Hinglish, TV noise, misheard Aadhaar digit, photo upload
python simulate.py          # you play the caller
```

In interactive mode, type what the caller says. `#1234` presses keys, `~0.2 text` simulates a noisy line,
a blank line is silence, `/upload` or `/blurry` sends a photo through the SMS link, `/hangup` drops the call
and `/call` rings Mala again.

## Put it on a real phone number

1. **Run the server** and expose it publicly:
   ```bash
   cp .env.example .env   # fill in the values
   uvicorn mala.server:app --port 8000
   ngrok http 8000        # copy the https URL into PUBLIC_BASE_URL in .env, then restart
   ```
2. **Twilio**: buy a voice + SMS number. In the number's settings, set
   - *A call comes in* → Webhook → `POST {PUBLIC_BASE_URL}/voice/incoming`
   - *Call status changes* → `POST {PUBLIC_BASE_URL}/voice/status`
3. Call the number.

Indian numbers on Twilio need regulatory paperwork. For a hackathon demo, any Twilio number you can dial
works. Exotel is the India-native alternative, and only `server.py` would need a new adapter because the
conversation engine is separate from telephony.

`ANTHROPIC_API_KEY` is optional. With it, Mala understands messier answers, stores names in English and
reads document photos with Claude. Without it, Mala uses rules and a mock photo reader.

## How it maps to the brief

| Requirement | Where |
|---|---|
| Any phone, no app | Twilio number → `server.py` |
| Indian-language speech in and out, barge-in | Twilio `<Gather>` (`hi-IN`, `bn-IN`, `ta-IN`) with `bargeIn`; Google Wavenet voices |
| One question at a time, eligibility for 3 schemes | `engine.py`, `schemes.py` |
| Numbers in chunks of four, read back | `engine._on_digits` |
| Noise: repeat → yes/no guess or keypad entry | `engine.turn` (confidence below `MALA_CONFIDENCE_THRESHOLD`) |
| Format checks: Aadhaar 12, mobile 10, IFSC 11 | `engine._on_digits`, `nlu.valid_ifsc` |
| Mixed language, switch by naming a language | `nlu.py`, `engine.turn` |
| DigiLocker with consent; OTP used once, never stored | `engine._on_docs`, `services.digilocker_*` (mocked) |
| SMS camera link: one big button, preview, send or retake, expires in 24h, one-time | `server.py` `/u/{token}` |
| No smartphone → draft by SMS, take one document to CSC | `engine._save_draft`, `/d/{token}` (Aadhaar masked) |
| Silence ×3 or dropped call → saved, one call back, resume | `engine.turn`, `/voice/status` |
| Read-back, fix one field, submit, SMS confirmation | `engine._on_readback`, `engine._submit` |

## What is mocked

- **DigiLocker**: any 6-digit OTP works. `MOCK_DIGILOCKER_DOCS` controls which documents are "found"
  (default: Aadhaar only, so the land record goes through the photo link).
- **Government submission**: Mala generates an application number; nothing is sent to a portal.
- **Photo reading** without `ANTHROPIC_API_KEY` returns a sample khata number.

## Before a public demo

- Have native speakers review the Bengali and Tamil lines in `mala/i18n.py` and `mala/schemes.py`.
- Scheme descriptions are fixed text in `schemes.py`; check them against current official figures.
- Twilio reports confidence differently by language. If Mala asks people to repeat too often, lower
  `MALA_CONFIDENCE_THRESHOLD`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Licence

MIT. See [LICENSE](LICENSE).
