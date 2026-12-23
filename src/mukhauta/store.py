"""Real values, kept in memory only and separated by user and chat."""
from collections import Counter
from datetime import datetime, timezone
from threading import Lock


class _Chat:
    def __init__(self):
        self.labels = {}  # (type, normal form) -> label
        self.values = {}  # label -> (type, value as first written, time)
        self.counts = Counter()


class MemoryStore:
    """For quick trials. Everything is gone when the program stops. See Vault."""

    def __init__(self):
        self._users = {}  # user -> {chat: _Chat}
        self._log = {}
        self._lock = Lock()

    def labels_for(self, user, chat, items):
        with self._lock:
            room = self._users.setdefault(user, {}).setdefault(chat, _Chat())
            labels = []
            for kind, normal, value in items:
                label = room.labels.get((kind, normal))
                if label is None:
                    room.counts[kind] += 1
                    label = f"{kind}_{room.counts[kind]}"
                    room.labels[kind, normal] = label
                    room.values[label] = (kind, value, _now())
                labels.append(label)
            return labels

    def values_of(self, user, chat, labels):
        with self._lock:
            room = self._users.get(user, {}).get(chat)
            return {label: room.values[label][1] for label in labels if label in room.values} if room else {}

    def record(self, user, action, entries):
        with self._lock:
            self._log.setdefault(user, []).extend(
                {"time": _now(), "action": action, "label": label, "type": kind, "why": why}
                for label, kind, why in entries)

    def my_data(self, user):
        with self._lock:
            return [{"type": kind, "label": label, "value": value, "added": added}
                    for room in self._users.get(user, {}).values()
                    for label, (kind, value, added) in room.values.items()]

    def history(self, user):
        with self._lock:
            return [dict(event) for event in self._log.get(user, [])]

    def delete(self, user):
        with self._lock:
            rooms, log = self._users.pop(user, {}), self._log.pop(user, [])
            return {"deleted_at": _now(), "key_destroyed": False,
                    "values": sum(len(room.values) for room in rooms.values()), "log_entries": len(log)}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
