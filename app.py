"""Lokale boekhouding op basis van ING-exports. Start: python app.py"""
import csv
import io
import json
import os
import re
import sqlite3
import sys
import threading
import webbrowser
from datetime import date, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
PORT = 8765
# Docker zet 0.0.0.0; de app heeft zelf geen login, dus alleen achter een proxy met wachtwoord draaien
BIND = os.environ.get('BIND', '127.0.0.1')

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  parent_id INTEGER REFERENCES categories(id),
  section TEXT NOT NULL              -- uitgaven | vast | sparen | inkomen
);
CREATE TABLE IF NOT EXISTS transactions(
  id INTEGER PRIMARY KEY,
  import_key TEXT UNIQUE,            -- NULL = handmatig
  date TEXT NOT NULL,                -- YYYY-MM-DD
  description TEXT NOT NULL,
  counterparty TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  original_cents INTEGER NOT NULL,   -- zoals geïmporteerd/ingevoerd, verandert nooit
  cents INTEGER NOT NULL,            -- huidig (eventueel gecorrigeerd) bedrag; af = negatief
  category_id INTEGER REFERENCES categories(id),
  match_key TEXT NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0 -- blijft bewaard, zodat een nieuwe import hem niet terugzet
);
CREATE INDEX IF NOT EXISTS tx_match ON transactions(match_key);
CREATE TABLE IF NOT EXISTS nicknames(
  name TEXT PRIMARY KEY,             -- transactienaam zoals in de export
  nickname TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS budgets(  -- maandbudget per hoofdcategorie
  category_id INTEGER PRIMARY KEY REFERENCES categories(id) ON DELETE CASCADE,
  cents INTEGER NOT NULL
);
PRAGMA user_version = 1;
"""

# versie 0 -> 1: CHECK op section weg (voor 'sparen') en kolom deleted erbij.
# Volgorde nieuw-kopiëren-weggooien-hernoemen volgens sqlite.org/lang_altertable.html
MIGRATE_1 = """
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE categories_new(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  parent_id INTEGER REFERENCES categories(id), section TEXT NOT NULL);
INSERT INTO categories_new SELECT id, name, parent_id, section FROM categories;
DROP TABLE categories;
ALTER TABLE categories_new RENAME TO categories;
ALTER TABLE transactions ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0;
PRAGMA user_version = 1;
COMMIT;
"""

SEED = {
    'uitgaven': ['Boodschappen', 'Horeca', 'Vervoer', 'Overig'],
    'vast': ['Huur', 'Verzekeringen', 'Abonnementen'],
    'sparen': ['Sparen', 'Beleggen'],
    'inkomen': ['Inkomen'],
}

# ING-kolomnamen (Nederlandse en Engelse export), lowercase
COLUMNS = {
    'date': ('datum', 'date'),
    'name': ('naam / omschrijving', 'name / description'),
    'account': ('rekening', 'account'),
    'counterparty': ('tegenrekening', 'counterparty'),
    'code': ('code',),
    'sign': ('af bij', 'debit/credit'),
    'amount': ('bedrag (eur)', 'amount (eur)'),
    'kind': ('mutatiesoort', 'transaction type'),
    'notes': ('mededelingen', 'notifications'),
}
REQUIRED = ('date', 'name', 'sign', 'amount')

TX_SQL = """
SELECT t.id, t.date, t.description, n.nickname, t.counterparty, t.kind, t.notes,
       t.original_cents, t.cents, t.category_id, t.deleted,
       CASE WHEN t.category_id IS NULL THEN (
         SELECT s.category_id FROM transactions s
         WHERE s.match_key = t.match_key AND s.category_id IS NOT NULL
         ORDER BY s.date DESC, s.id DESC LIMIT 1) END AS suggestion
FROM transactions t LEFT JOIN nicknames n ON n.name = t.description
ORDER BY t.date DESC, t.id
"""

# tijdstip uit de mededelingen: 'Date: 14/09/2026 Time: 17:40', 'Reference: 15-09-2026 15:38',
# 'Date/time: 12-09-2026 08:27:32' (Nederlandse export: Datum/Tijd/Kenmerk)
MOMENT = re.compile(r'(\d{2})[-/](\d{2})[-/](\d{4})\s+(?:(?:Time|Tijd):\s*)?(\d{2}:\d{2})')


def connect(path):
    db = sqlite3.connect(path, check_same_thread=False)  # de server gebruikt hem alleen achter LOCK
    db.row_factory = sqlite3.Row
    if (db.execute('PRAGMA user_version').fetchone()[0] == 0
            and db.execute("SELECT 1 FROM sqlite_master WHERE name = 'categories'").fetchone()):
        db.executescript(MIGRATE_1)
    db.executescript(SCHEMA)
    db.execute('PRAGMA foreign_keys = ON')
    with db:  # ontbrekende hoofdcategorieën aanvullen, ook in een bestaande db (die zijn niet te hernoemen)
        for section, names in SEED.items():
            db.executemany('INSERT INTO categories(name, section) SELECT ?1, ?2 WHERE NOT EXISTS'
                           ' (SELECT 1 FROM categories WHERE parent_id IS NULL AND name = ?1)',
                           [(n, section) for n in names])
    return db


def parse_cents(text):
    text = text.strip().replace(' ', '')
    if ',' in text:  # 1.234,56 -> 1234.56
        text = text.replace('.', '').replace(',', '.')
    return round(Decimal(text) * 100)


def parse_date(text):
    t = text.strip()
    if m := re.fullmatch(r'(\d{4})-?(\d{2})-?(\d{2})', t):
        y, mo, d = m.groups()
    elif m := re.fullmatch(r'(\d{2})[-/](\d{2})[-/](\d{4})', t):
        d, mo, y = m.groups()
    else:
        raise ValueError(f'onbekende datum {text!r}')
    return date(int(y), int(mo), int(d)).isoformat()


def match_key(name):
    """'ALBERT HEIJN 2212 ROTTERDAM' en 'ALBERT HEIJN 1623 ROTTERDAM' krijgen dezelfde sleutel."""
    words = name.lower().replace('*', ' ').split()
    return ' '.join(w for w in words if not re.search(r'\d', w)) or name.lower().strip()


def paid_at(booked, notes):
    """(datum, tijd) van het moment zelf: pinbetaling op de 14e, geboekt op de 15e -> ('2026-09-14', '17:40').
    Alleen een moment tot 31 dagen vóór de boekdatum telt, zodat een datum in vrije tekst niets verschuift."""
    m = MOMENT.search(notes)
    try:
        day = m and date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        day = None
    if day and timedelta(0) <= date.fromisoformat(booked) - day <= timedelta(days=31):
        return day.isoformat(), m[4]
    return booked, ''


def import_csv(db, raw):
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252')
    first = text.split('\n', 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter=';' if first.count(';') > first.count(',') else ',')
    header = {h.strip().lower(): h for h in reader.fieldnames or []}
    cols = {k: next((header[a] for a in aliases if a in header), None) for k, aliases in COLUMNS.items()}
    missing = [COLUMNS[k][0] for k in REQUIRED if not cols[k]]
    if missing:
        raise ValueError(f'Geen ING-export? Kolommen ontbreken: {", ".join(missing)}')

    seen, added, total = {}, 0, 0
    with db:  # alles of niets
        for line, row in enumerate(reader, start=2):
            get = lambda k: (row.get(cols[k]) or '').strip() if cols[k] else ''
            try:
                sign = get('sign').lower()
                if sign not in ('af', 'bij', 'debit', 'credit'):
                    raise ValueError(f'onbekende af/bij-waarde {sign!r}')
                cents = parse_cents(get('amount')) * (-1 if sign in ('af', 'debit') else 1)
                day = parse_date(get('date'))
            except (ValueError, ArithmeticError) as e:
                raise ValueError(f'Regel {line}: {e}')
            name = get('name')
            # Geen saldo/mededelingen in de sleutel: die hangen af van exporttaal en volgorde.
            # Het volgnummer onderscheidt echt identieke transacties op dezelfde dag.
            base = '|'.join([get('account'), day, get('counterparty'), get('code'), str(cents), name])
            seen[base] = seen.get(base, 0) + 1
            cur = db.execute(
                'INSERT OR IGNORE INTO transactions(import_key, date, description, counterparty, kind, notes,'
                ' original_cents, cents, match_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (f'{base}|{seen[base]}', day, name, get('counterparty'), get('kind'), get('notes'),
                 cents, cents, match_key(name)))
            added += cur.rowcount
            total += 1
    return {'added': added, 'duplicates': total - added}


def clean_name(value):
    name = str(value or '').strip()
    if not name:
        raise ValueError('Naam/omschrijving is verplicht')
    return name


def int_cents(value):
    if type(value) is not int:
        raise ValueError('Ongeldig bedrag')
    return value


def get_data(db, body, _):
    txs = [dict(r) for r in db.execute(TX_SQL)]
    for t in txs:  # boekdatum blijft in de db (nodig voor ontdubbelen), de app toont het echte moment
        t['date'], t['time'] = paid_at(t['date'], t['notes'])
    categories = db.execute('SELECT c.*, b.cents AS budget FROM categories c LEFT JOIN budgets b ON b.category_id = c.id ORDER BY c.id')
    return {'categories': [dict(r) for r in categories], 'transactions': txs}


def set_budget(db, body, _):
    cents, cid = abs(int_cents(body.get('cents') or 0)), body.get('category_id')
    with db:
        db.execute('DELETE FROM budgets WHERE category_id = ?', (cid,))
        if cents and not db.execute('INSERT INTO budgets(category_id, cents) SELECT id, ? FROM categories'
                                    ' WHERE id = ? AND parent_id IS NULL', (cents, cid)).rowcount:
            raise ValueError('Budgetten horen bij een hoofdcategorie')
    return {}


def set_nickname(db, body, _):
    name, nickname = clean_name(body.get('name')), str(body.get('nickname') or '').strip()
    with db:
        if nickname:
            db.execute('INSERT OR REPLACE INTO nicknames(name, nickname) VALUES (?, ?)', (name, nickname))
        else:
            db.execute('DELETE FROM nicknames WHERE name = ?', (name,))
    return {}


def add_category(db, body, _):
    with db:
        cur = db.execute('INSERT INTO categories(name, parent_id, section)'
                         ' SELECT ?, id, section FROM categories WHERE id = ? AND parent_id IS NULL',
                         (clean_name(body.get('name')), body.get('parent_id')))
        if not cur.rowcount:
            raise ValueError('Subcategorieën horen bij een hoofdcategorie')
    return {'id': cur.lastrowid}


def rename_category(db, body, cid):
    with db:
        if not db.execute('UPDATE categories SET name = ? WHERE id = ? AND parent_id IS NOT NULL',
                          (clean_name(body.get('name')), cid)).rowcount:
            raise ValueError('Alleen subcategorieën kunnen hernoemd worden')
    return {}


def delete_category(db, body, cid):
    with db:
        row = db.execute('SELECT parent_id FROM categories WHERE id = ? AND parent_id IS NOT NULL', (cid,)).fetchone()
        if not row:
            raise ValueError('Alleen subcategorieën kunnen verwijderd worden')
        # transacties vallen terug op de hoofdcategorie in plaats van ongecategoriseerd te raken
        db.execute('UPDATE transactions SET category_id = ? WHERE category_id = ?', (row['parent_id'], cid))
        db.execute('DELETE FROM categories WHERE id = ?', (cid,))
    return {}


def add_transaction(db, body, _):
    cents = int_cents(body.get('cents'))
    desc = clean_name(body.get('description'))
    with db:
        db.execute('INSERT INTO transactions(date, description, kind, original_cents, cents, category_id, match_key)'
                   " VALUES (?, ?, 'Handmatig', ?, ?, ?, ?)",
                   (parse_date(str(body.get('date'))), desc, cents, cents, body.get('category_id') or None,
                    match_key(desc)))
    return {}


def update_transaction(db, body, tid):
    with db:
        if 'category_id' in body:
            db.execute('UPDATE transactions SET category_id = ? WHERE id = ?', (body['category_id'] or None, tid))
        if 'cents' in body:
            # teken volgt het origineel: een uitgave blijft een uitgave, inkomen blijft inkomen
            db.execute('UPDATE transactions SET cents = CASE WHEN original_cents < 0 THEN -abs(?1) ELSE abs(?1) END'
                       ' WHERE id = ?2', (int_cents(body['cents']), tid))
        if 'deleted' in body:
            db.execute('UPDATE transactions SET deleted = ? WHERE id = ?', (bool(body['deleted']), tid))
    return {}


ROUTES = {
    ('GET', 'data'): get_data,
    ('POST', 'import'): lambda db, body, _: import_csv(db, body),
    ('POST', 'categories'): add_category,
    ('PATCH', 'categories'): rename_category,
    ('DELETE', 'categories'): delete_category,
    ('POST', 'transactions'): add_transaction,
    ('PATCH', 'transactions'): update_transaction,
    ('POST', 'nicknames'): set_nickname,
    ('POST', 'budgets'): set_budget,
}
LOCAL = {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}
LOCK = threading.Lock()  # één databaseverbinding, dus één verzoek tegelijk


def export_powerbi():
    from powerbi_export import export  # pas hier, want powerbi_export importeert app
    try:
        export(DB)
    except OSError:  # CSV staat open in Excel: de volgende wijziging probeert het opnieuw
        pass


class Handler(BaseHTTPRequestHandler):
    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')
    def do_PATCH(self): self.dispatch('PATCH')
    def do_DELETE(self): self.dispatch('DELETE')

    def dispatch(self, method):
        # alleen verzoeken van de eigen pagina (tegen andere websites die deze server aanroepen)
        host, origin = self.headers.get('Host'), self.headers.get('Origin')
        if (BIND == '127.0.0.1' and host not in LOCAL) or (origin and origin.split('//')[-1] != host):
            return self.reply(403, {'error': 'Verboden'})
        # '/' lokaal, '/boekhouding' als de tunnel het pad doorgeeft
        if method == 'GET' and re.fullmatch(r'(/[\w-]+)?/?', self.path):
            return self.reply(200, (HERE / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        m = re.fullmatch(r'(?:/[\w-]+)?/api/(\w+)(?:/(\d+))?', self.path)
        route = m and ROUTES.get((method, m[1]))
        if not route:
            return self.reply(404, {'error': 'Niet gevonden. Draait de nieuwste versie? Stop de app (Ctrl+C) en start python app.py opnieuw.'})
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        try:
            body = raw if m[1] == 'import' else json.loads(raw or b'{}')
            with LOCK:
                result = route(DB, body, m[2] and int(m[2]))
            self.reply(200, result)
            if method != 'GET':
                with LOCK:
                    export_powerbi()
        except (ValueError, sqlite3.IntegrityError) as e:
            self.reply(400, {'error': str(e)})

    def reply(self, status, body, content_type='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        if BIND != '127.0.0.1':  # in de containerlog zie je zo of verzoeken aankomen
            super().log_message(*args)


if __name__ == '__main__':
    DB = connect(os.environ.get('DB_PATH') or HERE / 'boekhouding.db')
    export_powerbi()
    url = f'http://{BIND}:{PORT}'
    print(f'Boekhouding draait op {url} (Ctrl+C om te stoppen)')
    # op Windows laat SO_REUSEADDR een tweede instantie stilletjes dezelfde poort delen; dan liever een duidelijke fout
    ThreadingHTTPServer.allow_reuse_address = os.name != 'nt'
    try:
        # threads: anders legt één openstaande verbinding zonder verzoek (proxy, browser) de hele app stil
        server = ThreadingHTTPServer((BIND, PORT), Handler)
    except OSError:
        sys.exit(f'Poort {PORT} is al in gebruik: de app draait waarschijnlijk al. Sluit dat venster eerst.')
    if BIND == '127.0.0.1':
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
