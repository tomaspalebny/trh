# Bezpečnost (OWASP Top 10:2025)

Hra používá sdílené jádro `seminar_core.py`. Přehled opatření:

| OWASP 2025 | Opatření |
|---|---|
| A01 Broken Access Control | Panel lektora vyžaduje `ADMIN_TOKEN`. Hráčská identita je vázaná na náhodný session token, cizí jméno nejde převzít. WebSockety kontrolují hlavičku Origin (ochrana proti CSWSH). |
| A02 Security Misconfiguration | CSP bez inline skriptů a stylů, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, HSTS za HTTPS. Vypnuté `/docs` a `/openapi.json`. Výchozí bind na 127.0.0.1. |
| A03 Software Supply Chain Failures | Připnuté verze v `requirements.txt`, Dependabot, `pip-audit` v CI. Chart.js je přibalený lokálně, žádné CDN. |
| A04 Cryptographic Failures | Tokeny ze `secrets`, porovnání v konstantním čase, HSTS. |
| A05 Injection | Validace kódu místnosti, jmen (whitelist znaků) a čísel (konečná, v mezích). Data od uživatelů jdou do stránky jen přes `textContent` nebo `esc()`. Stránky jsou statické, server do nich nic nevkládá. |
| A06 Insecure Design | Limity: počet místností, hráčů, lektorských spojení, velikost a frekvence zpráv. Automatický úklid neaktivních místností. Výpočty a skóre počítá jen server. |
| A07 Authentication Failures | Token lektora se posílá v první zprávě WebSocketu (ne v URL, takže nekončí v logu ani historii). Po 5 neúspěšných pokusech z jedné IP následuje blokace na 10 minut. Minimální délka tokenu 12 znaků. |
| A08 Software or Data Integrity Failures | Klient posílá jen rozhodnutí. Ceny, zisky a body počítá a ukládá server. |
| A09 Logging & Alerting Failures | Auditní log (`seminar.audit`): přihlášení a neúspěšné pokusy lektora, akce lektora, odmítnutá spojení a zprávy. Tokeny se nelogují. |
| A10 Mishandling of Exceptional Conditions | Každá zpráva je zpracovaná v `try/except`, klient dostane jen obecnou hlášku. Úklid spojení probíhá ve `finally`. Neplatný vstup se odmítne (fail closed). |

## Provoz
- Nastav `ADMIN_TOKEN` (aspoň 12 znaků, např. `python -c "import secrets;print(secrets.token_urlsafe(16))"`). Bez něj se při startu vygeneruje dočasný token a vypíše se jen do konzole serveru. Na Renderu ho `render.yaml` vygeneruje sám; najdeš ho v nastavení služby (Environment).
- Za reverzní proxy nastav `TRUST_PROXY=1`, aby limit pokusů počítal skutečnou IP klienta.
- Jiné povolené domény pro WebSocket: `ALLOWED_ORIGINS=https://hra.example.cz`.
- Spouštěj s jedním workerem (`--workers 1`), stav hry je v paměti procesu.
- Testy: `pip install -r requirements-dev.txt && pytest -q`.

Zranitelnost hlas soukromě autorovi repozitáře, ne veřejnou issue.
