"""Bilingual JSON localization manager (Vietnamese default / English) with hot-switching."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List

from core.models import get_resource_path


class I18nManager:
    """Loads locales/<lang>.json and notifies subscribers on live language switch."""

    SUPPORTED_LANGUAGES = ("vi", "en")

    def __init__(self, initial_lang: str = "vi", locales_dir: Path | None = None) -> None:
        self._locales_dir = locales_dir or get_resource_path("locales")
        self._translations: Dict[str, Dict[str, str]] = {}
        self._listeners: List[Callable[[str], None]] = []
        self._lang = initial_lang if initial_lang in self.SUPPORTED_LANGUAGES else "vi"
        self._load_all()

    def _load_all(self) -> None:
        for code in self.SUPPORTED_LANGUAGES:
            path = self._locales_dir / f"{code}.json"
            if path.exists():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    self._translations[code] = self._flatten(raw)
                except Exception:
                    self._translations[code] = {}
            else:
                self._translations[code] = {}

    @classmethod
    def _flatten(cls, data: Dict[str, Any], prefix: str = "") -> Dict[str, str]:
        flat: Dict[str, str] = {}
        for key, value in data.items():
            full_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                flat.update(cls._flatten(value, full_key))
            else:
                flat[full_key] = str(value)
        return flat

    @property
    def language(self) -> str:
        return self._lang

    def set_language(self, lang: str) -> None:
        if lang not in self.SUPPORTED_LANGUAGES or lang == self._lang:
            return
        self._lang = lang
        for callback in list(self._listeners):
            callback(lang)

    def subscribe(self, callback: Callable[[str], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[str], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def t(self, key: str, **kwargs: Any) -> str:
        """Translate a dotted key with optional format placeholders."""
        text = self._translations.get(self._lang, {}).get(key)
        if text is None:
            fallback_lang = "en" if self._lang != "en" else "vi"
            text = self._translations.get(fallback_lang, {}).get(key, key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception:
                return text
        return text
