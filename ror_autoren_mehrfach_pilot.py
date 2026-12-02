from pathlib import Path
import csv
import json
import re
import time

import requests


ROOT = Path(__file__).resolve().parent
QUELLE = ROOT / "ror_autoren_pilot.csv"
TEILE_DATEI = ROOT / "ror_autoren_mehrfach_teile.csv"
FAELLE_DATEI = ROOT / "ror_autoren_mehrfach_faelle.csv"
ROR_URL = "https://api.ror.org/v2/organizations"

# Nur klare Trennstellen. Ein bloßes "&" kann Teil eines Namens sein.
# Ein Semikolon vor einer Zahl kann eine Adresse einleiten.
TRENNER = re.compile(
    r"(?<=\.)\s+&\s+(?=[A-ZÄÖÜ])"
    r"|;\s+(?=[A-ZÄÖÜ])"
)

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


def ror_anfrage(session, text):
    antwort = session.get(
        ROR_URL,
        params={"affiliation": text},
        timeout=(5, 30),
    )
    antwort.raise_for_status()
    daten = antwort.json()

    gewaehlte = [
        item for item in (daten.get("items") or [])
        if item.get("chosen") is True
    ]

    ergebnis = {
        "chosen_anzahl": len(gewaehlte),
        "ror_id": "",
        "ror_name": "",
        "ror_typen": "",
        "matching_type": "",
        "ror_substring": "",
        "fehler": "",
    }

    if len(gewaehlte) == 1:
        item = gewaehlte[0]
        organisation = item.get("organization") or {}
        ergebnis.update({
            "ror_id": organisation.get("id") or "",
            "ror_name": ror_name(organisation),
            "ror_typen": ", ".join(organisation.get("types") or []),
            "matching_type": item.get("matching_type") or "",
            "ror_substring": item.get("substring") or "",
        })

    return ergebnis


if TEILE_DATEI.exists() or FAELLE_DATEI.exists():
    raise SystemExit(
        "Eine Ausgabedatei existiert bereits. Bitte erst ansehen oder umbenennen."
    )

with QUELLE.open(newline="", encoding="utf-8") as datei:
    pilot = list(csv.DictReader(datei, delimiter=";"))

if len(pilot) != 120:
    raise SystemExit(f"Erwartet: 120 Pilotfälle; gefunden: {len(pilot)}")

teile_spalten = [
    "pilot_nr", "autor_id", "teil_nr", "anzahl_teile",
    "affiliation_teil", "ror_anfrage", "chosen_anzahl",
    "ror_id", "ror_name", "ror_typen", "matching_type",
    "ror_substring", "fehler",
]
faelle_spalten = [
    "pilot_nr", "autor_id", "anzahl_teile", "chosen_teile",
    "teile_ohne_chosen", "auffaellige_antworten", "anfragefehler",
    "eindeutige_ror_ids", "id_zu_teilnummern", "status",
    "bisherige_ror_id",
]

anfragen = 0

with (
    requests.Session() as session,
    TEILE_DATEI.open("w", newline="", encoding="utf-8") as teile_datei,
    FAELLE_DATEI.open("w", newline="", encoding="utf-8") as faelle_datei,
):
    teile_writer = csv.DictWriter(
        teile_datei, fieldnames=teile_spalten, delimiter=";"
    )
    faelle_writer = csv.DictWriter(
        faelle_datei, fieldnames=faelle_spalten, delimiter=";"
    )
    teile_writer.writeheader()
    faelle_writer.writeheader()

    for pilot_nr, fall in enumerate(pilot, start=1):
        teile = [
            teil.strip()
            for teil in TRENNER.split(fall["affiliation_raw"])
            if teil.strip()
        ]

        id_zu_teilnummern = {}
        chosen_teile = 0
        ohne_chosen = 0
        auffaellig = 0
        fehlerzahl = 0

        for teil_nr, teil in enumerate(teile, start=1):
            anfragetext = " ".join(KONTAKT.sub(" ", teil).split())

            try:
                ergebnis = ror_anfrage(session, anfragetext)
            except (requests.RequestException, ValueError, TypeError) as exc:
                ergebnis = {
                    "chosen_anzahl": "",
                    "ror_id": "",
                    "ror_name": "",
                    "ror_typen": "",
                    "matching_type": "",
                    "ror_substring": "",
                    "fehler": str(exc),
                }

            anfragen += 1
            time.sleep(0.3)

            teile_writer.writerow({
                "pilot_nr": pilot_nr,
                "autor_id": fall["autor_id"],
                "teil_nr": teil_nr,
                "anzahl_teile": len(teile),
                "affiliation_teil": teil,
                "ror_anfrage": anfragetext,
                **ergebnis,
            })

            if ergebnis["fehler"]:
                fehlerzahl += 1
            elif ergebnis["chosen_anzahl"] == 0:
                ohne_chosen += 1
            elif ergebnis["chosen_anzahl"] == 1 and ergebnis["ror_id"]:
                chosen_teile += 1
                id_zu_teilnummern.setdefault(
                    ergebnis["ror_id"], []
                ).append(teil_nr)
            else:
                auffaellig += 1

        if fehlerzahl:
            status = "anfragefehler"
        elif auffaellig:
            status = "antwort_pruefen"
        elif not id_zu_teilnummern:
            status = "kein_chosen"
        elif ohne_chosen:
            status = "teil_ohne_chosen"
        elif len(id_zu_teilnummern) > 1:
            status = "verschiedene_ror_ids"
        elif len(teile) > 1:
            status = "gleiche_ror_id"
        else:
            status = "einzel_treffer"

        faelle_writer.writerow({
            "pilot_nr": pilot_nr,
            "autor_id": fall["autor_id"],
            "anzahl_teile": len(teile),
            "chosen_teile": chosen_teile,
            "teile_ohne_chosen": ohne_chosen,
            "auffaellige_antworten": auffaellig,
            "anfragefehler": fehlerzahl,
            "eindeutige_ror_ids": " | ".join(id_zu_teilnummern),
            "id_zu_teilnummern": json.dumps(
                id_zu_teilnummern, ensure_ascii=False
            ),
            "status": status,
            "bisherige_ror_id": fall["ror_id"],
        })

        teile_datei.flush()
        faelle_datei.flush()
        print(
            f"Pilot {pilot_nr:03d}/120: "
            f"{len(teile)} Teil(e), {status}",
            flush=True,
        )

print(f"{len(pilot)} Pilotfälle, {anfragen} einzelne ROR-Anfragen")
print(f"Einzelantworten: {TEILE_DATEI}")
print(f"Zusammenfassung: {FAELLE_DATEI}")
print("Keine Datenbankzeile geändert.")
