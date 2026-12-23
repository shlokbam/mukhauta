"""Real values, kept in memory only and separated by user and chat."""
from collections import Counter
from threading import Lock


class _Chat:
    def __init__(self):
        self.labels = {}  # (type, normal form) -> label
        self.values = {}  # label -> value as first written
        self.counts = Counter()


class MemoryStore:
    def __init__(self):
        self._chats = {}
        self._lock = Lock()

    def label_for(self, user, chat, kind, normal, value):
        with self._lock:
            room = self._chats.setdefault((user, chat), _Chat())
            label = room.labels.get((kind, normal))
            if label is None:
                room.counts[kind] += 1
                label = f"{kind}_{room.counts[kind]}"
                room.labels[kind, normal] = label
                room.values[label] = value
            return label

    def value_of(self, user, chat, label):
        with self._lock:
            room = self._chats.get((user, chat))
            return room.values.get(label) if room else None
