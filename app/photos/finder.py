from __future__ import annotations

"""
Поиск фото для постов aviaru_bot через Wikimedia Commons.

Стратегия (в порядке приоритета):
1. Авиакомпания + модель ВС → "Belavia Airbus A330"
2. Только модель ВС         → "Airbus A330 aircraft"
3. Только авиакомпания      → "Belavia aircraft"
4. Ключевые слова из заголовка с суффиксом категории
5. Короткий запрос из самых длинных слов заголовка

Защита от повторов: PhotoFinder хранит множество уже использованных URL
внутри одного цикла — при повторе выбирает следующее фото из кандидатов.
"""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"

_AIRLINE_MAP = {
    "белавиа": "Belavia",
    "аэрофлот": "Aeroflot",
    "s7": "S7 Airlines",
    "победа": "Pobeda Airlines",
    "utair": "UTair",
    "ютэйр": "UTair",
    "уральские авиалинии": "Ural Airlines",
    "nordwind": "Nordwind Airlines",
    "азур эйр": "Azur Air",
    "smartavia": "Smartavia",
    "россия": "Rossiya Airlines",
    "red wings": "Red Wings",
    "азимут": "Azimuth Airlines",
    "iraero": "IrAero",
    "якутия": "Yakutia Airlines",
    "ангара": "Angara Airlines",
    "полярные авиалинии": "Polar Airlines",
    "turkish airlines": "Turkish Airlines",
    "lufthansa": "Lufthansa",
    "ryanair": "Ryanair",
    "wizz air": "Wizz Air",
    "easyjet": "EasyJet",
    "air france": "Air France",
    "british airways": "British Airways",
    "emirates": "Emirates",
    "qatar airways": "Qatar Airways",
    "flydubai": "flydubai",
    "latam": "LATAM Airlines",
    "delta": "Delta Air Lines",
    "united": "United Airlines",
    "american airlines": "American Airlines",
    "роскосмос": "Roscosmos",
    "spacex": "SpaceX",
    "boeing": "Boeing",
    "airbus": "Airbus",
}

_AIRCRAFT_PATTERNS = [
    r"\b(Airbus\s+A\d{3})(?:-\d{3}[A-Z]*)?(?:\s+(?:neo|XLR|LR|F))?\b",
    r"\b(Boeing\s+\d{3}(?:-\d{3}[A-Z]*)?)\b",
    r"\b(Superjet\s+\d{3})\b",
    r"\b(МС-21(?:-\d{3})?)\b",
    r"\b(Ил-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Ту-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Ан-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Ми-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Ка-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Embraer\s+(?:ERJ-\d{3}|E\d{3}))\b",
    r"\b(ATR\s+\d{2})\b",
    r"\b(Cessna\s+\d{3}[A-Z]*)\b",
    r"\b(Piper\s+[A-Z]{2}-\d{2}[A-Z0-9-]*)\b",
    r"\b(Bell\s+\d{3}[A-Z]*)\b",
    r"\b(Sikorsky\s+[A-Z0-9-]+)\b",
    r"\b(F-\d{2}[A-Z]*)\b",
    r"\b(Су-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(МиГ-\d{2,3}[А-Яа-яA-Z]*)\b",
    r"\b(Як-\d{2,3}[А-Яа-яA-Z]*)\b",
]

# Для некоторых организаций суффикс "aircraft" не подходит
_AIRLINE_SUFFIX_OVERRIDE = {
    "Roscosmos": "spacecraft",
    "SpaceX":    "rocket",
    "Boeing":    "aircraft",
    "Airbus":    "aircraft",
}

_STOP_WORDS = {
    "в", "на", "из", "за", "по", "от", "до", "для", "при", "под",
    "над", "об", "о", "и", "или", "но", "а", "с", "к", "у", "же",
    "то", "как", "что", "это", "не", "во", "со", "без", "через",
    "после", "перед", "между", "около", "вокруг",
    "новый", "новая", "новые", "новых", "новом",
    "первый", "первая", "первые", "первых",
    "российский", "российские", "российских", "российского",
    "стал", "стала", "стали", "будет", "будут", "является", "стать",
    "своего", "своей", "свои", "своих", "свой",
    "также", "еще", "уже", "более", "менее", "очень",
}

