"""Phone server: Twilio calls in, Mala answers.

Routes
  POST /voice/incoming   Twilio "A call comes in" webhook
  POST /voice/turn       Each Gather result (speech, keypad, or silence)
  POST /voice/status     Call status callback: a dropped call triggers one call back
  GET  /u/{token}        Camera page opened from the SMS link
  POST /u/{token}        Photo upload from that page
  GET  /d/{token}        Draft form a CSC operator can open (Aadhaar masked)
"""

import asyncio
import html
import os

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

from . import llm, services, store
from .engine import MALA, Reply, spoken
from .i18n import LANGS, t
from .schemes import DOCS, FIELDS, SCHEMES

CALLBACK_DELAY = int(os.getenv("MALA_CALLBACK_DELAY_SECONDS", "60"))
SPEECH_MODEL = os.getenv("TWILIO_SPEECH_MODEL", "")  # leave blank for Twilio's default per language

app = FastAPI(title="Mala")


# ---------------------------------------------------------------- helpers
async def _form(request: Request) -> dict:
    form = dict(await request.form())
    token = os.getenv("TWILIO_AUTH_TOKEN")
    if token and os.getenv("MALA_VALIDATE_TWILIO", "1") == "1":
        url = services.public_url() + request.url.path
        if not RequestValidator(token).validate(url, form, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "invalid Twilio signature")
    return form


def _say_all(target, reply: Reply, lang: str):
    """Add the reply's lines to a Gather or Response, each in the right voice."""
    langs = reply.say_langs or [lang] * len(reply.say)
    chunks: list[tuple[str, str]] = []
    for text, line_lang in zip(reply.say, langs):
        if chunks and chunks[-1][0] == line_lang:
            chunks[-1] = (line_lang, chunks[-1][1] + " " + text)
        else:
            chunks.append((line_lang, text))
    for line_lang, text in chunks:
        cfg = LANGS[line_lang]
        target.say(text, voice=cfg["tts_voice"], language=cfg["stt"])


def twiml(reply: Reply, lang: str | None) -> Response:
    lang = lang or "hi"
    cfg = LANGS[lang]
    vr = VoiceResponse()
    if reply.listen:
        kw = dict(
            input={"speech": "speech", "digits": "dtmf", "both": "dtmf speech"}[reply.listen],
            action="/voice/turn", method="POST", timeout=reply.timeout, action_on_empty_result=True,
            barge_in=True,  # Mala stops talking as soon as the caller speaks
        )
        if reply.listen != "digits":
            kw.update(language=cfg["stt"], speech_timeout="auto")
            if SPEECH_MODEL:
                kw["speech_model"] = SPEECH_MODEL
        if reply.finish_on_key:
            kw["finish_on_key"] = reply.finish_on_key
        if reply.num_digits:
            kw["num_digits"] = reply.num_digits
        g = Gather(**kw)
        _say_all(g, reply, lang)
        vr.append(g)
        vr.redirect("/voice/turn", method="POST")  # safety net if Gather returns nothing
    else:
        _say_all(vr, reply, lang)
        vr.hangup()
    return Response(str(vr), media_type="application/xml")


async def _call_back_later(phone: str):
    await asyncio.sleep(CALLBACK_DELAY)
    services.call_back(phone)


def _maybe_schedule_callback(s: dict, reply: Reply | None = None):
    wants = reply.callback if reply else True
    if wants and not s["done"] and s["callbacks"] == 0 and s["stage"] != "lang":
        s["callbacks"] += 1
        asyncio.get_running_loop().create_task(_call_back_later(s["phone"]))


# ------------------------------------------------------------------ calls
@app.post("/voice/incoming")
async def incoming(request: Request):
    f = await _form(request)
    # An outbound call-back is "from" Mala, so the caller is in "To".
    phone = f.get("To") if f.get("Direction", "").startswith("outbound") else f.get("From", "")
    s = store.load(phone)
    s["call_sid"] = f.get("CallSid")
    reply = MALA.start_call(s)
    store.save(s)
    return twiml(reply, s["lang"])


@app.post("/voice/turn")
async def turn(request: Request):
    f = await _form(request)
    phone = f.get("To") if f.get("Direction", "").startswith("outbound") else f.get("From", "")
    s = store.load(phone)
    conf = f.get("Confidence")
    reply = MALA.turn(s, speech=f.get("SpeechResult"), digits=f.get("Digits"),
                      confidence=float(conf) if conf else None)
    _maybe_schedule_callback(s, reply)
    store.save(s)
    return twiml(reply, s["lang"])


@app.post("/voice/status")
async def status(request: Request):
    f = await _form(request)
    if f.get("CallStatus") in ("completed", "failed", "no-answer", "busy"):
        phone = f.get("To") if f.get("Direction", "").startswith("outbound") else f.get("From", "")
        s = store.load(phone)
        if f.get("CallStatus") == "completed":
            _maybe_schedule_callback(s)  # dropped mid-form: call back once
        store.save(s)
    return Response(status_code=204)


