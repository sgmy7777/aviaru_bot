from __future__ import annotations

"""
Поиск фото для постов aviaru_bot через Wikimedia Commons.

Стратегия (в порядке приоритета):
1. Извлекаем из статьи: авиакомпанию + модель ВС → "Belavia Airbus A330"
2. Извлекаем модель ВС → "Airbus A330"
3. Извлекаем авиакомпанию → "Belavia aircraft"
4. Поиск по ключевым словам заголовка → "Superjet 100 aircraft"
5. None — публикуем без фото
"""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"

# Известные авиакомпании: русское название → английское для поиска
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
    "turkish airlines": "Turkish Airlines",
    "türk hava yolları": "Turkish Airlines",
    "lufthansa": "Lufthansa",
    "ryanair": "Ryanair",
    "wizz air": "Wizz Air",
    "easyjet": "EasyJet",
    "air france": "Air France",
    "british airways": "British Airways",
    "emirates": "Emirates",
    "qatar airways": "Qatar Airways",
    "latam": "LATAM Airlines",
    "delta": "Delta Air Lines",
    "united": "United Airlines",
    "american airlines": "American Airlines",
}

# Модели ВС: паттерны для поиска в тексте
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

# Ключевые слова по категориям для fallback-поиска
_CATEGORY_KEYWORDS = {
    "civil":    "civil aviation airport",
    "travel":   "airport terminal passengers",
    "tech":     "aircraft technology aviation",
    "military": "military aircraft fighter jet",
    "space":    "rocket spacecraft launch",
    "incident": "aircraft incident aviation",
    "uav":      "drone UAV unmanned aircraft",
}


class PhotoFinder:
    def __init__(self, user_agent: str) -> None:
        self._headers = {"User-Agent": user_agent}

    def find_photo(self, title: str, full_text: str, category: str) -> str | None:
        """
        Ищет фото по контексту статьи.

        Args:
            title:     заголовок статьи (русский)
            full_text: полный текст статьи
            category:  категория (civil/military/space/uav/...)
        """
        combined = f"{title} {full_text}"

        airline = self._extract_airline(combined)
        aircraft = self._extract_aircraft(combined)

        # 1. Авиакомпания + модель ВС
        if airline and aircraft:
            url = self._wikimedia(f"{airline} {aircraft}")
            if url:
                logger.info("photo: airline+aircraft | query=%s %s", airline, aircraft)
                return url

        # 2. Только модель ВС
        if aircraft:
            url = self._wikimedia(f"{aircraft} aircraft")
            if url:
                logger.info("photo: aircraft only | query=%s", aircraft)
                return url

        # 3. Только авиакомпания
        if airline:
            url = self._wikimedia(f"{airline} aircraft")
            if url:
                logger.info("photo: airline only | query=%s", airline)
                return url

        # 4. Ключевые слова из заголовка — уникальный запрос для каждой статьи
        kw_query = self._title_to_query(title, category)
        if kw_query:
            url = self._wikimedia(kw_query)
            if url:
                logger.info("photo: title keywords | query=%s", kw_query)
                return url

        # 5. Fallback — более короткий запрос из заголовка без суффикса категории
        short_query = self._title_short_query(title)
        if short_query:
            url = self._wikimedia(short_query)
            if url:
                logger.info("photo: short title query | query=%s", short_query)
                return url

        logger.info("photo: not found | title=%s", title[:50])
        return None

    # ──────────────────────────────────────────────
    # Wikimedia Commons API
    # ──────────────────────────────────────────────

    def _wikimedia(self, query: str) -> str | None:
        try:
            params = {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",   # File namespace
                "gsrsearch": query,
                "gsrlimit": "8",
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
                return None

            candidates = []
            for page in pages.values():
                info_list = page.get("imageinfo", [])
                if not info_list:
                    continue
                info = info_list[0]
                mime = info.get("mime", "")
                if mime not in ("image/jpeg", "image/png"):
                    continue
                # Предпочитаем горизонтальные фото (ширина > высота)
                width = info.get("width", 0)
                height = info.get("height", 1)
                url = info.get("thumburl") or info.get("url")
                if url:
                    candidates.append((width / max(height, 1), url))

            if not candidates:
                return None

            # Берём самое широкое (горизонтальное) фото
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1]

        except Exception as exc:  # noqa: BLE001
            logger.debug("wikimedia error | query=%r error=%s", query, exc)
            return None

    # ──────────────────────────────────────────────
    # Извлечение данных из текста
    # ──────────────────────────────────────────────

    @staticmethod
    def _extract_aircraft(text: str) -> str:
        """Находит модель ВС в тексте статьи."""
        for pattern in _AIRCRAFT_PATTERNS:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return ""

    @staticmethod
    def _extract_airline(text: str) -> str:
        """Находит авиакомпанию в тексте, возвращает английское название."""
        text_lower = text.lower()
        for ru_name, en_name in _AIRLINE_MAP.items():
            if ru_name.lower() in text_lower:
                return en_name
        return ""

    @staticmethod
    def _title_to_query(title: str, category: str) -> str:
        """
        Строит поисковый запрос из заголовка + суффикс категории.
        Приоритет — имена собственные и технические термины.
        """
        stop_words = {
            "в", "на", "из", "за", "по", "от", "до", "для", "при", "под",
            "над", "об", "о", "и", "или", "но", "а", "с", "к", "у", "же",
            "то", "как", "что", "это", "не", "во", "со", "без", "через",
            "после", "перед", "между", "около", "вокруг", "новый", "новая",
            "новые", "первый", "первая", "первые", "российский", "российские",
            "стал", "стала", "стали", "будет", "будут", "является", "стать",
            "своего", "своей", "свои", "своих",
        }
        suffix_map = {
            "space":    "space launch",
            "military": "military aircraft",
            "uav":      "drone UAV",
            "tech":     "aircraft technology",
            "incident": "aircraft accident",
            "travel":   "airport",
            "civil":    "aviation",
        }
        words = re.sub(r"[«»\"'.,!?;:()—–]", "", title).split()
        keywords = [w for w in words if w.lower() not in stop_words and len(w) > 3]
        suffix = suffix_map.get(category, "aviation")
        query = " ".join(keywords[:4])
        return f"{query} {suffix}".strip() if query else ""

    @staticmethod
    def _title_short_query(title: str) -> str:
        """
        Короткий запрос из 2-3 самых длинных слов заголовка.
        Используется как последний запасной вариант перед отказом от фото.
        """
        stop_words = {
            "в", "на", "из", "за", "по", "от", "до", "для", "при", "под",
            "над", "об", "о", "и", "или", "но", "а", "с", "к", "у",
            "это", "не", "во", "со", "без",
        }
        words = re.sub(r"[«»\"'.,!?;:()—–]", "", title).split()
        keywords = [w for w in words if w.lower() not in stop_words and len(w) > 4]
        # Берём 2 самых длинных слова — они обычно самые информативные
        keywords.sort(key=len, reverse=True)
        return " ".join(keywords[:2]) if keywords else ""
