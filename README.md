# Boekhouding

Lokale boekhouding op basis van ING-exports. Geen installatie nodig, alleen Python 3.10+.

```
python app.py
```

Opent automatisch http://127.0.0.1:8765. Stoppen met Ctrl+C. Alle data staat in `boekhouding.db` naast `app.py`: maak daar af en toe een kopie van.

## Gebruik

1. Mijn ING → Downloads → Af- en bijschrijvingen downloaden, formaat **CSV (puntkomma)**. Nederlands of Engels maakt niet uit.
2. Sleep het CSV-bestand op de pagina of klik op **CSV importeren**. Overlappende periodes opnieuw importeren kan gewoon: al bekende transacties worden overgeslagen en bestaande categorieën en correcties blijven staan.
3. **Dashboard** toont de huidige maand: uitgaven, inkomen, wat je hebt weggezet, je budgetten, de laatste transacties en je vaste lasten. Maandbudgetten per hoofdcategorie stel je in op **Budgetten**; leeg laten = geen budget. Daar beheer je ook alle subcategorieën (toevoegen, hernoemen, verwijderen).
4. Onder **Transacties** klik je op de categoriepil om een hoofdcategorie te kiezen. Met de tweede pil kies je een subcategorie of maak je er een nieuwe aan (**+ subcategorie**). Slepen kan ook: het paneel **Categorieën** klapt dan vanzelf open. Een gestippelde knop **✓ Categorie** is een voorstel op basis van eerdere transacties met dezelfde naam. Klik erop om het te bevestigen.
5. Klik op een bedrag om het te corrigeren (het origineel blijft doorgestreept zichtbaar). Terugzetten doe je door het originele bedrag opnieuw in te vullen.
6. Klik op de naam van een transactie om een bijnaam te geven. Die geldt voor alle transacties met precies die naam, ook bij toekomstige imports. De originele naam blijft klein eronder staan, en een lege bijnaam haalt hem weg.
7. **Overzicht** toont per maand de totalen per hoofdcategorie; met ▸ klap je de subcategorieën open. De grafiek toont de uitgaven (zonder vaste lasten) over de gekozen periode: **Huidige maand**, **Dit jaar**, **Alles** of een eigen **Periode**. Uitgaven en inkomen tellen allebei positief. Terugbetalingen die je in dezelfde categorie zet, worden ervan afgetrokken. **Sparen** (Sparen en Beleggen) en **Inkomen** staan apart en tellen niet mee in het totaal van uitgaven + vaste lasten.

Datum en tijd zijn het moment waarop je betaalde, niet de boekdatum. Een pinbetaling van 31 augustus die op 1 september wordt geboekt, staat dus op 31 augustus en telt mee in augustus. ING geeft dat moment mee in de mededelingen bij pinbetalingen, iDEAL en overboekingen. Bij verzamelbetalingen en incasso's is er geen tijdstip en geldt de boekdatum.

Subcategorieën beheer je in het paneel **Categorieën**: **+ sub** voegt er een toe, ✎ hernoemt. Verwijder je een subcategorie, dan gaan de transacties daarin terug naar de hoofdcategorie.

Met **✕** verwijder je een transactie. Hij verdwijnt uit alle overzichten en komt ook bij een nieuwe import niet terug. Via **Prullenbak** zet je hem weer terug.

## Power BI-dashboard

Open `powerbi/Boekhouding.pbip` in Power BI Desktop en klik op **Vernieuwen**. Pagina's: **Overzicht** (inkomen, uitgaven, vaste lasten, sparen, wat er over is, spaarquote, budget vs besteed), **Kosten** (per categorie per maand, grootste posten), **Inkomen & sparen** en **Transacties**.

Power BI leest `powerbi/data/*.csv`. Die schrijft `app.py` vanzelf bij het starten en na elke wijziging; met `python powerbi_export.py` kan het ook los. Bedragen tellen zoals in **Overzicht**: uitgaven en inkomen positief, terugbetalingen in dezelfde categorie trekken af.

Map verplaatst? Pas in Power BI de parameter **Map** aan (Gegevens transformeren → Parameters beheren) naar de nieuwe `powerbi\data`-map.

## Test

```
python test_app.py
```

## Op een server (Docker/Portainer)

Portainer → Stacks → Add stack → **Repository** met deze repo, environment variable `TUNNEL_TOKEN` = het token van een eigen Cloudflare Tunnel voor deze app (niet een tunnel die al in een andere stack draait: dan verdeelt Cloudflare het verkeer over beide). In Cloudflare bij die tunnel een eigen (sub)domein als public hostname toevoegen met service `http://boekhouding:8765`. De app heeft zelf geen login en geen open poort: zet er Cloudflare Access (of een ander wachtwoord) voor. De database staat op de VPS in `/opt/boekhouding/boekhouding.db` (niet in git): zet je bestaande `boekhouding.db` daar neer vóór de eerste start en neem die map mee in je backups.
