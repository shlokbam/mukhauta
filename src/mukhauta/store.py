"""Real values, kept in memory only and separated by user and chat."""
from collections import Counter
from threading import Lock

from .types import now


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
                    room.values[label] = (kind, value, now())
                labels.append(label)
            return labels

    def values_of(self, user, chat, labels):
        with self._lock:
            room = self._users.get(user, {}).get(chat)
            return {label: room.values[label][1] for label in labels if label in room.values} if room else {}

    def known(self, user, chat):
        with self._lock:
            room = self._users.get(user, {}).get(chat)
            return [(kind, value) for kind, value, _ in room.values.values()] if room else []

    def record(self, user, action, entries, *, app="", tool=""):
        with self._lock:
            self._log.setdefault(user, []).extend(
                {"time": now(), "action": action, "label": label, "type": kind, "why": why, "app": app, "tool": tool}
                for label, kind, why in entries)

    def my_data(self, user):
        with self._lock:
            return [{"type": kind, "label": label, "value": value, "added": added}
                    for room in self._users.get(user, {}).values()
                    for label, (kind, value, added) in room.values.items()]

    def history(self, user):
        with self._lock:
            return [dict(event) for event in self._log.get(user, [])]

    def clean_up(self, values_before, log_before):
        """Remove what is older than these times. Label numbers are not reused."""
        done = {"values": 0, "log_entries": 0}
        with self._lock:
            for room in (room for rooms in self._users.values() for room in rooms.values()):
                old = {x for x, (_, _, added) in room.values.items() if values_before and added < values_before}
                room.values = {x: v for x, v in room.values.items() if x not in old}
                room.labels = {k: x for k, x in room.labels.items() if x not in old}
                done["values"] += len(old)
            for user, log in self._log.items():
                self._log[user] = [e for e in log if not log_before or e["time"] >= log_before]
                done["log_entries"] += len(log) - len(self._log[user])
        return done

    def delete(self, user, keep_log=False):
        with self._lock:
            # Nothing here outlives the program, so there is no log to keep.
            rooms, log = self._users.pop(user, {}), self._log.pop(user, [])
            return {"deleted_at": now(), "key_destroyed": False,
                    "values": sum(len(room.values) for room in rooms.values()), "log_entries": len(log)}
