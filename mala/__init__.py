"""Mala: a phone-call voice agent that fills government scheme forms."""
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # .env support is optional
    pass
