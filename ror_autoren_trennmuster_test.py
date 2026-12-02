from pathlib import Path
import csv
import re


QUELLE = Path(__file__).with_name("ror_autoren_pilot.csv")

TRENNER = re.compile(
    r"(?<=\.)\s+&\s+(?=[A-ZÄÖÜ])"
    r"|;\s+(?=[A-ZÄÖÜ])"
    r"(?!Electronic address|Email|E-mail|Tel|Address)"
)

UNIVERSITAET = re.compile(
    r"\b(?:university|universit\w*|universidad)\b",
    re.IGNORECASE,
)
FORSCHUNGSTRAEGER = re.compile(
    r"\b(?:CONICET|INSERM)\b",
    re.IGNORECASE,
)
AND_DEPARTMENT = re.compile(
    r"\band\s+Department\s+of\b",
    re.IGNORECASE,
)
AND_FORSCHUNGSINSTITUT = re.compile(
    r"\band\s+(?:[A-Z][\w\-’]+\s+){1,5}"
    r"Research\s+Institute\b"
)
KLINIK_DANN_UNI = re.compile(
    r"\b(?:hospital|h[oô]pital|medical cent(?:er|re))\b"
    r"[^.;]{0,140},[^.;]{0,100}"
    r"\b(?:university|universit\w*|universidad)\b",
    re.IGNORECASE,
)
ZWEI_KLINIKNENNUNGEN = re.compile(
    r"\b(?:hospital|h[oô]pital)\b"
    r"[^.;]{0,220}"
    r"\b(?:hospital|h[oô]pital)\b",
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
KONTAKT = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?!\w)"
    r"|(?:https?://|www\.)\S+",
    re.IGNORECASE,
)


def verdachtsmuster(text):
    gruende = []

    if FORSCHUNGSTRAEGER.search(text) and UNIVERSITAET.search(text):
        gruende.append("Universität + CONICET/INSERM")

    if AND_DEPARTMENT.search(text):
        gruende.append("and + Department")

    if AND_FORSCHUNGSINSTITUT.search(text):
        gruende.append("and + benanntes Forschungsinstitut")

    if KLINIK_DANN_UNI.search(text):
        gruende.append("Klinik und Universität nach Komma")

    if ZWEI_KLINIKNENNUNGEN.search(text):
        gruende.append("zwei Kliniknennungen")

    return gruende

def enthaelt_einrichtung(abschnitt):
    ohne_strasse = STRASSENNAME.sub(" ", abschnitt)
    return bool(
        EINRICHTUNGSWORT.search(ohne_strasse)
        or INSTITUT_AM_ANFANG.search(ohne_strasse)
    )


def einrichtungsabschnitte(teil):
    """Nur Textabschnitte anzeigen; noch keine neuen Affiliations erzeugen."""
    ergebnis = []

    for abschnitt in KONTAKT.sub(" ", teil).split(","):
        abschnitt = abschnitt.strip()
        if not abschnitt:
            continue

        haelften = re.split(r"\s+and\s+", abschnitt, flags=re.IGNORECASE)

        if len(haelften) == 2 and all(
            enthaelt_einrichtung(haelfte) for haelfte in haelften
        ):
            ergebnis.extend(haelfte.strip() for haelfte in haelften)

        elif (
            len(haelften) == 2
            and re.match(
                r"^(?:INSERM|CONICET|CHU)\b",
                haelften[1].strip(),
                re.IGNORECASE,
            )
        ):
            ergebnis.append(haelften[1].strip())

        elif enthaelt_einrichtung(abschnitt):
            ergebnis.append(abschnitt)

    return ergebnis


with QUELLE.open(newline="", encoding="utf-8") as datei:
    piloten = list(csv.DictReader(datei, delimiter=";"))

getrennte_faelle = 0
faelle_mit_verdacht = 0
angezeigte_faelle = 0

for nummer, zeile in enumerate(piloten, start=1):
    teile = [
        teil.strip()
        for teil in TRENNER.split(zeile["affiliation_raw"])
        if teil.strip()
    ]
    hinweise = [verdachtsmuster(teil) for teil in teile]

    namensabschnitte = [einrichtungsabschnitte(teil) for teil in teile]
    hat_mehrere_namensabschnitte = any(
        len(abschnitte) >= 2 for abschnitte in namensabschnitte
    )

    ist_getrennt = len(teile) > 1
    hat_verdacht = any(hinweise)

    getrennte_faelle += ist_getrennt
    faelle_mit_verdacht += hat_verdacht

    if not (ist_getrennt or hat_verdacht or hat_mehrere_namensabschnitte):
        continue

    angezeigte_faelle += 1
    print(
        f"\nPilot {nummer:03d} | Autor-ID {zeile['autor_id']} | "
        f"{len(teile)} Teil(e)"
    )

    for teilnummer, (teil, gruende) in enumerate(
        zip(teile, hinweise), start=1
    ):
        print(f"  Teil {teilnummer}: {teil}")
        if len(namensabschnitte[teilnummer - 1]) >= 2:
            print("    Mögliche Einrichtungsabschnitte:")
            for abschnitt in namensabschnitte[teilnummer - 1]:
                print(f"      - {abschnitt}")
        if gruende:
            print(f"    Verdacht: {', '.join(gruende)}")

print(f"\n{len(piloten)} Pilotfälle gelesen")
print(f"{getrennte_faelle} Fälle an klaren Trennstellen aufgeteilt")
print(f"{faelle_mit_verdacht} Fälle mit zusätzlichem Musterverdacht")
print(f"{angezeigte_faelle} Fälle insgesamt angezeigt")
print("Keine ROR-Anfrage und keine Datenbankänderung.")