"""Talk to Mala in the terminal, no phone line or API keys needed.

  python simulate.py                 # interactive: type what the caller says
  python simulate.py --demo          # scripted demo call (Hinglish, noise, misheard digit, photo upload)

Interactive commands:
  #123        press keys 1 2 3 on the keypad
  ~0.2 text   say "text" with low speech-recognition confidence (simulates noise)
  (blank)     stay silent
  /upload     the caller takes a photo through the SMS link
  /blurry     the caller uploads a blurry photo
  /hangup     the call drops
  /call       call Mala again
"""

import argparse
import os
import sys
import tempfile

os.environ.setdefault("MALA_DB", os.path.join(tempfile.gettempdir(), "mala_sim.db"))

from mala import services, store  # noqa: E402
from mala.engine import MALA  # noqa: E402

PHONE = "+919876543210"


def show(reply, outbox_from):
    print(f"\n  MALA: {reply.text}")
    if reply.listen:
        print(f"        [listening: {reply.listen}]")
    for item in services.OUTBOX[outbox_from:]:
        if item["type"] == "sms":
            print(f"  >> SMS to {item['to']}: {item['body']}")
        elif item["type"] == "callback":
            print(f"  >> Mala calls {item['to']} back")
        elif item["type"] == "otp":
            print(f"  >> {item['note']}")
    if reply.hangup:
        print("  [call ended]")
    return len(services.OUTBOX)


def act(session, line):
    """Apply one caller action; returns the reply (or None for hang-up)."""
    if line == "/hangup":
        if not session["done"] and session["callbacks"] == 0:
            session["callbacks"] += 1
            services.call_back(session["phone"])
        return None
    if line == "/call":
        return MALA.start_call(session)
    if line in ("/upload", "/blurry"):
        doc = MALA._current_doc(session)
        MALA.receive_upload(session, doc, {"readable": line == "/upload",
                                           "fields": {"khata_number": "2147"}})
        return MALA.turn(session)  # the next listening window notices the photo
    if line.startswith("#"):
        return MALA.turn(session, digits=line[1:])
    if line.startswith("~"):
        conf, _, text = line[1:].partition(" ")
        return MALA.turn(session, speech=text, confidence=float(conf))
    return MALA.turn(session, speech=line)


DEMO = [
    ("Caller picks Hindi", "हिंदी"),
    ("Hinglish answer with several facts", "main kisan hoon, mere paas do acre zameen hai"),
    ("", "haan meri maa vidhwa hai"),
    ("", "haan gas hai"),
    ("Chooses PM-KISAN", "1"),
    ("Name", "रमेश कुमार"),
    ("", "haan"),
    ("Age", "45"),
    ("", "purush"),
    ("TV in the background: low confidence", "~0.2 bihar"),
    ("", "बिहार"),
    ("", "haan"),
    ("", "गया"),
    ("", "haan"),
    ("", "बोधगया"),
    ("", "हाँ"),
    ("Aadhaar in chunks of four", "1234"),
    ("", "5678"),
    ("", "9012"),
    ("", "haan"),
    ("Bank account, open length", "3456 7890"),
    ("", "12 बस"),
    ("", "haan"),
    ("IFSC spelled out", "S B I N zero zero one two three four five"),
    ("", "haan"),
    ("Land prefilled from earlier answer", "haan"),
    ("Mobile prefilled from caller ID", "haan"),
    ("DigiLocker consent", "haan"),
    ("OTP", "4 5 6 7 8 9"),
    ("Land record not in DigiLocker: Mala waits on the line", ""),
    ("Photo taken through the SMS link", "/upload"),
    ("", "haan"),
    ("Read-back: caller spots a misheard digit", "nahi"),
    ("", "aadhaar galat hai"),
    ("", "1234"),
    ("", "5678"),
    ("", "9013"),
    ("", "haan"),
    ("", "haan sab sahi hai"),
    ("Nothing else", "nahi"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--phone", default=PHONE)
    args = ap.parse_args()

    if os.path.exists(os.environ["MALA_DB"]):
        os.remove(os.environ["MALA_DB"])
    session = store.load(args.phone)
    print(f"Incoming call from {args.phone}")
    mark = show(MALA.start_call(session), 0)

    lines = iter(DEMO) if args.demo else None
    while True:
        if lines is not None:
            try:
                note, line = next(lines)
            except StopIteration:
                break
            if note:
                print(f"\n  -- {note}")
            print(f"  CALLER: {line or '(silence)'}")
        else:
            try:
                line = input("\n  CALLER> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
        reply = act(session, line)
        store.save(session)
        if reply is None:
            print("  [call dropped]")
            mark = show_outbox(mark)
            continue
        mark = show(reply, mark)
        if reply.hangup and lines is None:
            print("  (type /call to ring Mala again)")

    apps = store.load(args.phone)["applications"]
    if apps:
        print("\nApplications on file:")
        for a in apps:
            print(f"  {a['scheme']}: {a['status']} {a.get('number', '')}")
            for k, v in a["form"].items():
                print(f"     {k}: {v}")
            print(f"     docs: {a['docs']}")


def show_outbox(mark):
    for item in services.OUTBOX[mark:]:
        print(f"  >> {item}")
    return len(services.OUTBOX)


if __name__ == "__main__":
    sys.exit(main())
