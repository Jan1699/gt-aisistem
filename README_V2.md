# GT AI System V2

V2 přidává serverové API, transparentní analýzu výhradně dodaných dat, evidenci zdrojů, sledování toků (přímé vs. odhadované), SQLite audit a demo/paper robota. Původní README a původní verze zůstávají beze změny. Skutečné obchodování je záměrně nedostupné.

## Spuštění
Vyžaduje Python 3.10+ a žádné externí balíčky ani placené služby.

```bash
python -m gt_aisistem
python -m unittest discover -s tests -v
```

Server ve výchozím nastavení poslouchá pouze na `127.0.0.1:8080`. Databáze je `gt_aisistem.sqlite3` (lze změnit `GT_DB_PATH`). Robot je po startu zastaven; obchodování pouze v demo simulaci aktivuje `POST /api/robot/start`. Nikdy neposílá příkazy brokerovi.

## API
- `GET /api/health`, `/api/dashboard`, `/api/robot/status`, `/api/positions`, `/api/decisions`
- `POST /api/market/snapshot` přijímá zdrojová data; požaduje instrument, asset_class (`equity`, `commodity`, `crypto`, `fx`, `bond`), kladnou cenu, zdroj, timestamp s časovou zónou; volitelně ceny `bars` a faktory `factors` (název, hodnota, normalizovaný dopad -1..1, zdroj, čas, `direct`).
- `POST /api/analysis` vyhodnocení snapshotu; skóre 0–100 je analytický index, nikoli pravděpodobnost zisku.
- `POST /api/capital-flows` s `{"flows":[{"asset_class":"equity","amount":100,"source":"...","direct":true}]}`; částky musí pocházet od volajícího.
- `POST /api/robot/start`, `/api/robot/stop` (volitelně `{"emergency":true}`), `/api/robot/tick` s `{"instrument":"..."}`.
- `GET /api/broker/summary`, `/positions`, `/orders`, `/history` (pouze GET).

Ukázkový snapshot není součástí programu: vložte pouze data z důvěryhodného zdroje, který si nakonfigurujete. Čerstvost ceny je 15 minut; faktory 15 dní. Demo stop-loss vzdálenost je 1 % vstupu, take-profit 2 % této vzdálenosti. Velikost pozice odpovídá riziku 0,5 % počáteční demo equity, denní limit je 2 %, nejvýše tři pozice. Poplatky, spread a skluz nejsou odhadovány a v simulaci nejsou započteny; výsledky proto nejsou backtestem ani predikcí výnosu.

## Trading 212 Invest API – read-only
Nastavte na serveru `T212_ACCOUNT=demo` (výchozí) nebo `live`, `T212_API_KEY` a `T212_API_SECRET`. Tajné údaje neposílejte klientovi ani je neukládejte do repozitáře. Klient používá Basic Auth a pouze dokumentované GET požadavky na summary/positions/orders/history. Jeho API přístup nezapíná skutečné obchodování. Chybějící údaje vrátí chybu konfigurace, žádná lokální tržní data se nedoplňují.

## Bezpečnost a omezení
API nemá uživatelskou autentizaci; ponechte ho na localhostu, nevystavujte přímo internetu. Pro nasazení je nutné doplnit autentizaci, TLS/reverse proxy, tajné úložiště, rate limiting a provozní dohled. Prohlížečové klienty, notifikace/push, živé tržní feedy, fundamentální ekonomické databáze, CFD analytika a nezávislý historický backtest zatím nejsou implementovány. Capital-flow endpoint pouze klasifikuje a sčítá explicitně dodaná pozorování; nezískává je automaticky.
