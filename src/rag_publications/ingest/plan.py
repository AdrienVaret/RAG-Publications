"""Comparaison entre les PDF présents sur le disque et les documents connus."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from rag_publications.store.db import KnownDoc


@dataclass
class IngestPlan:
    new: list[tuple[Path, str]] = field(default_factory=list)
    replaced: list[tuple[Path, str, str]] = field(default_factory=list)  # (chemin, nouveau hash, ancien hash)
    removed: list[tuple[str, str]] = field(default_factory=list)  # (hash, chemin)
    retry_failed: list[tuple[Path, str]] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    moved: list[tuple[str, str]] = field(default_factory=list)  # (hash, nouveau chemin relatif)
    exact_duplicates: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def to_process(self) -> list[tuple[Path, str]]:
        return self.new + [(p, h) for p, h, _ in self.replaced] + self.retry_failed


def rel_path(path: Path, pdf_dir: Path) -> str:
    try:
        return Path(path).relative_to(pdf_dir).as_posix()
    except ValueError:
        return Path(path).as_posix()


def plan_ingest(on_disk: list[tuple[Path, str]], known: dict[str, KnownDoc], pdf_dir: Path, force: bool) -> IngestPlan:
    plan = IngestPlan()

    def preference(item: tuple[Path, str]) -> tuple[int, int, str]:
        # Entre copies identiques : le chemin déjà connu, sinon le nom le plus court.
        path, h = item
        rel = rel_path(path, pdf_dir)
        is_known = h in known and known[h].path == rel
        return (0 if is_known else 1, len(rel), rel)

    seen: set[str] = set()
    unique: list[tuple[Path, str]] = []
    for path, h in sorted(on_disk, key=preference):
        if h in seen:
            plan.exact_duplicates.append((path, h))
        else:
            seen.add(h)
            unique.append((path, h))
    order = {p: i for i, (p, _) in enumerate(on_disk)}
    unique.sort(key=lambda item: order[item[0]])
    plan.exact_duplicates.sort(key=lambda item: order[item[0]])

    if force:
        plan.new = unique
        plan.removed = [(h, k.path) for h, k in known.items()]
        return plan

    known_by_path = {k.path: h for h, k in known.items()}
    taken: set[str] = set()  # anciens hash repris par un fichier remplacé
    for path, h in unique:
        rel = rel_path(path, pdf_dir)
        if h in known:
            if known[h].parse_status == "failed":
                plan.retry_failed.append((path, h))
            else:
                plan.unchanged.append(h)
            if known[h].path != rel:
                plan.moved.append((h, rel))
        elif rel in known_by_path and known_by_path[rel] not in seen:
            old = known_by_path[rel]
            plan.replaced.append((path, h, old))
            taken.add(old)
        else:
            plan.new.append((path, h))
    plan.removed = [(h, k.path) for h, k in known.items() if h not in seen and h not in taken]
    return plan
