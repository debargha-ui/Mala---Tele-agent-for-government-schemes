"""Mala's conversation engine.

Pure logic: takes what the caller said (speech text, keypad digits and the
speech recogniser's confidence) plus the saved session, and returns what
Mala says next and how to listen. The telephony layer (server.py) and the
text simulator (simulate.py) both drive this same engine.

Stages: lang -> profile -> eligible -> form -> docs -> readback -> after
"""

import os
import random
from dataclasses import dataclass, field

from . import llm, nlu, services, store
from .i18n import CHOOSE_LANG, t
from .schemes import DOCS, FIELD_KEYWORDS, FIELDS, FORM_FIELDS, SCHEMES, eligible_schemes

# Below this speech-recognition confidence Mala asks the caller to repeat.
# Some carriers/languages report 0.0 for every result; 0 is treated as "unknown".
CONFIDENCE_THRESHOLD = float(os.getenv("MALA_CONFIDENCE_THRESHOLD", "0.45"))
MAX_WAIT_TURNS = 15  # ~2 minutes waiting for a photo upload


@dataclass
class Reply:
    say: list[str] = field(default_factory=list)
    listen: str | None = "speech"  # "speech" | "digits" | "both" | None
    timeout: int = 8                # seconds of silence before Mala speaks again
    hangup: bool = False
    callback: bool = False          # schedule one call back after hanging up
    finish_on_key: str = ""         # "#" when collecting a keypad number
    num_digits: int | None = None   # stop listening after this many key presses
    say_langs: list[str] | None = None  # per-line voice language, when lines mix languages

    @property
    def text(self) -> str:
        return " ".join(self.say)


def spaced(digits: str, group: int = 4) -> str:
    """'123456789012' -> '1 2 3 4, 5 6 7 8, 9 0 1 2' so TTS reads it slowly."""
    groups = [digits[i:i + group] for i in range(0, len(digits), group)]
    return ", ".join(" ".join(g) for g in groups)


CHOICE_WORDS = {"male": {"hi": "पुरुष", "bn": "পুরুষ", "ta": "ஆண்"},
                "female": {"hi": "महिला", "bn": "মহিলা", "ta": "பெண்"}}
AND = {"hi": " और ", "bn": " ও ", "ta": " மற்றும் "}


