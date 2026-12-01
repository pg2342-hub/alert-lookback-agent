"""Load the OFAC SDN list (public, U.S. Treasury, legacy CSV layout) and screen names against it.

The snapshot in data/ofac/ is the real list (see data/ofac/manifest.json for the fetch date and
hashes). Both individuals and entities are loaded, because the parties on a bank's transactions
are as often companies as people. Vessels and aircraft are skipped.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .names import display, normalize, score

DATA = Path(__file__).resolve().parent.parent / "data" / "ofac"
NULL = "-0-"
THRESHOLD = 0.90


def _clean(v: str) -> str:
    v = v.strip()
    return "" if v == NULL else v


@dataclass
class Entry:
    uid: str
    name: str
    kind: str  # "individual" or "entity"
    programs: list[str]
    aliases: list[str] = field(default_factory=list)
    addresses: list[str] = field(default_factory=list)
    remarks: str = ""

    def facts(self) -> dict:
        return {
            "id": f"SDN-{self.uid}",
            "name": self.name,
            "kind": self.kind,
            "aliases": self.aliases,
            "programs": self.programs,
            "addresses": self.addresses,
            "remarks": self.remarks[:400],
        }

    @property
    def countries(self) -> set[str]:
        out = set()
        for a in self.addresses:
            c = a.rsplit(",", 1)[-1].strip().lower()
            if c:
                out.add(c)
        return out


def _read(name: str) -> list[list[str]]:
    with (DATA / name).open(encoding="latin-1", newline="") as f:
        return [r for r in csv.reader(f) if len(r) > 3]


@lru_cache(maxsize=1)
def load() -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    for r in _read("sdn.csv"):
        t = _clean(r[2])
        if t not in ("individual", ""):
            continue  # vessels and aircraft
        kind = "individual" if t == "individual" else "entity"
        e = Entry(r[0].strip(), _clean(r[1]), kind, [p.strip("[] ") for p in _clean(r[3]).split("] [") if p.strip("[] ")])
        e.remarks = _clean(r[11]) if len(r) > 11 else ""
        entries[e.uid] = e
    for r in _read("alt.csv"):
        e = entries.get(r[0].strip())
        if e and _clean(r[3]):
            e.aliases.append(_clean(r[3]))
    for r in _read("add.csv"):
        e = entries.get(r[0].strip())
        if e:
            line = ", ".join(p for p in (_clean(x) for x in r[2:5]) if p)
            if line:
                e.addresses.append(line)
    return entries


@lru_cache(maxsize=1)
def _index() -> list[tuple[str, str, list[str]]]:
    out = []
    for e in load().values():
        for n in [e.name, *e.aliases]:
            shown = display(n) if e.kind == "individual" else n
            out.append((e.uid, n, normalize(shown)))
    return out


_SUFFIXES = {"llc", "ltd", "limited", "inc", "co", "company", "corp", "corporation", "fze", "fzco", "sa", "gmbh", "plc"}


def _core(tokens: list[str]) -> list[str]:
    kept = [t for t in tokens if t not in _SUFFIXES]
    return kept or tokens


@lru_cache(maxsize=4096)
def screen(name: str, threshold: float = THRESHOLD) -> tuple[dict, ...]:
    """Every SDN entry whose name or alias scores at or above the threshold, best first.

    Legal-form suffixes (LLC, Limited, Inc) are ignored, as screening vendors do, so
    "Sierra Vista Trading LLC" still hits "SIERRA VISTA TRADING LIMITED".
    """
    tokens = _core(normalize(name))
    initials = {t[:1] for t in tokens}
    best: dict[str, tuple[float, str]] = {}
    for uid, listed, ltoks in _index():
        core = _core(ltoks)
        if not initials & {t[:1] for t in core}:
            continue
        s = score(tokens, core)
        if s >= threshold and s > best.get(uid, (0.0, ""))[0]:
            best[uid] = (s, listed)
    entries = load()
    hits = [dict(entries[uid].facts(), matched_name=listed, name_score=round(s, 3)) for uid, (s, listed) in best.items()]
    return tuple(sorted(hits, key=lambda h: (-h["name_score"], h["id"])))


def entry(sdn_id: str) -> Entry:
    return load()[sdn_id.removeprefix("SDN-")]
