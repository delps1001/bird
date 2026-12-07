"""Build assets/birdnet_species.tsv, the species table the BirdNET-Go reader uses.

Needs only the standard library, a birdnet-go checkout, and the global BirdNET+
v3.0 label file (full/birdnet-plus-v3.0.1-labels-b1.txt in the Hugging Face repo
tphakala/BirdNET-Plus-V3.0):

    python scripts/build_species_table.py ~/src/birdnet-go ~/Downloads/v3-labels.txt

Every scientific name that BirdNET v2.4, BirdNET+ v3.0 or BirdNET-Go's alias map
can produce gets one row: scientific name, common name, 1 for birds / 0 for
everything else (frogs, insects, mammals, engine noise...).

Birds known to v2.4 keep their v2.4 (American) common name whichever name a model
uses, because art files and lifetime totals are keyed by it. v3.0 alone would
call them "Grey Catbird", "Common Starling" or "Eastern Screech Owl".
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"

# Species split since v2.4, where the American bird got a new scientific name (so
# no alias exists), plus v3.0-only birds whose American name differs.
OVERRIDES = {
    "Alle alle": "Dovekie",
    "Astur atricapillus": "Northern Goshawk",
    "Larus smithsonianus": "Herring Gull",
    "Numenius hudsonicus": "Whimbrel",
    "Setophaga aestiva": "Yellow Warbler",
    "Tyto furcata": "Barn Owl",
}


def read_labels(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.strip().split("_", 1) for line in lines if "_" in line)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("birdnet_go", type=Path, help="birdnet-go checkout")
    parser.add_argument("v3_labels", type=Path, help="BirdNET+ v3.0 global label file")
    args = parser.parse_args()

    v2 = read_labels(ASSETS / "BirdNET_GLOBAL_6K_V2.4_Labels_en_us.txt")
    v3 = read_labels(args.v3_labels)
    fauna = args.birdnet_go / "internal/openfauna/data"
    aliases: dict[str, str] = json.loads((fauna / "aliases.json").read_text())
    genera = json.loads(
        (args.birdnet_go / "internal/classifier/data/genus_taxonomy.json").read_text()
    )["genera"]
    species_class = {s: g["class"] for g in genera.values() for s in g["species"]}
    with gzip.open(fauna / "metadata.jsonl.gz", "rt", encoding="utf-8") as f:
        fauna_class = {r["scientific_name"]: r["taxonomy"]["class"] for r in map(json.loads, f)}

    synonyms = defaultdict(set)
    for old, new in aliases.items():
        synonyms[new] |= {old, new}

    def same_species(name: str) -> list[str]:
        """The name itself, then its canonical form, then other synonyms."""
        canonical = aliases.get(name, name)
        return list(dict.fromkeys([name, canonical, *sorted(synonyms[canonical])]))

    def common_name(name: str) -> str:
        names = same_species(name)
        for table in (OVERRIDES, v2, v3):
            for n in names:
                if n in table:
                    return table[n]
        raise KeyError(name)

    def is_bird(name: str) -> bool:
        # Exact species first: genus names are reused across kingdoms (OpenFauna's
        # class data calls Sandhill Crane, Antigone canadensis, a clam).
        for n in same_species(name):
            if n in species_class:
                return species_class[n] == "Aves"
        genus = genera.get(name.split()[0].lower())
        if genus:
            return genus["class"] == "Aves"
        return any(fauna_class.get(n) == "Aves" for n in same_species(name))

    known = {n for name in (*v2, *v3) for n in same_species(name)}
    out = ASSETS / "birdnet_species.tsv"
    with out.open("w", encoding="utf-8") as f:
        for name in sorted(known):
            f.write(f"{name}\t{common_name(name)}\t{int(is_bird(name))}\n")
    print(f"{len(known)} names -> {out}")


if __name__ == "__main__":
    main()