def spoken(field_key: str, value, lang: str = "hi") -> str:
    ftype = FIELDS[field_key]["type"]
    if ftype == "choice":
        return CHOICE_WORDS.get(value, {}).get(lang, str(value))
    if ftype == "digits":
        return spaced(str(value))
    if ftype == "ifsc":
        return " ".join(str(value))
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class Mala:
    # ------------------------------------------------------------------ entry
    def start_call(self, s: dict) -> Reply:
        s["calls"] += 1
        if s.get("done"):
            keep = {k: s[k] for k in ("phone", "applications", "calls", "lang")}
            s.clear()
            s.update(store.new_session(keep["phone"]) | keep)
        if s["lang"] and s["stage"] != "lang" and not s["done"]:
            if s["stage"] == "docs" and s["sub"] == "camera_wait":
                return self._camera_check(s, prefix=[t(s["lang"], "welcome_back")])
            return self.ask(s, [t(s["lang"], "welcome_back")])
        s["stage"] = "lang"
        return self.ask(s)

    def turn(self, s: dict, speech: str | None = None, digits: str | None = None,
             confidence: float | None = None) -> Reply:
        speech, digits = (speech or "").strip(), (digits or "").strip()
        L = s["lang"] or "hi"

        # Waiting for a photo: silence is expected, so it is not a failure.
        if s["stage"] == "docs" and s["sub"] == "camera_wait":
            return self._camera_wait(s, speech, digits)

        if not speech and not digits:
            s["silences"] += 1
            if s["silences"] >= 3:
                s["silences"] = 0
                return Reply([t(L, "silence_bye")], listen=None, hangup=True, callback=True)
            return self.ask(s, [t(L, "silence")])
        s["silences"] = 0

        # The caller can switch language at any point by naming it.
        switch = nlu.detect_language_switch(speech)
        if s["stage"] != "lang" and switch and switch != s["lang"] and len(nlu.tokens(speech)) <= 4:
            s["lang"] = switch
            return self.ask(s, [t(switch, "lang_set")])

        # A guess awaiting confirmation after repeated low-confidence answers.
        if s.get("guess") is not None:
            yn = nlu.yes_no(speech, digits)
            if yn is True:
                guess = s.pop("guess")
                s["retries"] = 0
                return self._dispatch(s, guess, "")
            if yn is False:
                s.pop("guess")
                s["retries"] = 0
                return self.ask(s)
            return self.ask_guess(s, s["guess"], [t(L, "yes_no_hint")])

        # Noise / bad line.
        if speech and not digits and confidence and confidence < CONFIDENCE_THRESHOLD:
            s["retries"] += 1
            if s["retries"] < 2:
                return self.ask(s, [t(L, "noise")])
            if self._expecting_digits(s):
                s["dtmf_mode"] = True
                return self.ask(s, [t(L, "noise")])
            return self.ask_guess(s, speech)
        return self._dispatch(s, speech, digits)

    def ask_guess(self, s, guess, prefix=None) -> Reply:
        s["guess"] = guess
        L = s["lang"] or "hi"
        return Reply((prefix or []) + [t(L, "guess_confirm", value=guess)], listen="both")

    def receive_upload(self, s: dict, doc: str, result: dict) -> None:
        """Called by the upload page when a photo arrives."""
        status = "received" if result.get("readable") else "blurry"
        s["docs"][doc] = {"source": "photo", "status": status, "fields": result.get("fields", {})}

    # --------------------------------------------------------------- routing
    def _dispatch(self, s, speech, digits) -> Reply:
        handler = getattr(self, f"_on_{s['stage']}")
        reply = handler(s, speech, digits)
        return reply

    def _expecting_digits(self, s) -> bool:
        if s["stage"] == "form" and not s.get("pending") and s["field_i"] < len(self._fields(s)):
            return FIELDS[self._fields(s)[s["field_i"]]]["type"] == "digits"
        return s["stage"] == "docs" and s["sub"] == "otp"

    def _fields(self, s) -> list[str]:
        return FORM_FIELDS.get(s["scheme"], [])

    # -------------------------------------------------------------- questions
    def ask(self, s: dict, prefix: list[str] | None = None) -> Reply:
        """Re-generate the question for wherever the caller is in the flow."""
        prefix = prefix or []
        L = s["lang"] or "hi"
        st = s["stage"]
        if st == "lang":
            return Reply(prefix + [text for _, text in CHOOSE_LANG], listen="both", num_digits=1,
                         say_langs=["hi"] * len(prefix) + [lang for lang, _ in CHOOSE_LANG])
        if st == "profile":
            q = self._next_profile_q(s)
            return Reply(prefix + [t(L, f"ask_{q}")], listen="both")
        if st == "eligible":
            lines = [t(L, "eligible_intro")]
            for i, key in enumerate(s["eligible"], 1):
                num = f"{i}. " if len(s["eligible"]) > 1 else ""
                lines.append(f"{num}{SCHEMES[key]['name'][L]}. {SCHEMES[key]['benefit'][L]}")
            lines.append(t(L, "ask_apply_one" if len(s["eligible"]) == 1 else "ask_apply_many"))
            return Reply(prefix + lines, listen="both")
        if st == "form":
            return self._ask_field(s, prefix)
        if st == "docs":
            return self._ask_doc(s, prefix)
        if st == "readback":
            if s["sub"] == "which":
                return Reply(prefix + [t(L, "which_wrong")])
            lines = [t(L, "readback_intro")]
            for f in self._fields(s):
                lines.append(f"{FIELDS[f]['label'][L]}: {spoken(f, s['form'][f], L)}.")
            lines.append(t(L, "readback_ask"))
            return Reply(prefix + lines, listen="both")
        if st == "after":
            return Reply(prefix + [t(L, "anything_else")], listen="both")
        return Reply(prefix + [t(L, "goodbye")], listen=None, hangup=True)

    # ---------------------------------------------------------------- stages
    def _on_lang(self, s, speech, digits) -> Reply:
        lang = {"1": "hi", "2": "bn", "3": "ta"}.get(digits[:1]) if digits else None
        lang = lang or nlu.detect_language_switch(speech) or nlu.script_language(speech)
        if not lang:
            return self.ask(s, [t("hi", "not_understood")])
        s["lang"], s["stage"] = lang, "profile"
        prefix = [t(lang, "lang_set")]
        # Someone may answer the language question with their whole story.
        facts = nlu.extract_profile(speech)
        if facts:
            s["profile"].update(facts)
            s["asked"].append("occupation")
        return self.ask(s, prefix) if self._next_profile_q(s) else self._to_eligible(s, prefix)

    def _next_profile_q(self, s) -> str | None:
        p, asked = s["profile"], s["asked"]
        if "is_farmer" not in p and "occupation" not in asked:
            return "occupation"
        if p.get("is_farmer") and "land_acres" not in p and "land" not in asked:
            return "land"
        if "widow_in_family" not in p and "widow" not in asked:
            return "widow"
        if "has_lpg" not in p and "lpg" not in asked:
            return "lpg"
        return None

    def _on_profile(self, s, speech, digits) -> Reply:
        L, p = s["lang"], s["profile"]
        q = self._next_profile_q(s)
        facts = nlu.extract_profile(speech)
        if llm.enabled() and q == "occupation":
            facts = {**llm.extract_profile(speech), **facts}
        yn = nlu.yes_no(speech, digits)

        if q == "occupation":
            if not facts and len(nlu.tokens(speech)) < 2:
                return self.ask(s, [t(L, "not_understood")])
            facts.setdefault("is_farmer", False)
        elif q == "land":
            n = nlu.extract_number(speech) if speech else (float(digits) if digits.isdigit() else None)
            if n is None:
                return self.ask(s, [t(L, "not_understood")])
            facts["land_acres"] = n
        elif q == "widow":
            if "widow_in_family" not in facts:
                if yn is None:
                    return self.ask(s, [t(L, "yes_no_hint")])
                facts["widow_in_family"] = yn
        elif q == "lpg":
            if "has_lpg" not in facts:
                if yn is None:
                    return self.ask(s, [t(L, "yes_no_hint")])
                facts["has_lpg"] = yn

        p.update(facts)
        if q:
            s["asked"].append(q)
        s["retries"] = 0
        return self.ask(s) if self._next_profile_q(s) else self._to_eligible(s)

    def _to_eligible(self, s, prefix=None) -> Reply:
        L = s["lang"]
        applied = {a["scheme"] for a in s["applications"]}
        s["eligible"] = [k for k in eligible_schemes(s["profile"]) if k not in applied]
        if not s["eligible"]:
            s["done"] = True
            return Reply((prefix or []) + [t(L, "none_eligible"), t(L, "goodbye")], listen=None, hangup=True)
        s["stage"] = "eligible"
        return self.ask(s, prefix)

    def _on_eligible(self, s, speech, digits) -> Reply:
        L, options = s["lang"], s["eligible"]
        choice = None
        if len(options) == 1:
            yn = nlu.yes_no(speech, digits)
            if yn is None and nlu.extract_digits(speech) == "1":
                yn = True  # "1" / "ek" picks the only option
            if yn is None:
                return self.ask(s, [t(L, "yes_no_hint")])
            if yn is False:
                s["stage"] = "after"
                return self.ask(s)
            choice = options[0]
        else:
            n = digits[:1] if digits else nlu.extract_digits(speech)[:1]
            if n and n.isdigit() and 1 <= int(n) <= len(options):
                choice = options[int(n) - 1]
            else:
                words = set(nlu.tokens(speech))
                for key in options:
                    if words & set(nlu.tokens(SCHEMES[key]["name"][L])) - {"योजना", "যোজনা", "திட்டம்"}:
                        choice = key
                        break
            if not choice:
                return self.ask(s, [t(L, "not_understood")])
        return self._start_scheme(s, choice)

    def _start_scheme(self, s, key) -> Reply:
        L = s["lang"]
        s.update(scheme=key, form={}, field_i=0, pending=None, chunks=[], docs={}, doc_i=0,
                 sub=None, stage="form", dtmf_mode=False)
        phone = s["phone"].replace("+91", "")[-10:]
        s["prefill"] = {"mobile": phone} if len(phone) == 10 and phone.isdigit() else {}
        if s["profile"].get("land_acres"):
            s["prefill"]["land_acres"] = s["profile"]["land_acres"]
        return self.ask(s, [t(L, "start_form")])

    # ------------------------------------------------------------------ form
    def _ask_field(self, s, prefix) -> Reply:
        L = s["lang"]
        fields = self._fields(s)
        if s["field_i"] >= len(fields):
            return self._to_docs(s, prefix)
        f = fields[s["field_i"]]
        spec = FIELDS[f]
        label = spec["label"][L]
        if s.get("pending") is not None:
            key = "text_confirm" if spec["type"] == "text" else "full_number_confirm"
            return Reply(prefix + [t(L, key, label=label, value=spoken(f, s["pending"]))], listen="both")
        if f in s.get("prefill", {}):
            return Reply(prefix + [t(L, "prefill_confirm", label=label, value=spoken(f, s["prefill"][f]))],
                         listen="both")
        if spec["type"] == "digits":
            if s.get("dtmf_mode"):
                return Reply(prefix + [label + ".", t(L, "dtmf_offer")], listen="digits",
                             finish_on_key="#", timeout=15)
            if s["chunks"]:
                key = "chunk_next" if "length" in spec else "chunk_next_open"
                return Reply(prefix + [t(L, key, chunk=" ".join(s["chunks"][-1]))], listen="both")
            return Reply(prefix + [t(L, "chunk_first", label=label)], listen="both")
        return Reply(prefix + [spec["ask"][L]], listen="both")

    def _commit(self, s, f, value) -> Reply:
        s["form"][f] = value
        s["pending"], s["chunks"], s["retries"], s["dtmf_mode"] = None, [], 0, False
        s.get("prefill", {}).pop(f, None)
        if s.get("fix_field"):
            s["fix_field"] = None
            s["stage"], s["sub"] = "readback", None
            return self.ask(s)
        s["field_i"] += 1
        return self.ask(s)

    def _on_form(self, s, speech, digits) -> Reply:
        L = s["lang"]
        f = self._fields(s)[s["field_i"]]
        spec = FIELDS[f]

        if s.get("pending") is not None:
            yn = nlu.yes_no(speech, digits if len(digits) == 1 else None)
            if yn is True:
                value = s["pending"]
                if spec["type"] == "text":
                    value = llm.to_english(value, f)
                return self._commit(s, f, value)
            if yn is False:
                s["pending"], s["chunks"] = None, []
                return self.ask(s)
            return self.ask(s, [t(L, "yes_no_hint")])

        if f in s.get("prefill", {}):
            yn = nlu.yes_no(speech, digits if len(digits) == 1 else None)
            if yn is True:
                return self._commit(s, f, s["prefill"][f])
            if yn is False:
                s["prefill"].pop(f)
                return self.ask(s)
            return self.ask(s, [t(L, "yes_no_hint")])

        if spec["type"] == "digits":
            return self._on_digits(s, f, spec, speech, digits)
        if spec["type"] == "number":
            n = nlu.extract_number(speech) if speech else (float(digits) if digits.isdigit() else None)
            if n is None or not (spec["min"] <= n <= spec["max"]):
                return self.ask(s, [t(L, "not_understood")])
            return self._commit(s, f, int(n) if f == "age" else n)
        if spec["type"] == "choice":
            words = set(nlu.tokens(speech))
            for value, keys in spec["choices"].items():
                if words & keys:
                    return self._commit(s, f, value)
            return self.ask(s, [t(L, "not_understood")])
        if spec["type"] == "ifsc":
            code = nlu.extract_ifsc(speech)
            if not nlu.valid_ifsc(code):
                s["retries"] += 1
                return self.ask(s, [t(L, "invalid_ifsc")])
            s["pending"] = code
            return self.ask(s)
        # free text
        s["pending"] = speech
        return self.ask(s)

    def _on_digits(self, s, f, spec, speech, digits) -> Reply:
        L = s["lang"]
        label = spec["label"][L]
        fixed = spec.get("length")
        lo, hi = (fixed, fixed) if fixed else (spec["min_len"], spec["max_len"])

        # Keypad entry: the whole number at once.
        if digits and (s.get("dtmf_mode") or len(digits.rstrip("#")) > 1):
            number = digits.rstrip("#")
            if lo <= len(number) <= hi:
                s["pending"] = number
                return self.ask(s)
            s["chunks"] = []
            return self.ask(s, [t(L, "invalid_len", label=label, n=fixed or f"{lo}-{hi}")])

        got = nlu.extract_digits(speech)
        if not got:
            if nlu.yes_no(speech) is False and s["chunks"]:
                s["chunks"].pop()
                return Reply([t(L, "chunk_redo")], listen="both")
            if not fixed and nlu.said_stop(speech) and s["chunks"]:
                return self._finish_open_number(s, f, label, lo, hi)
            return self.ask(s, [t(L, "not_understood")])

        # Whole number in one go is fine too.
        if not s["chunks"] and lo <= len(got) <= hi and (fixed or nlu.said_stop(speech) or len(got) > 4):
            s["pending"] = got
            return self.ask(s)

        s["chunks"].append(got)
        total = "".join(s["chunks"])
        if fixed:
            if len(total) == fixed:
                s["pending"] = total
                return self.ask(s)
            if len(total) > fixed:
                s["chunks"] = []
                return self.ask(s, [t(L, "invalid_len", label=label, n=fixed)])
            return Reply([t(L, "chunk_next", chunk=" ".join(got))], listen="both")
        if nlu.said_stop(speech) or len(total) >= hi:
            return self._finish_open_number(s, f, label, lo, hi)
        return Reply([t(L, "chunk_next_open", chunk=" ".join(got))], listen="both")

    def _finish_open_number(self, s, f, label, lo, hi) -> Reply:
        total = "".join(s["chunks"])
        if lo <= len(total) <= hi:
            s["pending"] = total
            return self.ask(s)
        s["chunks"] = []
        return self.ask(s, [t(s["lang"], "invalid_len", label=label, n=f"{lo}-{hi}")])

    # ----------------------------------------------------------------- docs
    def _doc_list(self, s) -> list[str]:
        return SCHEMES[s["scheme"]]["docs"]

    def _to_docs(self, s, prefix) -> Reply:
        s["stage"], s["doc_i"], s["sub"] = "docs", 0, "consent"
        return self._ask_doc(s, prefix)

    def _current_doc(self, s) -> str | None:
        docs = self._doc_list(s)
        return docs[s["doc_i"]] if s["doc_i"] < len(docs) else None

    def _ask_doc(self, s, prefix) -> Reply:
        L = s["lang"]
        doc = self._current_doc(s)
        if doc is None:
            s["stage"], s["sub"] = "readback", None
            return self.ask(s, prefix)
        names = AND[L].join(DOCS[d][L] for d in self._doc_list(s))
        if s["sub"] == "consent":
            return Reply(prefix + [t(L, "dl_consent", doc=names)], listen="both")
        if s["sub"] == "otp":
            return Reply(prefix + [t(L, "dl_otp", doc=names)], listen="both", finish_on_key="#", timeout=15)
        if s["sub"] == "photo_confirm":
            fields = s["docs"][doc].get("fields") or {}
            key, value = next(((k, v) for k, v in fields.items() if v), ("", ""))
            label = {"khata_number": {"hi": "खाता नंबर", "bn": "খতিয়ান নম্বর", "ta": "பட்டா எண்"}}.get(
                key, {}).get(L, key.replace("_", " "))
            shown = spaced(value) if str(value).isdigit() else value
            return Reply(prefix + [t(L, "photo_found", label=label, value=shown)], listen="both")
        return self._camera_check(s, prefix)

    def _next_missing(self, s, prefix) -> Reply:
        """Move to the next document DigiLocker didn't have and send its photo link."""
        docs = self._doc_list(s)
        while s["doc_i"] < len(docs) and s["docs"].get(docs[s["doc_i"]], {}).get("status") == "received":
            s["doc_i"] += 1
        s["retries"] = 0
        if s["doc_i"] >= len(docs):
            s["stage"], s["sub"] = "readback", None
            return self.ask(s, prefix)
        return self._send_camera_link(s, docs[s["doc_i"]], prefix)

    def _on_docs(self, s, speech, digits) -> Reply:
        L = s["lang"]
        doc = self._current_doc(s)
        if s["sub"] == "consent":
            yn = nlu.yes_no(speech, digits)
            if yn is None:
                return self.ask(s, [t(L, "yes_no_hint")])
            if yn is False:
                return self._next_missing(s, [])
            services.digilocker_send_otp(s["phone"])
            s["sub"] = "otp"
            return self.ask(s)
        if s["sub"] == "otp":
            otp = digits.rstrip("#") or nlu.extract_digits(speech)  # kept in memory only, never saved
            prefix = []
            try:
                for d in self._doc_list(s):
                    found = services.digilocker_fetch(d, otp)
                    if found:
                        s["docs"][d] = {"source": "digilocker", "status": "received", "ref": found["ref"]}
                        prefix.append(t(L, "dl_success", doc=DOCS[d][L]))
                    else:
                        prefix.append(t(L, "dl_not_found", doc=DOCS[d][L]))
            except ValueError:
                s["retries"] += 1
                if s["retries"] >= 2:
                    return self._next_missing(s, [t(L, "dl_bad_otp")])
                return self.ask(s, [t(L, "dl_bad_otp")])
            del otp
            s["doc_i"] = 0
            return self._next_missing(s, prefix)
        if s["sub"] == "photo_confirm":
            yn = nlu.yes_no(speech, digits)
            if yn is True:
                s["doc_i"] += 1
                return self._next_missing(s, [])
            if yn is False:
                return self._send_camera_link(s, doc)
            return self.ask(s, [t(L, "yes_no_hint")])
        return self._camera_wait(s, speech, digits)

    def _send_camera_link(self, s, doc, prefix=None) -> Reply:
        L = s["lang"]
        token = store.create_link(s["phone"], doc)
        url = f"{services.public_url()}/u/{token}"
        services.send_sms(s["phone"], t(L, "sms_upload", doc=DOCS[doc][L], url=url))
        s["docs"].pop(doc, None)
        s["sub"], s["wait_turns"], s["retries"] = "camera_wait", 0, 0
        return Reply((prefix or []) + [t(L, "camera_sent", doc=DOCS[doc][L])], listen="both", timeout=8)

    def _camera_check(self, s, prefix=None) -> Reply:
        L = s["lang"]
        doc = self._current_doc(s)
        status = s["docs"].get(doc, {}).get("status")
        if status == "received":
            s["sub"] = "photo_confirm"
            return self._ask_doc(s, prefix or [])
        if status == "blurry":
            return self._send_camera_link(s, doc, (prefix or []) + [t(L, "photo_blurry")])
        say = (prefix or []) + ([t(L, "camera_waiting")] if s["wait_turns"] % 3 == 0 else [])
        return Reply(say, listen="both", timeout=8)

    def _camera_wait(self, s, speech, digits) -> Reply:
        L = s["lang"]
        doc = self._current_doc(s)
        no_phone = nlu.yes_no(speech, digits) is False or nlu.said_stop(speech)
        if no_phone and s["docs"].get(doc, {}).get("status") != "received":
            return self._save_draft(s, doc)
        s["wait_turns"] += 1
        if s["wait_turns"] > MAX_WAIT_TURNS:
            return self._save_draft(s, doc)
        return self._camera_check(s)

    def _save_draft(self, s, doc) -> Reply:
        L = s["lang"]
        token = store.create_link(s["phone"], doc, kind="draft")
        url = f"{services.public_url()}/d/{token}"
        scheme = SCHEMES[s["scheme"]]["name"][L]
        services.send_sms(s["phone"], t(L, "sms_draft", scheme=scheme, url=url, doc=DOCS[doc][L]))
        s["applications"].append({"scheme": s["scheme"], "status": "draft", "form": dict(s["form"]),
                                  "docs": dict(s["docs"]), "missing": doc})
        s["stage"], s["sub"] = "after", None
        return self.ask(s, [t(L, "no_smartphone", doc=DOCS[doc][L])])

    # ------------------------------------------------------------- readback
    def _on_readback(self, s, speech, digits) -> Reply:
        L = s["lang"]
        if s["sub"] == "which":
            words = set(nlu.tokens(speech))
            for f in self._fields(s):
                if words & FIELD_KEYWORDS.get(f, set()):
                    s.update(fix_field=f, field_i=self._fields(s).index(f), stage="form", sub=None,
                             pending=None, chunks=[])
                    s["form"].pop(f, None)
                    s.get("prefill", {}).pop(f, None)
                    return self.ask(s)
            return self.ask(s, [t(L, "not_understood")])
        yn = nlu.yes_no(speech, digits)
        if yn is True:
            return self._submit(s)
        if yn is False:
            s["sub"] = "which"
            return self.ask(s)
        return self.ask(s, [t(L, "yes_no_hint")])

    def _submit(self, s) -> Reply:
        L = s["lang"]
        num = f"{random.randint(100000, 999999)}"
        scheme = SCHEMES[s["scheme"]]["name"][L]
        s["applications"].append({"scheme": s["scheme"], "status": "submitted", "number": num,
                                  "form": dict(s["form"]), "docs": dict(s["docs"])})
        services.send_sms(s["phone"], t(L, "sms_submitted", scheme=scheme, num=num))
        s["stage"], s["sub"] = "after", None
        return self.ask(s, [t(L, "submitted", num=spaced(num, 3))])

    def _on_after(self, s, speech, digits) -> Reply:
        L = s["lang"]
        yn = nlu.yes_no(speech, digits)
        if yn is True:
            return self._to_eligible(s)
        if yn is False:
            s["done"] = True
            return Reply([t(L, "goodbye")], listen=None, hangup=True)
        return self.ask(s, [t(L, "yes_no_hint")])


MALA = Mala()
