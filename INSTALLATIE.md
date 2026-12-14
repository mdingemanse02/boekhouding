# Installatie op een nieuwe computer

## Nodig
- **Python 3.10 of nieuwer.** Download van [python.org/downloads](https://python.org/downloads). Vink tijdens de installatie **"Add python.exe to PATH"** aan.
- Verder niets. Geen pip-packages, geen Node.js, geen internetverbinding om te draaien — de app gebruikt alleen Pythons standaardbibliotheek en een webbrowser die al op elke computer staat.

## Controleren of Python goed geïnstalleerd is
```bash
python --version
```
Staat er een foutmelding ("python is not recognized" of vergelijkbaar) in plaats van een versienummer, dan is Python niet gevonden op het PATH. Installeer opnieuw met "Add to PATH" aangevinkt, of gebruik `py --version` in plaats van `python --version` (de Windows-launcher `py` wordt los geïnstalleerd en werkt vaak wel als `python` dat niet doet).

## De app zelf overzetten
Kopieer de hele projectmap (`app.py`, `index.html`, `run.bat` en, als je bestaande data wilt behouden, `boekhouding.db`) naar de nieuwe computer. Zonder een meegenomen `boekhouding.db` begint de app leeg met alleen de standaardcategorieën.

## Starten
```bash
python app.py
```
of dubbelklik op `run.bat`. De app opent vanzelf in de browser op http://127.0.0.1:8765.

## Niet nodig
- Geen IIS, Apache of andere webserver: `app.py` is zelf de server.
- Geen database-installatie: SQLite zit in Python zelf.
- Geen browserkeuze: elke moderne browser (Edge, Chrome, Firefox) werkt.
