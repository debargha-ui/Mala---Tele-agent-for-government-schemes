"""Schemes, eligibility rules and form fields.

Eligibility rules are deliberately simple for the prototype. Scheme
descriptions are fixed text so Mala never invents benefits.
"""

SCHEMES = {
    "pm_kisan": {
        "name": {"hi": "पीएम किसान", "bn": "পিএম কিষাণ", "ta": "பிஎம் கிசான்"},
        "benefit": {
            "hi": "पीएम किसान में किसान परिवारों को साल के छह हज़ार रुपये मिलते हैं।",
            "bn": "পিএম কিষাণে কৃষক পরিবার বছরে ছয় হাজার টাকা পায়।",
            "ta": "பிஎம் கிசானில் விவசாயக் குடும்பங்களுக்கு ஆண்டுக்கு ஆறாயிரம் ரூபாய் கிடைக்கும்.",
        },
        "docs": ["aadhaar", "land_record"],
    },
    "widow_pension": {
        "name": {"hi": "विधवा पेंशन", "bn": "বিধবা ভাতা", "ta": "விதவை ஓய்வூதியம்"},
        "benefit": {
            "hi": "विधवा पेंशन में हर महीने पेंशन मिलती है।",
            "bn": "বিধবা ভাতায় প্রতি মাসে ভাতা পাওয়া যায়।",
            "ta": "விதவை ஓய்வூதியத்தில் ஒவ்வொரு மாதமும் ஓய்வூதியம் கிடைக்கும்.",
        },
        "docs": ["aadhaar"],
    },
    "ujjwala": {
        "name": {"hi": "उज्ज्वला गैस योजना", "bn": "উজ্জ্বলা গ্যাস যোজনা", "ta": "உஜ்வாலா எரிவாயு திட்டம்"},
        "benefit": {
            "hi": "उज्ज्वला में घर की महिला के नाम पर मुफ़्त गैस कनेक्शन मिलता है।",
            "bn": "উজ্জ্বলায় বাড়ির মহিলার নামে বিনামূল্যে গ্যাস সংযোগ পাওয়া যায়।",
            "ta": "உஜ்வாலாவில் வீட்டுப் பெண்ணின் பெயரில் இலவச கேஸ் இணைப்பு கிடைக்கும்.",
        },
        "docs": ["aadhaar"],
    },
}

DOCS = {
    "aadhaar": {"hi": "आधार कार्ड", "bn": "আধার কার্ড", "ta": "ஆதார் அட்டை"},
    "land_record": {"hi": "ज़मीन का कागज़ (खतौनी)", "bn": "জমির কাগজ (খতিয়ান)", "ta": "நிலப் பத்திரம் (பட்டா)"},
}

