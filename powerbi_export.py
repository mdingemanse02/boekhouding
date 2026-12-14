"""Zet boekhouding.db om naar CSV's voor het Power BI-dashboard. Start: python powerbi_export.py
app.py doet dit ook vanzelf na elke wijziging; daarna in Power BI op Vernieuwen klikken."""
import csv
from pathlib import Path

from app import connect, get_data

HERE = Path(__file__).parent
OUT = HERE / 'powerbi' / 'data'
SECTIONS = {'uitgaven': 'Uitgaven', 'vast': 'Vaste lasten', 'sparen': 'Sparen', 'inkomen': 'Inkomen'}


def export(db):
    data = get_data(db, {}, None)
    cats = {c['id']: c for c in data['categories']}
    OUT.mkdir(parents=True, exist_ok=True)

    with open(OUT / 'transacties.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id', 'datum', 'tijd', 'omschrijving', 'naam_origineel', 'soort', 'tegenrekening',
                    'sectie', 'hoofdcategorie', 'subcategorie', 'bedrag', 'mutatie'])
        for t in data['transactions']:
            if t['deleted']:
                continue
            c = cats.get(t['category_id'])
            top = c and (cats[c['parent_id']] if c['parent_id'] else c)
            # zelfde teken als het Overzicht in de app: uitgaven en inkomen positief, terugbetalingen trekken af
            bedrag = (t['cents'] if top and top['section'] == 'inkomen' else -t['cents']) / 100
            w.writerow([t['id'], t['date'], t['time'], t['nickname'] or t['description'], t['description'],
                        t['kind'], t['counterparty'],
                        SECTIONS[top['section']] if top else 'Ongecategoriseerd',
                        top['name'] if top else 'Ongecategoriseerd',
                        c['name'] if c and c['parent_id'] else (top['name'] if top else 'Ongecategoriseerd'),
                        f'{bedrag:.2f}', f'{t["cents"] / 100:.2f}'])

    with open(OUT / 'budgetten.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['hoofdcategorie', 'sectie', 'maandbudget'])
        for c in cats.values():
            if c['budget'] and not c['parent_id']:
                w.writerow([c['name'], SECTIONS[c['section']], f'{c["budget"] / 100:.2f}'])


if __name__ == '__main__':
    export(connect(HERE / 'boekhouding.db'))
    print(f'Klaar: {OUT}')
