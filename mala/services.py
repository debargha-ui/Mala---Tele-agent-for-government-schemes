"""Outside services: SMS, outbound callbacks and DigiLocker.

Each one uses Twilio when credentials are set and otherwise records what
it would have done in an outbox, which the simulator and /debug show."""

import os
import random
import time

OUTBOX: list[dict] = []


def public_url() -> str:
    return os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")


def _twilio():
    sid, token = os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN")
    if not (sid and token):
        return None
    from twilio.rest import Client
    return Client(sid, token)


def send_sms(to: str, body: str) -> None:
    OUTBOX.append({"type": "sms", "to": to, "body": body, "at": time.time()})
    client = _twilio()
    if client:
        client.messages.create(to=to, from_=os.environ["TWILIO_PHONE_NUMBER"], body=body)


def call_back(to: str) -> None:
    """Place one outbound call that connects straight back into Mala."""
    OUTBOX.append({"type": "callback", "to": to, "at": time.time()})
    client = _twilio()
    if client:
        client.calls.create(to=to, from_=os.environ["TWILIO_PHONE_NUMBER"],
                            url=f"{public_url()}/voice/incoming",
                            status_callback=f"{public_url()}/voice/status")


# --- DigiLocker (mocked) ------------------------------------------------------
# The real integration uses the DigiLocker Partner API with Aadhaar OTP consent.
# The OTP is used once for one fetch and is never written to the database.
MOCK_IN_DIGILOCKER = {d.strip() for d in os.getenv("MOCK_DIGILOCKER_DOCS", "aadhaar").split(",") if d.strip()}


def digilocker_send_otp(phone: str) -> None:
    OUTBOX.append({"type": "otp", "to": phone, "note": "DigiLocker OTP sent (mock: any 6 digits work)"})


def digilocker_fetch(doc: str, otp: str) -> dict | None:
    if len(otp) != 6:
        raise ValueError("bad otp")
    if doc not in MOCK_IN_DIGILOCKER:
        return None
    return {"doc": doc, "source": "digilocker", "ref": f"DL-{random.randint(100000, 999999)}"}
