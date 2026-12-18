"""Kernniveaus und Gammaübergänge von der IAEA LiveChart-API holen (ENSDF, adoptierte Niveaus), mit Zwischenspeicher.

Je Kern (Z, A) zwei Abfragen: ``fields=levels`` und ``fields=gammas``. Jede Antwort wird als
``<A><symbol>_levels.csv`` bzw. ``<A><symbol>_gammas.csv`` gespeichert, auch die Antwort „0“ (keine Daten).
Vorhandene Dateien werden nicht erneut geladen, ein abgebrochener Lauf setzt also fort. Höchstens drei
Verbindungen gleichzeitig.

Die Daten sind nur für lokale Datenbanken gedacht (Quelle ``ENSDF-LEVELS``, KONZEPT Abschnitt 14)::

    nucdb fetch levels --out db-source/levels
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .livechart_fetch import code
from . import livechart_fetch

API = "https://nds.iaea.org/relnsd/v1/data?fields={kind}&nuclides={code}"
KINDS = ("levels", "gammas")
MAX_WORKERS = 3


def file_name(z: int, a: int, kind: str) -> str:
    return f"{code(z, a)}_{kind}.csv"


def targets(db_path: Path | None = None) -> list[tuple[int, int]]:
    """Alle Kerne (Z, A) der Datenbank, auch stabile; Isomere zählen zu ihrem Kern."""
    from ..db import NucDB
    db = NucDB(db_path, overlay=False, sources="all") if db_path else NucDB(overlay=False, sources="all")
    return sorted({(n.z, n.a) for n in db.nuclides()})


def fetch_one(z: int, a: int, kind: str, out: Path, *, retries: int = 3) -> Path:
    target = out / file_name(z, a, kind)
    if target.is_file():
        return target
    # gleiche Abrufroutine wie für die Zerfallsstrahlung, nur andere Adresse
    url = API.format(kind=kind, code=code(z, a))
    return livechart_fetch.download(url, target, retries=retries)


def missing(out: Path, nuclei: list[tuple[int, int]]) -> list[tuple[int, int, str]]:
    return [(z, a, k) for z, a in nuclei for k in KINDS if not (out / file_name(z, a, k)).is_file()]


def fetch(out: str | Path, db_path: str | Path | None = None, *, workers: int = MAX_WORKERS, delay: float = 0.25,
          log=print) -> int:
    """Fehlende Antworten holen; Rückgabe: Zahl der Fehler."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    nuclei = targets(Path(db_path) if db_path else None)
    todo = missing(out, nuclei)
    log(f"{len(nuclei)} Kerne, {len(nuclei) * len(KINDS)} Abfragen, davon {len(todo)} noch offen")
    failed = done = 0

    def work(job):
        fetch_one(*job, out)
        time.sleep(delay)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, MAX_WORKERS))) as ex:
        futs = {ex.submit(work, j): j for j in todo}
        for fut in as_completed(futs):
            done += 1
            try:
                fut.result()
            except Exception as e:  # noqa: BLE001 - weitermachen, am Ende melden
                failed += 1
                z, a, k = futs[fut]
                log(f"FEHLER {code(z, a)} {k}: {e}")
            if done % 500 == 0:
                log(f"{done}/{len(todo)}")
    log(f"fertig, {failed} Fehler" + (" (erneut aufrufen setzt fort)" if failed else ""))
    return failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", help="Datenbank, deren Kerne abgefragt werden (Standard: wie NucDB())")
    ap.add_argument("--out", required=True, help="Zwischenspeicher für die CSV-Antworten")
    ap.add_argument("--workers", type=int, default=MAX_WORKERS, help="gleichzeitige Verbindungen (höchstens 3)")
    ap.add_argument("--delay", type=float, default=0.25, help="Pause je Verbindung zwischen Abfragen in s")
    args = ap.parse_args(argv)
    return 1 if fetch(args.out, args.db, workers=args.workers, delay=args.delay,
                      log=lambda s: print(s, flush=True)) else 0


if __name__ == "__main__":
    sys.exit(main())
