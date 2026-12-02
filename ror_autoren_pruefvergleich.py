"""Read-only comparison of the 120-case ROR pilot; no API or database access.

The output keeps name-identical candidates separate from old whole-part matches
and all unresolved candidates. No result is declared correct automatically.
"""

from collections import Counter, defaultdict
from pathlib import Path
import argparse
import csv
import os
import re
import unicodedata


ROOT = Path(os.environ.get("MIHUB2_ROOT", Path(__file__).resolve().parent))
PILOT = ROOT / "ror_autoren_pilot.csv"
TEILE = ROOT / "ror_autoren_mehrfach_teile.csv"
ZUSATZ = ROOT / "ror_autoren_zusatz_kandidaten.csv"
STANDARD_OUTPUT = ROOT / "ror_autoren_pruefvergleich.csv"


def lese(pfad):
    with pfad.open(newline="", encoding="utf-8-sig") as datei:
        return list(csv.DictReader(datei, delimiter=";"))


def name_norm(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"[^\W_]+", text, flags=re.UNICODE))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=STANDARD_OUTPUT)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Ausgabe existiert bereits: {args.output}")

    piloten = lese(PILOT)
    teile = lese(TEILE)
    zusatz = lese(ZUSATZ)
    if (len(piloten), len(teile), len(zusatz)) != (120, 150, 46):
        raise SystemExit(
            f"Unerwartete Eingabegrößen: "
            f"{len(piloten)}, {len(teile)}, {len(zusatz)}"
        )

    pro_fall_teile = defaultdict(list)
    pro_fall_zusatz = defaultdict(list)
    for row in teile:
        pro_fall_teile[int(row["pilot_nr"])].append(row)
    for row in zusatz:
        pro_fall_zusatz[int(row["pilot_nr"])].append(row)

    spalten = [
        "pilot_nr", "autor_id", "bisherige_methode", "affiliation_raw",
        "urspruengliche_ror_id", "ror_ids_aus_teilantworten",
        "ids_fuer_manuelle_pruefung",
        "neue_ids_mit_gleichem_anzeigenamen", "abweichende_name_zu_ror",
        "kandidaten_ohne_chosen", "nicht_abgefragte_kandidaten",
        "teilantworten_ersetzt_durch_einzelanfragen", "pruefstatus",
    ]
    status_zaehler = Counter()
    falschnamen = []
    new_ids = set()
    with args.output.open("w", newline="", encoding="utf-8") as datei:
        writer = csv.DictWriter(datei, fieldnames=spalten, delimiter=";")
        writer.writeheader()
        for nummer, pilot in enumerate(piloten, 1):
            alt_teile = pro_fall_teile[nummer]
            neu = pro_fall_zusatz[nummer]
            if not alt_teile or any(
                row["autor_id"] != pilot["autor_id"]
                for row in alt_teile + neu
            ):
                raise SystemExit(f"Pilot {nummer}: fehlende Teile oder ID-Konflikt")

            # A whole-part ROR choice is kept as baseline evidence. If that part
            # was split into name candidates, it is not silently carried into
            # the filtered ID list (see original false match in pilot 19).
            gesplittete_teile = {int(row["teil_nr"]) for row in neu}
            alte_ids = {row["ror_id"] for row in alt_teile if row["ror_id"]}
            vorlaeufige_ids = {
                row["ror_id"] for row in alt_teile
                if row["ror_id"] and int(row["teil_nr"]) not in gesplittete_teile
            }
            neue_gleiche_ids = set()
            abweichend = []
            ohne_chosen = []
            nicht_abgefragt = []
            for row in neu:
                if row["pruefhinweis"]:
                    nicht_abgefragt.append(row["kandidat"])
                elif row["fehler"]:
                    ohne_chosen.append(f"{row['kandidat']} [API-Fehler]")
                elif row["ror_id"]:
                    if name_norm(row["kandidat"]) == name_norm(row["ror_name"]):
                        vorlaeufige_ids.add(row["ror_id"])
                        if row["ror_id"] not in alte_ids:
                            neue_gleiche_ids.add(row["ror_id"])
                            new_ids.add((nummer, row["ror_id"]))
                    else:
                        abweichend.append(
                            f"{row['kandidat']} => {row['ror_name']} "
                            f"({row['ror_id']})"
                        )
                        falschnamen.append(nummer)
                else:
                    ohne_chosen.append(row["kandidat"])

            if nicht_abgefragt or abweichend or ohne_chosen:
                status = "manuelle_nachpruefung"
            elif neu:
                status = "alle_kandidaten_anzeigename_gleich"
            else:
                status = "keine_zusatzkandidaten"
            status_zaehler[status] += 1
            writer.writerow({
                "pilot_nr": nummer,
                "autor_id": pilot["autor_id"],
                "bisherige_methode": pilot["bisherige_methode"],
                "affiliation_raw": pilot["affiliation_raw"],
                "urspruengliche_ror_id": pilot["ror_id"],
                "ror_ids_aus_teilantworten": " | ".join(sorted(alte_ids)),
                "ids_fuer_manuelle_pruefung": " | ".join(sorted(vorlaeufige_ids)),
                "neue_ids_mit_gleichem_anzeigenamen": " | ".join(
                    sorted(neue_gleiche_ids)
                ),
                "abweichende_name_zu_ror": " | ".join(abweichend),
                "kandidaten_ohne_chosen": " | ".join(ohne_chosen),
                "nicht_abgefragte_kandidaten": " | ".join(nicht_abgefragt),
                "teilantworten_ersetzt_durch_einzelanfragen": ",".join(
                    str(n) for n in sorted(gesplittete_teile)
                ),
                "pruefstatus": status,
            })

    print("Status:", dict(status_zaehler))
    print(
        f"{len(new_ids)} neue IDs mit genau gleichem Anzeigenamen "
        f"in {len({n for n, _ in new_ids})} Fällen"
    )
    print(
        f"Namensabweichungen in {len(set(falschnamen))} Fällen: "
        + ", ".join(str(n) for n in sorted(set(falschnamen)))
    )
    print(f"Vergleich: {args.output}")
    print("Keine ROR-Anfrage und keine Datenbankänderung.")


if __name__ == "__main__":
    main()