# ---------------------------------------------------------- upload pages
PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mala</title>
<style>
 body{{margin:0;font-family:system-ui,sans-serif;background:#fdf6ec;color:#222;text-align:center}}
 main{{max-width:480px;margin:auto;padding:24px}}
 h1{{font-size:28px;line-height:1.3}}
 .btn{{display:block;width:100%;padding:28px 0;margin:16px 0;font-size:28px;border:0;border-radius:18px;
      background:#c2410c;color:#fff;font-weight:700}}
 .alt{{background:#fff;color:#c2410c;border:3px solid #c2410c}}
 img{{max-width:100%;border-radius:12px;margin-top:12px}}
 table{{width:100%;text-align:left;font-size:18px;border-collapse:collapse}} td{{padding:8px;border-bottom:1px solid #ddd}}
</style></head><body><main>{body}</main></body></html>"""

CAMERA_BODY = """<h1>📷 {instruction}</h1>
<form id="f" method="post" enctype="multipart/form-data">
 <label class="btn" id="take">📷<input id="cam" name="photo" type="file" accept="image/*" capture="environment" hidden></label>
 <img id="preview" hidden>
 <button class="btn" id="send" type="submit" hidden>✅ {send}</button>
 <button class="btn alt" id="retake" type="button" hidden>🔄 {retake}</button>
</form>
<script>
 const cam=document.getElementById('cam'),p=document.getElementById('preview'),
       send=document.getElementById('send'),re=document.getElementById('retake'),take=document.getElementById('take');
 cam.onchange=()=>{{ if(!cam.files[0])return; p.src=URL.createObjectURL(cam.files[0]);
   p.hidden=send.hidden=re.hidden=false; take.hidden=true; }};
 re.onclick=()=>cam.click();
</script>"""


def _lang_for(phone: str) -> str:
    return store.load(phone).get("lang") or "hi"


@app.get("/u/{token}", response_class=HTMLResponse)
async def upload_page(token: str):
    link = store.get_link(token)
    if not link or link["kind"] != "upload":
        return PAGE.format(lang="hi", body=f"<h1>{t('hi', 'upload_expired')}</h1>")
    L = _lang_for(link["phone"])
    body = CAMERA_BODY.format(instruction=t(L, "upload_instruction", doc=DOCS[link["doc"]][L]),
                              send=t(L, "upload_send"), retake=t(L, "upload_retake"))
    return PAGE.format(lang=L, body=body)


@app.post("/u/{token}", response_class=HTMLResponse)
async def upload_photo(token: str, photo: UploadFile = File(...)):
    link = store.get_link(token)
    if not link or link["kind"] != "upload":
        return PAGE.format(lang="hi", body=f"<h1>{t('hi', 'upload_expired')}</h1>")
    data = await photo.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "photo too large")
    os.makedirs(store.UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(store.UPLOAD_DIR, f"{token}.jpg"), "wb") as fh:
        fh.write(data)
    result = await asyncio.to_thread(llm.read_document, data, photo.content_type or "image/jpeg", link["doc"])
    s = store.load(link["phone"])
    MALA.receive_upload(s, link["doc"], result)
    store.save(s)
    store.mark_used(token)
    L = s.get("lang") or "hi"
    return PAGE.format(lang=L, body=f"<h1>✅ {t(L, 'upload_done')}</h1>")


@app.get("/d/{token}", response_class=HTMLResponse)
async def draft_page(token: str):
    link = store.get_link(token)
    if not link or link["kind"] != "draft":
        raise HTTPException(404)
    s = store.load(link["phone"])
    L = s.get("lang") or "hi"
    drafts = [a for a in s["applications"] if a["status"] == "draft"]
    if not drafts:
        raise HTTPException(404)
    app_ = drafts[-1]
    rows = []
    for k, v in app_["form"].items():
        shown = spoken(k, v, L)
        if k == "aadhaar":
            shown = "XXXX XXXX " + str(v)[-4:]
        rows.append(f"<tr><td>{html.escape(FIELDS[k]['label'][L])}</td><td>{html.escape(shown)}</td></tr>")
    missing = DOCS[app_["missing"]][L]
    body = (f"<h1>{html.escape(SCHEMES[app_['scheme']]['name'][L])}</h1><table>{''.join(rows)}</table>"
            f"<h1>⚠️ {html.escape(missing)}</h1>")
    return PAGE.format(lang=L, body=body)


@app.get("/health")
async def health():
    return {"ok": True, "llm": llm.enabled(), "twilio": bool(os.getenv("TWILIO_ACCOUNT_SID"))}


if os.getenv("MALA_DEBUG") == "1":
    @app.get("/debug/sessions")
    async def debug_sessions():
        return store.all_sessions()

    @app.get("/debug/outbox")
    async def debug_outbox():
        return services.OUTBOX[-50:]
