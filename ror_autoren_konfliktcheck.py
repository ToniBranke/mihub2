from pathlib import Path
import csv
import re

PILOT = Path(__file__).with_name("ror_autoren_pilot.csv")

HOSPITAL_OF_UNI = re.compile(
    r"\bhospital\s+(?:affiliated\s+)?(?:of|to)\s+"
    r"[^,;.]{1,100}\buniversity\b",
    re.IGNORECASE,
)
UNIVERSITY_WORD = re.compile(r"\buniversity\b", re.IGNORECASE)

KLINIK_HINWEIS = re.compile(
    r"\b(?:hospital|hospitals|h[oô]pital|hospitaux|clinic|"
    r"clinique|klinikum|krankenhaus|medical cent(?:er|re)|CHU)\b",
    re.IGNORECASE,
)
UNIVERSITAET_HINWEIS = re.compile(
    r"\b(?:university|universit(?:y|é|e|ät|at|à|a)|"
    r"universidad|medical school|hochschule)\b",
    re.IGNORECASE,
)

def norm(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def ror_pruefpfad(raw, ror_name, ror_typen):
    typen = {teil.strip() for teil in ror_typen.split(",")}
    if "education" not in typen:
        return None

    klinikname = HOSPITAL_OF_UNI.search(raw)
    if klinikname:
        if norm(ror_name) not in norm(klinikname.group(0)):
            return "ror_affiliation_klinik_konflikt"
        if len(UNIVERSITY_WORD.findall(raw)) > 1:
            return "ror_affiliation_multi_konflikt"
        return "ror_affiliation_klinik_elternkonflikt"

    if KLINIK_HINWEIS.search(raw) and UNIVERSITAET_HINWEIS.search(raw):
        return "ror_affiliation_klinik_uni_kontext"

    return None

with PILOT.open(newline="", encoding="utf-8") as datei:
    for nummer, zeile in enumerate(csv.DictReader(datei, delimiter=";"), 1):
        if zeile["chosen_anzahl"] != "1":
            continue

        methode = ror_pruefpfad(
            zeile["affiliation_raw"],
            zeile["ror_name"],
            zeile["ror_typen"],
        )
        if methode:
            print(
                f"Pilot {nummer:03d} | Autor-ID {zeile['autor_id']} | "
                f"{methode} | ROR: {zeile['ror_name']}"
            )