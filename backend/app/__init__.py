import os

# pydantic-ai prints a promo banner on first run; keep server logs clean.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
