"""python test_app.py — controleert import, deduplicatie en behoud van categorieën."""
import socket
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import app
from app import connect, get_data, import_csv, match_key, paid_at, set_budget, update_transaction

EN = b'''"Date";"Name / Description";"Account";"Counterparty";"Code";"Debit/credit";"Amount (EUR)";"Transaction type";"Notifications";"Resulting balance";"Tag"
"20260909";"TLS BV inzake OV-Chipkaart";"NL01INGB0000000001";"NL12RABO0306498111";"IC";"Debit";"10,00";"SEPA direct debit";"x";"90,00";""
"20260909";"TLS BV inzake OV-Chipkaart";"NL01INGB0000000001";"NL12RABO0306498111";"IC";"Debit";"10,00";"SEPA direct debit";"x";"80,00";""
"20260903";"Swapfiets";"NL01INGB0000000001";"IE30CITI99005132956548";"IC";"Debit";"17,90";"SEPA direct debit";"";"70,00";""
"20260902";"Laudame";"NL01INGB0000000001";"NL29INGB0103692207";"VZ";"Credit";"1.234,56";"Batch payment";"";"1304,56";""
'''
# zelfde transacties in de Nederlandse export, plus een extra identieke OV-afschrijving
NL = '''"Datum";"Naam / Omschrijving";"Rekening";"Tegenrekening";"Code";"Af Bij";"Bedrag (EUR)";"Mutatiesoort";"Mededelingen";"Saldo na mutatie";"Tag"
"20260909";"TLS BV inzake OV-Chipkaart";"NL01INGB0000000001";"NL12RABO0306498111";"IC";"Af";"10,00";"Incasso";"é";"90,00";""
"20260909";"TLS BV inzake OV-Chipkaart";"NL01INGB0000000001";"NL12RABO0306498111";"IC";"Af";"10,00";"Incasso";"";"80,00";""
"20260909";"TLS BV inzake OV-Chipkaart";"NL01INGB0000000001";"NL12RABO0306498111";"IC";"Af";"10,00";"Incasso";"";"70,00";""
"20260903";"Swapfiets";"NL01INGB0000000001";"IE30CITI99005132956548";"IC";"Af";"17,90";"Incasso";"";"70,00";""
'''.encode('cp1252')

db = connect(':memory:')
assert import_csv(db, EN) == {'added': 4, 'duplicates': 0}
assert db.execute("SELECT cents FROM transactions WHERE description = 'Laudame'").fetchone()[0] == 123456
swap = db.execute("SELECT id FROM transactions WHERE description = 'Swapfiets'").fetchone()[0]
fiets = db.execute("SELECT id FROM categories WHERE name = 'Abonnementen'").fetchone()[0]
update_transaction(db, {'category_id': fiets, 'cents': 1000}, swap)  # zonder min-teken: blijft toch een uitgave

assert import_csv(db, EN) == {'added': 0, 'duplicates': 4}
assert import_csv(db, NL) == {'added': 1, 'duplicates': 3}
assert tuple(db.execute('SELECT category_id, cents, original_cents FROM transactions WHERE id = ?', (swap,)).fetchone()) \
    == (fiets, -1000, -1790)

# verwijderd blijft verwijderd na herimport
update_transaction(db, {'deleted': True}, swap)
assert import_csv(db, EN) == {'added': 0, 'duplicates': 4}
assert db.execute('SELECT deleted FROM transactions WHERE id = ?', (swap,)).fetchone()[0] == 1

# budget: altijd positief, 0 haalt weg
budget = lambda: {c['id']: c['budget'] for c in get_data(db, {}, None)['categories']}[fiets]
set_budget(db, {'category_id': fiets, 'cents': -2500}, None)
assert budget() == 2500
set_budget(db, {'category_id': fiets, 'cents': 0}, None)
assert budget() is None

try:
    import_csv(db, b'"foo";"bar"\n"1";"2"\n')
    raise AssertionError('geen fout bij onbekend bestand')
except ValueError:
    pass

assert match_key('ALBERT HEIJN 2212 ROTTERDAM NLD') == match_key('ALBERT HEIJN 1623 ROTTERDAM NLD')
assert match_key('Revolut**5614* Dublin IRL') == 'revolut dublin irl'

assert paid_at('2026-09-15', 'Card no: 4556 Date: 14/09/2026 Time: 17:40 Value date: 15/09/2026') == ('2026-09-14', '17:40')
assert paid_at('2026-09-15', 'Datum: 14/09/2026 Tijd: 06:35 Valutadatum: 15/09/2026') == ('2026-09-14', '06:35')
assert paid_at('2026-09-15', 'IBAN: NL68RABO0140802673 Reference: 15-09-2026 15:38 00220341') == ('2026-09-15', '15:38')
assert paid_at('2026-09-12', 'Date/time: 12-09-2026 08:27:32 Value date: 12/09/2026') == ('2026-09-12', '08:27')
assert paid_at('2026-09-14', 'Description: Decl. 09-2026 Reference: 6000221BD0033ING') == ('2026-09-14', '')
assert paid_at('2026-09-14', 'Description: concert 01-01-2020 20:00') == ('2026-09-14', '')  # te ver terug
assert paid_at('2026-09-14', 'Description: order 45-13-2026 20:00') == ('2026-09-14', '')  # geen echte datum
# een stille verbinding mag andere verzoeken niet blokkeren
app.DB = db
server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with socket.create_connection(server.server_address):
    req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/data', headers={'Host': f'127.0.0.1:{app.PORT}'})
    assert urllib.request.urlopen(req, timeout=5).status == 200
print('ok')