# type: text | number | choice | digits | ifsc
# Labels double as keywords for "which part is wrong?".
FIELDS = {
    "name": {"type": "text", "label": {"hi": "नाम", "bn": "নাম", "ta": "பெயர்"},
             "ask": {"hi": "आपका पूरा नाम क्या है?", "bn": "আপনার পুরো নাম কী?", "ta": "உங்கள் முழுப் பெயர் என்ன?"}},
    "age": {"type": "number", "min": 18, "max": 110, "label": {"hi": "उम्र", "bn": "বয়স", "ta": "வயது"},
            "ask": {"hi": "आपकी उम्र कितनी है?", "bn": "আপনার বয়স কত?", "ta": "உங்கள் வயது என்ன?"}},
    "gender": {"type": "choice", "label": {"hi": "लिंग", "bn": "লিঙ্গ", "ta": "பாலினம்"},
               "ask": {"hi": "आप पुरुष हैं या महिला?", "bn": "আপনি পুরুষ না মহিলা?", "ta": "நீங்கள் ஆணா பெண்ணா?"},
               "choices": {"male": {"purush", "male", "man", "aadmi", "पुरुष", "आदमी", "मर्द", "পুরুষ", "ছেলে", "ஆண்"},
                           "female": {"mahila", "female", "woman", "aurat", "महिला", "औरत", "स्त्री", "মহিলা", "মেয়ে", "பெண்"}}},
    "state": {"type": "text", "label": {"hi": "राज्य", "bn": "রাজ্য", "ta": "மாநிலம்"},
              "ask": {"hi": "आप किस राज्य में रहते हैं?", "bn": "আপনি কোন রাজ্যে থাকেন?", "ta": "நீங்கள் எந்த மாநிலத்தில் வசிக்கிறீர்கள்?"}},
    "district": {"type": "text", "label": {"hi": "ज़िला", "bn": "জেলা", "ta": "மாவட்டம்"},
                 "ask": {"hi": "आपका ज़िला कौन सा है?", "bn": "আপনার জেলা কোনটা?", "ta": "உங்கள் மாவட்டம் எது?"}},
    "village": {"type": "text", "label": {"hi": "गाँव", "bn": "গ্রাম", "ta": "கிராமம்"},
                "ask": {"hi": "आपके गाँव का नाम क्या है?", "bn": "আপনার গ্রামের নাম কী?", "ta": "உங்கள் கிராமத்தின் பெயர் என்ன?"}},
    "aadhaar": {"type": "digits", "length": 12, "label": {"hi": "आधार नंबर", "bn": "আধার নম্বর", "ta": "ஆதார் எண்"}},
    "bank_account": {"type": "digits", "min_len": 9, "max_len": 18,
                     "label": {"hi": "बैंक खाता नंबर", "bn": "ব্যাংক অ্যাকাউন্ট নম্বর", "ta": "வங்கிக் கணக்கு எண்"}},
    "ifsc": {"type": "ifsc", "label": {"hi": "बैंक कोड", "bn": "ব্যাংক কোড", "ta": "வங்கிக் குறியீடு"},
             "ask": {"hi": "अब आपकी बैंक पासबुक पर लिखा छोटा कोड बोलिए। यह ग्यारह अक्षर का होता है, जैसे एस बी आई एन ज़ीरो।",
                     "bn": "এবার আপনার ব্যাংক পাসবুকে লেখা ছোট কোডটা বলুন। এটা এগারো অক্ষরের, যেমন এস বি আই এন জিরো।",
                     "ta": "இப்போது உங்கள் வங்கி பாஸ்புக்கில் எழுதியுள்ள சிறிய குறியீட்டைச் சொல்லுங்கள். இது பதினொரு எழுத்துகள், உதாரணமாக எஸ் பி ஐ என் ஜீரோ."}},
    "land_acres": {"type": "number", "min": 0.01, "max": 1000, "label": {"hi": "ज़मीन एकड़ में", "bn": "একরে জমি", "ta": "ஏக்கரில் நிலம்"},
                   "ask": {"hi": "आपके पास कितने एकड़ ज़मीन है?", "bn": "আপনার কত একর জমি আছে?", "ta": "உங்களிடம் எத்தனை ஏக்கர் நிலம் உள்ளது?"}},
    "mobile": {"type": "digits", "length": 10, "label": {"hi": "मोबाइल नंबर", "bn": "মোবাইল নম্বর", "ta": "மொபைல் எண்"}},
}

# Extra words that point at a field when the caller says which part is wrong.
FIELD_KEYWORDS = {
    "name": {"naam", "name", "नाम", "নাম", "பெயர்"},
    "age": {"umar", "age", "उम्र", "उमर", "বয়স", "வயது"},
    "gender": {"ling", "gender", "लिंग", "লিঙ্গ", "பாலினம்"},
    "state": {"rajya", "state", "राज्य", "রাজ্য", "மாநிலம்"},
    "district": {"zila", "jila", "district", "ज़िला", "जिला", "জেলা", "மாவட்டம்"},
    "village": {"gaon", "village", "गाँव", "गांव", "গ্রাম", "கிராமம்"},
    "aadhaar": {"aadhaar", "aadhar", "आधार", "আধার", "ஆதார்"},
    "bank_account": {"bank", "khata", "account", "बैंक", "खाता", "ব্যাংক", "অ্যাকাউন্ট", "வங்கி", "கணக்கு"},
    "ifsc": {"ifsc", "code", "कोड", "কোড", "குறியீடு"},
    "land_acres": {"zameen", "jameen", "land", "acre", "ज़मीन", "जमीन", "एकड़", "জমি", "একর", "நிலம்", "ஏக்கர்"},
    "mobile": {"mobile", "phone", "मोबाइल", "फोन", "फ़ोन", "মোবাইল", "ফোন", "மொபைல்"},
}

FORM_FIELDS = {
    "pm_kisan": ["name", "age", "gender", "state", "district", "village", "aadhaar",
                 "bank_account", "ifsc", "land_acres", "mobile"],
    "widow_pension": ["name", "age", "state", "district", "village", "aadhaar", "bank_account", "ifsc", "mobile"],
    "ujjwala": ["name", "age", "state", "district", "village", "aadhaar", "bank_account", "ifsc", "mobile"],
}

# Only PM-KISAN has the complete form in this prototype.
FULL_FORMS = {"pm_kisan"}


def eligible_schemes(profile: dict) -> list[str]:
    out = []
    if profile.get("is_farmer") and (profile.get("land_acres") or 0) > 0:
        out.append("pm_kisan")
    if profile.get("widow_in_family"):
        out.append("widow_pension")
    if profile.get("has_lpg") is False:
        out.append("ujjwala")
    return out[:3]
