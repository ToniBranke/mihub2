from contextlib import closing
from pathlib import Path
import csv
import re
import sqlite3
import time

import requests


ROOT = Path(__file__).resolve().parent
DB = ROOT / "mihub2.db"
OUTPUT = ROOT / "ror_autoren_pilot.csv"
ROR_URL = "https://api.ror.org/v2/organizations"

# Zuerst einfache Forschungsverdachtsfälle, zusätzlich einige Konfliktfälle
# zum Vergleich. Konfliktfälle werden dadurch nicht freigegeben.
GRUPPEN = {
    "forschung_muster": 100,
    "forschung_konflikt": 20,
}

KONTAKT = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?!\w)"
    r"|(?:https?://|www\.)\S+",
    re.IGNORECASE,
)


def ror_name(organisation):
    namen = organisation.get("names") or []
    for name in namen:
        if "ror_display" in (name.get("types") or []):
            return name.get("value") or ""
    return namen[0].get("value", "") if namen else ""


def ror_anfrage(session, affiliation):
    response = session.get(
        ROR_URL,
        params={"affiliation": affiliation},
        timeout=(5, 30),
    )
    response.raise_for_status()

    daten = response.json()
    gewaehlt = [
        item for item in (daten.get("items") or [])
        if item.get("chosen") is True
    ]

    ergebnis = {
        "chosen_anzahl": len(gewaehlt),
        "ror_id": "",
        "ror_name": "",
        "ror_typen": "",
        "ror_status": "",
        "matching_type": "",
        "ror_substring": "",
    }

    if len(gewaehlt) == 1:
        item = gewaehlt[0]
        organisation = item.get("organization") or {}
        ergebnis.update({
            "ror_id": organisation.get("id") or "",
            "ror_name": ror_name(organisation),
            "ror_typen": ", ".join(organisation.get("types") or []),
            "ror_status": organisation.get("status") or "",
            "matching_type": item.get("matching_type") or "",
            "ror_substring": item.get("substring") or "",
        })

    return ergebnis


if OUTPUT.exists():
    raise SystemExit(
        f"{OUTPUT} existiert bereits. Bitte zuerst ansehen oder umbenennen."
    )

with closing(
    sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
) as con:
    con.execute("PRAGMA query_only=ON")

    stichprobe = []
    for methode, anzahl in GRUPPEN.items():
        zeilen = con.execute(
            """
            SELECT autor_klassifikation_id, match_methode, affiliation_raw
            FROM "kategorie_quarantäne"
            WHERE kategorie_vermutung = 'Forschung'
              AND "geprüft_am" IS NULL
              AND match_methode = ?
              AND affiliation_raw IS NOT NULL
              AND TRIM(affiliation_raw) <> ''
            ORDER BY RANDOM()
            LIMIT ?
            """,
            (methode, anzahl),
        ).fetchall()
        stichprobe.extend(zeilen)

spalten = [
    "autor_id", "bisherige_methode", "affiliation_raw",
    "ror_anfrage", "chosen_anzahl", "ror_id", "ror_name",
    "ror_typen", "ror_status", "matching_type",
    "ror_substring", "fehler",
]

cache = {}
api_aufrufe = 0

with requests.Session() as session, OUTPUT.open(
    "w", encoding="utf-8", newline=""
) as datei:
    writer = csv.DictWriter(datei, fieldnames=spalten, delimiter=";")
    writer.writeheader()

    for autor_id, methode, raw in stichprobe:
        # Nur Kontaktangaben entfernen; Organisation und Kontext bleiben erhalten.
        anfrage = " ".join(KONTAKT.sub(" ", raw).split())
        schluessel = anfrage.casefold()

        if schluessel not in cache:
            try:
                cache[schluessel] = ror_anfrage(session, anfrage)
            except (requests.RequestException, ValueError, TypeError) as exc:
                cache[schluessel] = {"fehler": str(exc)}

            api_aufrufe += 1
            time.sleep(0.3)  # Deutlich unter dem öffentlichen ROR-Limit

        writer.writerow({
            "autor_id": autor_id,
            "bisherige_methode": methode,
            "affiliation_raw": raw,
            "ror_anfrage": anfrage,
            **cache[schluessel],
        })
        datei.flush()

print(f"{len(stichprobe)} Quarantänezeilen geprüft")
print(f"{api_aufrufe} unterschiedliche ROR-Anfragen")
print(f"Ergebnis: {OUTPUT}")
print("Keine Datenbankzeile geändert.")