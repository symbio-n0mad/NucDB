"""Die vier Zerfallsreihen (Standardbibliothek). Nicht Teil der zugesagten Lese-API."""

from __future__ import annotations

#: Anzeigename → Mutternuklid
SERIES = {"U-238-Reihe": "U-238", "U-235-Reihe": "U-235", "Th-232-Reihe": "Th-232", "Np-237-Reihe": "Np-237"}

#: Kleinster Zweiganteil, der noch zur Reihe zählt. Cluster-Emission (≤ 10⁻⁹) führt in *andere* Reihen:
#: Ra-226 → Pb-212 (¹⁴C) zöge sonst Tl-208 in die U-238-Reihe.
MIN_BRANCHING = 1e-9


def members(db, root: str) -> tuple[str, ...]:
    """Nuklide der Reihe bzw. Kette ab ``root``, ohne Cluster- und nur vermutete Zweige."""
    return db.chain(root, min_branching=MIN_BRANCHING, include_unknown=False).nuclides
