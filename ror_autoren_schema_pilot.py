"""Second ROR pass for institution candidates inside the 120 existing pilot affiliations.

No database access. The previous whole-part ROR answers are reused; results are
written only to two new CSV files after an optional --preview.
"""

from collections import Counter, defaultdict
from pathlib import Path
import argparse
import csv
import json
import os
import re
import time

import requests


ROOT = Path(os.environ.get("MIHUB2_ROOT", Path(__file__).resolve().parent))
PILOT = ROOT / "ror_autoren_pilot.csv"
TEILE = ROOT / "ror_autoren_mehrfach_teile.csv"
OUT_KANDIDATEN = ROOT / "ror_autoren_zusatz_kandidaten.csv"
OUT_FAELLE = ROOT / "ror_autoren_schema_faelle.csv"
ROR_URL = "https://api.ror.org/v2/organizations"

KONTAKT = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?!\w)"
    r"|(?:https?://|www\.)\S+",
    re.IGNORECASE,
)
EINRICHTUNGSWORT = re.compile(
    r"\b(?:university|universidad|universidade|université|universität|"
    r"università|universitat|universiteit|universitet|hospital|"
    r"h[oô]pital|medical cent(?:er|re)|research institute|"
    r"CONICET|INSERM|CHU|academy of sciences)\b",
    re.IGNORECASE,
)
INSTITUT_AM_ANFANG = re.compile(r"^\s*Institut\b", re.IGNORECASE)
STRASSENNAME = re.compile(
    r"\bUniversity\s+(?:Avenue|Ave\.?|Street|St\.?|Road|Rd\.?|"
    r"Boulevard|Blvd\.?)\b",
    re.IGNORECASE,
)


def lese_csv(pfad):
    with pfad.open(newline="", encoding="utf-8-sig") as datei:
        return list(csv.DictReader(datei, delimiter=";"))


def einrichtungshinweis(abschnitt):
    ohne_strasse = STRASSENNAME.sub(" ", abschnitt)
    return bool(
        EINRICHTUNGSWORT.search(ohne_strasse)
        or INSTITUT_AM_ANFANG.search(ohne_strasse)
    )


def namen_im_teil(teil):
    """Candidates, not proven independent institutions."""
    ergebnis = []
    for abschnitt in KONTAKT.sub(" ", teil).split(","):
        abschnitt = abschnitt.strip()
        if not abschnitt:
            continue
        haelften = re.split(r"\s+and\s+", abschnitt, flags=re.IGNORECASE)
        if len(haelften) == 2 and all(map(einrichtungshinweis, haelften)):
            ergebnis.extend(x.strip() for x in haelften)
        elif (
            len(haelften) == 2
            and re.match(r"^(?:INSERM|CONICET|CHU)\b", haelften[1].strip(), re.I)
        ):
            ergebnis.append(haelften[1].strip())
        elif einrichtungshinweis(abschnitt):
            ergebnis.append(abschnitt)
    return ergebnis


def ist_unsauberer_name(name):
    # Slash, semicolon and an internal sentence break signal merged names or
    # address fragments. Keep these candidates visible, but do not query them.
    return bool(re.search(r"[/;]|\.\s+\S", name))


def ror_name(organisation):
    namen = organisation.get("names") or []
    for name in namen:
        if "ror_display" in (name.get("types") or []):
            return name.get("value") or ""
    return namen[0].get("value", "") if namen else ""


def ror_anfrage(session, text):
    antwort = session.get(
        ROR_URL, params={"affiliation": text}, timeout=(5, 30)
    )
    antwort.raise_for_status()
    gewaehlt = [
        item for item in (antwort.json().get("items") or [])
        if item.get("chosen") is True
    ]
    result = {
        "chosen_anzahl": len(gewaehlt), "ror_id": "", "ror_name": "",
        "ror_typen": "", "matching_type": "", "ror_substring": "",
        "fehler": "",
    }
    if len(gewaehlt) == 1:
        item = gewaehlt[0]
        organisation = item.get("organization") or {}
        result.update({
            "ror_id": organisation.get("id") or "",
            "ror_name": ror_name(organisation),
            "ror_typen": ", ".join(organisation.get("types") or []),
            "matching_type": item.get("matching_type") or "",
            "ror_substring": item.get("substring") or "",
        })
    return result


