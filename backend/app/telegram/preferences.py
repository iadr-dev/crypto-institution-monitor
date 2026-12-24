"""Per-chat settings (alerts on/off, muted wallets), persisted to a small JSON file.

Writes go to a temp file then atomically replace the original, so a crash mid-write
can never leave a corrupt file behind.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class ChatPreferences:
    alerts_enabled: bool = True
    muted: set[str] = field(default_factory=set)  # wallet addresses


class PreferencesStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._chats: dict[int, ChatPreferences] = self._load()

    def get(self, chat_id: int) -> ChatPreferences:
        return self._chats.setdefault(chat_id, ChatPreferences())

    def set_alerts(self, chat_id: int, enabled: bool) -> None:
        self.get(chat_id).alerts_enabled = enabled
        self._save()

    def set_muted(self, chat_id: int, address: str, muted: bool) -> None:
        prefs = self.get(chat_id)
        if muted:
            prefs.muted.add(address)
        else:
            prefs.muted.discard(address)
        self._save()

    def _load(self) -> dict[int, ChatPreferences]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return {
                int(chat_id): ChatPreferences(bool(p.get("alerts_enabled", True)), set(p.get("muted", [])))
                for chat_id, p in raw.items()
            }
        except (OSError, ValueError, AttributeError):
            log.exception("Could not read %s, starting with defaults", self._path)
            return {}

    def _save(self) -> None:
        payload = {
            str(chat_id): {"alerts_enabled": p.alerts_enabled, "muted": sorted(p.muted)}
            for chat_id, p in self._chats.items()
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            log.exception("Could not persist preferences to %s", self._path)
