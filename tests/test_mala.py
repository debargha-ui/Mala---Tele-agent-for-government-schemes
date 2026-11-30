import os
import re
import tempfile

os.environ["MALA_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["MALA_UPLOAD_DIR"] = tempfile.mkdtemp()
os.environ.pop("TWILIO_AUTH_TOKEN", None)
os.environ.pop("ANTHROPIC_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from mala import nlu, services, store  # noqa: E402
from mala.engine import MALA  # noqa: E402
from mala.server import app  # noqa: E402

client = TestClient(app)


def fresh(phone):
    s = store.new_session(phone)
    store.save(s)
    return s


def call(phone, said=None, digits=None, conf=None, first=False):
    data = {"From": phone, "CallSid": "CA1"}
    if said is not None:
        data["SpeechResult"] = said
    if digits is not None:
        data["Digits"] = digits
    if conf is not None:
        data["Confidence"] = str(conf)
    r = client.post("/voice/incoming" if first else "/voice/turn", data=data)
    assert r.status_code == 200
    return r.text


# ------------------------------------------------------------------ nlu
def test_digits_in_many_forms():
    assert nlu.extract_digits("do ek char saat") == "2147"
    assert nlu.extract_digits("दो एक चार सात") == "2147"
    assert nlu.extract_digits("২১৪৭") == "2147"
    assert nlu.extract_digits("இரண்டு ஒன்று நான்கு ஏழு") == "2147"


def test_ifsc_and_yes_no():
    assert nlu.extract_ifsc("S B I N zero zero one two three four five") == "SBIN0012345"
    assert nlu.extract_ifsc("sbin0012345") == "SBIN0012345"
    assert nlu.yes_no("haan ji") is True
    assert nlu.yes_no("nahi galat hai") is False
    assert nlu.yes_no("", "2") is False


def test_profile_from_hinglish():
    p = nlu.extract_profile("main kisan hoon, mere paas do acre zameen hai")
    assert p == {"is_farmer": True, "land_acres": 2.0}


# --------------------------------------------------------- phone calls
def test_full_call_over_http_with_photo_upload():
    phone = "+919811112222"
    fresh(phone)
    services.OUTBOX.clear()
    xml = call(phone, first=True)
    assert "<Gather" in xml and 'numDigits="1"' in xml and "माला" in xml

    steps = ["हिंदी", "kisan hoon, teen acre", "nahi", "haan", "1",
             "सीता देवी", "haan", "52", "mahila", "बिहार", "haan", "गया", "haan", "बोधगया", "haan",
             "1234 5678 9012", "haan", "3456 7890 12 bas", "haan", "S B I N 0 0 1 2 3 4 5", "haan",
             "haan", "haan",  # land + mobile prefilled
             "haan", "908172"]  # DigiLocker consent + OTP
    for said in steps:
        xml = call(phone, said)
    assert "SMS" in xml  # land record not in DigiLocker -> photo link sent
    sms = [o for o in services.OUTBOX if o["type"] == "sms"][-1]
    token = re.search(r"/u/([\w-]+)", sms["body"]).group(1)

    page = client.get(f"/u/{token}")
    assert 'capture="environment"' in page.text
    r = client.post(f"/u/{token}", files={"photo": ("p.jpg", b"\xff\xd8fakejpeg", "image/jpeg")})
    assert r.status_code == 200
    assert t_expired(client.get(f"/u/{token}").text)  # one-time link

    xml = call(phone, "")  # next listening window notices the photo
    assert "2 1 4 7" in xml
    xml = call(phone, "haan")
    assert "सब सही है" in xml
    xml = call(phone, "haan")
    assert "आवेदन नंबर" in xml
    xml = call(phone, "nahi")
    assert "<Hangup" in xml

    s = store.load(phone)
    app_ = s["applications"][-1]
    assert app_["status"] == "submitted"
    assert app_["form"]["aadhaar"] == "123456789012"
    assert app_["form"]["ifsc"] == "SBIN0012345"
    assert app_["form"]["mobile"] == "9811112222"
    assert app_["docs"]["aadhaar"]["source"] == "digilocker"
    assert app_["docs"]["land_record"]["source"] == "photo"
    assert "908172" not in str(s)  # the OTP is never stored


def t_expired(text):
    return "माला को फिर से कॉल" in text


def _to_aadhaar(phone):
    s = fresh(phone)
    MALA.start_call(s)
    for said in ["हिंदी", "kisan, do acre", "nahi", "haan", "1", "राम", "haan", "40", "purush",
                 "बिहार", "haan", "गया", "haan", "बोधगया", "haan"]:
        MALA.turn(s, said)
    return s


def test_noise_then_keypad_for_numbers():
    s = _to_aadhaar("+919800000001")
    r = MALA.turn(s, "1234", confidence=0.2)
    assert "शोर" in r.text
    r = MALA.turn(s, "1234", confidence=0.1)
    assert r.listen == "digits" and r.finish_on_key == "#"
    r = MALA.turn(s, digits="123456789012#")
    assert "1 2 3 4, 5 6 7 8, 9 0 1 2" in r.text


def test_wrong_length_number_restarts():
    s = _to_aadhaar("+919800000002")
    MALA.turn(s, "1234")
    MALA.turn(s, "5678")
    r = MALA.turn(s, "901234")
    assert "12 अंक" in r.text and s["chunks"] == []


def test_caller_corrects_last_chunk():
    s = _to_aadhaar("+919800000003")
    MALA.turn(s, "1234")
    MALA.turn(s, "5679")
    r = MALA.turn(s, "nahi galat")
    assert "फिर से" in r.text and s["chunks"] == ["1234"]


def test_three_silences_hang_up_and_call_back():
    s = _to_aadhaar("+919800000004")
    MALA.turn(s, "")
    MALA.turn(s, "")
    r = MALA.turn(s, "")
    assert r.hangup and r.callback
    # progress kept: next call resumes at the Aadhaar question
    r = MALA.start_call(s)
    assert "आधार" in r.text and "स्वागत" in r.text


def test_switch_language_mid_call():
    s = _to_aadhaar("+919800000005")
    r = MALA.turn(s, "bangla")
    assert s["lang"] == "bn" and "আধার" in r.text


def test_low_confidence_guess_for_text():
    s = fresh("+919800000006")
    MALA.start_call(s)
    for said in ["हिंदी", "kisan, do acre", "nahi", "haan", "1"]:
        MALA.turn(s, said)
    MALA.turn(s, "रमेश", confidence=0.2)
    r = MALA.turn(s, "रमेश", confidence=0.2)
    assert "क्या आपने रमेश कहा" in r.text
    r = MALA.turn(s, "haan")
    assert "रमेश" in r.text and "सही है" in r.text


def test_no_smartphone_saves_draft_with_masked_aadhaar():
    phone = "+919800000007"
    s = _to_aadhaar(phone)
    for said in ["123456789012", "haan", "345678901 bas", "haan", "SBIN0001234", "haan", "haan", "haan",
                 "haan", "654321"]:
        MALA.turn(s, said)
    services.OUTBOX.clear()
    r = MALA.turn(s, "smartphone nahi hai")
    assert "CSC" in r.text
    store.save(s)
    token = re.search(r"/d/([\w-]+)", services.OUTBOX[-1]["body"]).group(1)
    page = client.get(f"/d/{token}").text
    assert "XXXX XXXX 9012" in page and "123456789012" not in page


def test_bengali_and_tamil_flows_start():
    for digit, word in (("2", "আপনার"), ("3", "உங்களை")):
        s = fresh(f"+91980000001{digit}")
        MALA.start_call(s)
        r = MALA.turn(s, digits=digit)
        assert word in r.text


def test_dropped_call_status_does_not_crash():
    phone = "+919800000008"
    _to_aadhaar(phone)
    r = client.post("/voice/status", data={"From": phone, "CallStatus": "completed"})
    assert r.status_code == 204