def kategorie_aus_typen(typen):
    teile = {x.strip() for x in typen.split(",")}
    if "education" in teile and "healthcare" not in teile:
        return "Forschung"
    if "healthcare" in teile and "education" not in teile:
        return "Klinik"
    return "ROR-Nachprüfung"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()

    piloten = lese_csv(PILOT)
    teile = lese_csv(TEILE)
    if len(piloten) != 120 or len(teile) != 150:
        raise SystemExit(
            f"Erwartet: 120 Pilotfälle und 150 vorhandene Teilanfragen; "
            f"gefunden: {len(piloten)} und {len(teile)}"
        )
    pro_fall = defaultdict(list)
    for teil in teile:
        pro_fall[int(teil["pilot_nr"])].append(teil)
    for nummer, pilot in enumerate(piloten, 1):
        if not pro_fall[nummer] or any(
            teil["autor_id"] != pilot["autor_id"]
            for teil in pro_fall[nummer]
        ):
            raise SystemExit(f"Pilot {nummer}: Autor-ID oder Teilanfrage fehlt")

    plan = []
    for nummer, pilot in enumerate(piloten, 1):
        for teil in pro_fall[nummer]:
            namen = namen_im_teil(teil["affiliation_teil"])
            if len(namen) < 2:
                continue
            for name in namen:
                plan.append({
                    "pilot_nr": nummer,
                    "autor_id": pilot["autor_id"],
                    "teil_nr": int(teil["teil_nr"]),
                    "affiliation_teil": teil["affiliation_teil"],
                    "kandidat": name,
                    "pruefhinweis": (
                        "unsauberer Namensabschnitt; keine Anfrage"
                        if ist_unsauberer_name(name) else ""
                    ),
                })

    anfragbar = [x for x in plan if not x["pruefhinweis"]]
    unique = {x["kandidat"].casefold() for x in anfragbar}
    print(
        f"{len(piloten)} Pilotfälle; {len(teile)} vorhandene Teilantworten; "
        f"{len(plan)} neue Kandidaten in "
        f"{len({(x['pilot_nr'], x['teil_nr']) for x in plan})} Teilen"
    )
    print(
        f"{len(unique)} unterschiedliche neue ROR-Anfragen; "
        f"{len(plan) - len(anfragbar)} unsaubere Kandidaten ohne Anfrage"
    )
    if args.preview:
        for x in plan:
            print(
                f"Pilot {x['pilot_nr']:03d}, Teil {x['teil_nr']}: "
                f"{x['kandidat']}"
                + (f" [PRÜFEN: {x['pruefhinweis']}]" if x["pruefhinweis"] else "")
            )
        print("Vorschau: keine ROR-Anfrage, keine Dateiänderung.")
        return

    if OUT_KANDIDATEN.exists() or OUT_FAELLE.exists():
        raise SystemExit("Eine Ausgabedatei existiert bereits; nichts überschrieben.")

    kandidat_spalten = [
        "pilot_nr", "autor_id", "teil_nr", "affiliation_teil", "kandidat",
        "pruefhinweis", "chosen_anzahl", "ror_id", "ror_name",
        "ror_typen", "matching_type", "ror_substring", "fehler",
    ]
    resultate = []
    cache = {}
    with requests.Session() as session, OUT_KANDIDATEN.open(
        "w", newline="", encoding="utf-8"
    ) as datei:
        writer = csv.DictWriter(datei, fieldnames=kandidat_spalten, delimiter=";")
        writer.writeheader()
        for x in plan:
            answer = {
                "chosen_anzahl": "", "ror_id": "", "ror_name": "",
                "ror_typen": "", "matching_type": "", "ror_substring": "",
                "fehler": "",
            }
            if not x["pruefhinweis"]:
                key = x["kandidat"].casefold()
                if key not in cache:
                    try:
                        cache[key] = ror_anfrage(session, x["kandidat"])
                    except (requests.RequestException, ValueError, TypeError) as exc:
                        cache[key] = {**answer, "fehler": str(exc)}
                    time.sleep(0.3)
                answer = cache[key]
            row = {**x, **answer}
            writer.writerow(row)
            datei.flush()
            resultate.append(row)
            print(
                f"Pilot {x['pilot_nr']:03d}, Teil {x['teil_nr']}: "
                f"{x['kandidat']} -> {row['ror_name'] or row['pruefhinweis'] or row['fehler'] or 'kein chosen'}",
                flush=True,
            )

    zusatz_pro_fall = defaultdict(list)
    for row in resultate:
        zusatz_pro_fall[row["pilot_nr"]].append(row)

    fall_spalten = [
        "pilot_nr", "autor_id", "bisherige_ror_id", "vorhandene_teile",
        "zusaetzliche_kandidaten", "eindeutige_ror_ids", "id_zu_teilnummern",
        "kategorie_vorschlag", "pruefstatus", "hinweise",
    ]
    status_zaehler = Counter()
    with OUT_FAELLE.open("w", newline="", encoding="utf-8") as datei:
        writer = csv.DictWriter(datei, fieldnames=fall_spalten, delimiter=";")
        writer.writeheader()
        for nummer, pilot in enumerate(piloten, 1):
            ids = defaultdict(set)
            typen = {}
            hinweise = []
            for teil in pro_fall[nummer]:
                if teil["ror_id"]:
                    ids[teil["ror_id"]].add(int(teil["teil_nr"]))
                    typen[teil["ror_id"]] = teil["ror_typen"]
                if teil["fehler"]:
                    hinweise.append("vorhandener Anfragefehler")
                elif teil["chosen_anzahl"] != "1":
                    hinweise.append("vorhandener Teil ohne eindeutiges chosen")
            for row in zusatz_pro_fall[nummer]:
                if row["ror_id"]:
                    ids[row["ror_id"]].add(row["teil_nr"])
                    typen[row["ror_id"]] = row["ror_typen"]
                if row["pruefhinweis"]:
                    hinweise.append(row["pruefhinweis"])
                elif row["fehler"]:
                    hinweise.append("zusätzlicher Anfragefehler")
                elif row["chosen_anzahl"] != 1:
                    hinweise.append("zusätzlicher Kandidat ohne eindeutiges chosen")
            if pilot["ror_id"] and pilot["ror_id"] not in ids:
                hinweise.append("ursprünglicher ROR-Treffer fehlt nach Aufteilung")
            if any(
                len([rid for rid, ns in ids.items() if teil_nr in ns]) > 1
                for teil_nr in {int(t["teil_nr"]) for t in pro_fall[nummer]}
            ):
                hinweise.append("mehrere IDs im selben Teil: Hierarchie/Alias prüfen")
            if not ids:
                status = "kein_ror_treffer"
            elif hinweise:
                status = "ROR-Nachprüfung"
            elif len(ids) > 1:
                status = "mehrere_ids_in_getrennten_teilen"
            else:
                status = "eine_eindeutige_id"
            status_zaehler[status] += 1
            kategorien = {kategorie_aus_typen(typen[rid]) for rid in ids}
            if status in {"kein_ror_treffer", "ROR-Nachprüfung"}:
                kategorie = "ROR-Nachprüfung"
            elif kategorien == {"Forschung"}:
                kategorie = "Forschung"
            elif kategorien == {"Klinik"}:
                kategorie = "Klinik"
            elif kategorien == {"Forschung", "Klinik"}:
                kategorie = "Gemischt"
            else:
                kategorie = "ROR-Nachprüfung"
            writer.writerow({
                "pilot_nr": nummer,
                "autor_id": pilot["autor_id"],
                "bisherige_ror_id": pilot["ror_id"],
                "vorhandene_teile": len(pro_fall[nummer]),
                "zusaetzliche_kandidaten": len(zusatz_pro_fall[nummer]),
                "eindeutige_ror_ids": " | ".join(sorted(ids)),
                "id_zu_teilnummern": json.dumps(
                    {rid: sorted(ns) for rid, ns in ids.items()},
                    ensure_ascii=False,
                ),
                "kategorie_vorschlag": kategorie,
                "pruefstatus": status,
                "hinweise": " | ".join(sorted(set(hinweise))),
            })

    print("Status:", dict(status_zaehler))
    print(f"Einzelantworten: {OUT_KANDIDATEN}")
    print(f"Vergleich je Fall: {OUT_FAELLE}")
    print("Keine Datenbankzeile geändert.")


if __name__ == "__main__":
    main()
