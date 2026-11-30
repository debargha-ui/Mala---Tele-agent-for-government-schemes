"""Optional Claude layer. With ANTHROPIC_API_KEY set, Mala understands messier
free-form answers, stores names in English, and reads document photos.
Without a key every function falls back to rules or a mock, so the
prototype still runs end to end."""

import base64
import json
import os

MODEL = os.getenv("MALA_LLM_MODEL", "claude-haiku-5-5")
VISION_MODEL = os.getenv("MALA_VISION_MODEL", "claude-sonnet-5-5")

_client = None


def enabled() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def _get():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1]) if start >= 0 else {}


def extract_profile(utterance: str) -> dict:
    if not enabled():
        return {}
    msg = _get().messages.create(
        model=MODEL, max_tokens=200,
        system=("You extract facts from an Indian caller's answer (Hindi, Bengali, Tamil, English or mixed). "
                "Return only JSON with any of these keys you are sure of: is_farmer (bool), land_acres (number, "
                "convert bigha at 0.62 acre if said), widow_in_family (bool), has_lpg (bool). Omit unknown keys. "
                "Never guess."),
        messages=[{"role": "user", "content": utterance}],
    )
    try:
        return _json(msg.content[0].text)
    except (ValueError, IndexError):
        return {}


def to_english(value: str, field: str) -> str:
    """Transliterate a spoken name or place into Roman script for the form."""
    if not enabled() or value.isascii():
        return value
    msg = _get().messages.create(
        model=MODEL, max_tokens=60,
        system=(f"Transliterate this Indian {field} into standard English spelling as it would appear on a "
                "government form. Reply with the transliteration only."),
        messages=[{"role": "user", "content": value}],
    )
    return msg.content[0].text.strip() or value


def read_document(image_bytes: bytes, media_type: str, doc: str) -> dict:
    """Return {'readable': bool, 'fields': {...}} for an uploaded photo."""
    if not enabled():
        # Mock OCR for demos without a key.
        return {"readable": True, "fields": {"khata_number": "2147", "owner_name": None}}
    msg = _get().messages.create(
        model=VISION_MODEL, max_tokens=300,
        system=("You read photos of Indian documents for a government form. Return only JSON: "
                '{"readable": bool, "fields": {...}}. For a land record use keys khata_number, khasra_number, '
                "owner_name, village. For a bank passbook use account_number, ifsc, holder_name. Set readable to "
                "false if the photo is too blurry or dark to read reliably. Never guess digits."),
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                         "data": base64.b64encode(image_bytes).decode()}},
            {"type": "text", "text": f"Document type: {doc}"},
        ]}],
    )
    try:
        return _json(msg.content[0].text)
    except (ValueError, IndexError):
        return {"readable": False, "fields": {}}
