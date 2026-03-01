from __future__ import annotations

REQUIRED_HASHTAGS = ("#авиация", "#небонаграни")


def validate(text: str, min_words: int = 60) -> tuple[bool, str]:
    words = text.split()
    if len(words) < min_words:
        return False, f"too_short (got {len(words)}, need {min_words})"
    if len(words) > 400:
        return False, f"too_long (got {len(words)})"
    if any(tag not in text for tag in REQUIRED_HASHTAGS):
        missing = [t for t in REQUIRED_HASHTAGS if t not in text]
        return False, f"missing_hashtags: {missing}"
    return True, "ok"
