"""Policy packs: what to find, who may see it, and how long to keep it."""
from dataclasses import dataclass
from pathlib import Path

import yaml

from .tools import ToolRules
from .types import TYPES, PolicyError

_PACKS = Path(__file__).with_name("policies")
_READY = ("dpdp", "gdpr")


@dataclass(frozen=True)
class Policy:
    name: str
    find: frozenset
    tools: ToolRules
    when_unsure: str = "mask"
    keep_log_days: int | None = None
    keep_values_days: int | None = None
    keep_log_after_delete: bool = False


def load_policy(source):
    """A ready pack ("dpdp", "gdpr"), the path of a company's own file, or the same settings as a dictionary."""
    if isinstance(source, Policy):
        return source
    if isinstance(source, str) and source in _READY:
        return _build(_read(_PACKS / f"{source}.yaml"))
    if isinstance(source, dict):
        settings = dict(source)
    elif isinstance(source, (str, Path)) and Path(source).is_file():
        settings = _read(Path(source))
    else:
        raise PolicyError(f"there is no policy file or pack called {source!r}. Ready packs: {', '.join(_READY)}")
    base = settings.pop("extends", None)
    if base is not None:
        if base not in _READY:
            raise PolicyError(f"cannot extend {base!r}. Ready packs: {', '.join(_READY)}")
        settings = {**_read(_PACKS / f"{base}.yaml"), **settings}
    return _build(settings)


def _build(settings):
    unknown = set(settings) - set(Policy.__dataclass_fields__)
    if unknown:
        raise PolicyError(f"unknown settings: {', '.join(sorted(map(str, unknown)))}")
    find = settings.get("find")
    if not isinstance(find, list) or not find or not all(isinstance(kind, str) for kind in find):
        raise PolicyError("find must list at least one type of data")
    if not TYPES.issuperset(find):
        raise PolicyError(f"find has unknown types: {', '.join(sorted(set(find) - TYPES))}. "
                          f"Known: {', '.join(sorted(TYPES))}")
    if not isinstance(settings.get("name"), str):
        raise PolicyError("name must be text")
    if settings.get("when_unsure", "mask") not in ("mask", "leave"):
        raise PolicyError("when_unsure must be mask or leave")
    for key in ("keep_log_days", "keep_values_days"):
        days = settings.get(key)
        if days is not None and (type(days) is not int or days < 1):
            raise PolicyError(f"{key} must be a whole number of days, or null for no limit")
    if not isinstance(settings.get("keep_log_after_delete", False), bool):
        raise PolicyError("keep_log_after_delete must be true or false")
    find = frozenset(find)
    return Policy(**{**settings, "find": find, "tools": ToolRules(settings.get("tools") or {}, find)})


class _Loader(yaml.SafeLoader):
    """Plain data only, and no setting twice: YAML would silently use the last."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        for key in keys:
            if keys.count(key) > 1:
                raise yaml.YAMLError(f"{key} is written twice")
        return super().construct_mapping(node, deep)


def _read(path):
    try:
        settings = yaml.load(path.read_text(encoding="utf-8"), _Loader)
    except (yaml.YAMLError, OSError, ValueError, TypeError) as error:
        raise PolicyError(f"could not read {path.name}: {error}") from None
    if not isinstance(settings, dict):
        raise PolicyError(f"{path.name} must contain settings such as find and tools")
    return settings