_CATEGORY_SUFFIX = {
    "space":    "space rocket launch",
    "military": "military aircraft",
    "uav":      "drone UAV",
    "tech":     "aircraft technology",
    "incident": "aircraft accident",
    "travel":   "airport terminal",
    "civil":    "civil aviation",
}


class PhotoFinder:
    def __init__(self, user_agent: str) -> None:
        self._headers = {"User-Agent": user_agent}
        self._used_urls: set[str] = set()

    def reset_used(self) -> None:
        """Сбросить кэш использованных фото (вызывать в начале каждого цикла)."""
        self._used_urls.clear()

    def find_photo(self, title: str, full_text: str, category: str) -> str | None:
        combined = f"{title} {full_text}"
        airline = self._extract_airline(combined)
        aircraft = self._extract_aircraft(combined)

        queries: list[str] = []

        if airline and aircraft:
            queries.append(f"{airline} {aircraft}")
        if aircraft:
            queries.append(f"{aircraft} aircraft")
        if airline:
            airline_suffix = _AIRLINE_SUFFIX_OVERRIDE.get(airline, "aircraft")
            queries.append(f"{airline} {airline_suffix}")

        kw = self._title_keywords(title, max_words=4)
        suffix = _CATEGORY_SUFFIX.get(category, "aviation")
        if kw:
            queries.append(f"{kw} {suffix}")
            queries.append(kw)

        short = self._title_short(title)
        if short and short not in queries:
            queries.append(short)

        for query in queries:
            url = self._wikimedia_unique(query)
            if url:
                logger.info("photo found | query=%r url=...%s", query, url[-40:])
                return url

        logger.info("photo: not found | title=%s", title[:60])
        return None

    def _wikimedia_unique(self, query: str) -> str | None:
        candidates = self._wikimedia_candidates(query, limit=20)
        for url in candidates:
            if url not in self._used_urls:
                self._used_urls.add(url)
                return url
        return None

    def _wikimedia_candidates(self, query: str, limit: int = 20) -> list[str]:
        try:
            params = {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": query,
                "gsrlimit": str(limit),
                "prop": "imageinfo",
                "iiprop": "url|mime|size",
                "iiurlwidth": "1200",
            }
            with httpx.Client(headers=self._headers, timeout=12.0) as client:
                resp = client.get(_WIKIMEDIA_API, params=params)
                resp.raise_for_status()
                data = resp.json()

            pages = data.get("query", {}).get("pages", {})
            if not pages:
                return []

            scored: list[tuple[float, str]] = []
            for page in pages.values():
                info_list = page.get("imageinfo", [])
                if not info_list:
                    continue
                info = info_list[0]
                mime = info.get("mime", "")
                if mime not in ("image/jpeg", "image/png"):
                    continue

                width = info.get("width", 0) or 0
                height = info.get("height", 1) or 1
                url = info.get("thumburl") or info.get("url")
                if not url:
                    continue

                ratio = width / height
                mime_bonus = 0.5 if mime == "image/jpeg" else 0.0
                size_penalty = -1.0 if width < 400 else 0.0
                score = ratio + mime_bonus + size_penalty

                scored.append((score, url))

            scored.sort(key=lambda x: x[0], reverse=True)
            return [url for _, url in scored]

        except Exception as exc:  # noqa: BLE001
            logger.debug("wikimedia error | query=%r error=%s", query, exc)
            return []

    @staticmethod
    def _extract_aircraft(text: str) -> str:
        for pattern in _AIRCRAFT_PATTERNS:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return ""

    @staticmethod
    def _extract_airline(text: str) -> str:
        text_lower = text.lower()
        for ru_name, en_name in _AIRLINE_MAP.items():
            if ru_name.lower() in text_lower:
                return en_name
        return ""

    @staticmethod
    def _title_keywords(title: str, max_words: int = 4) -> str:
        words = re.sub(r"[«»\"'.,!?;:()—–]", "", title).split()
        kw = [w for w in words if w.lower() not in _STOP_WORDS and len(w) > 3]
        return " ".join(kw[:max_words])

    @staticmethod
    def _title_short(title: str) -> str:
        words = re.sub(r"[«»\"'.,!?;:()—–]", "", title).split()
        kw = [w for w in words if w.lower() not in _STOP_WORDS and len(w) > 4]
        kw.sort(key=len, reverse=True)
        return " ".join(kw[:2])
