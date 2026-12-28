# 🏛️ Tržní aréna (verze 2)
Oboustranná aukce (Vernon Smith): nabídka, poptávka, rovnováha, daně a regulace cen.

## Co hra učí
Konvergence k rovnováze, kdo obchoduje a kdo ne (extramarginální obchodníci), efektivita trhu, daňová incidence a ztráta mrtvé váhy, cenový strop a podlaha, dotace, posuny poptávky a nabídky.

## Herní prvky
- Nejlepší nabídka kupujících a prodávajících, páska posledních obchodů, odhad zisku před odesláním.
- Rozbor po kole: rovnovážná cena a množství, efektivita trhu v %, osobní zpětná vazba (měl(a) jsi obchodovat?).
- Lektor: schodovité křivky nabídky a poptávky, ceny obchodů v kole, šoky (daň/dotace, podlaha, strop, posun poptávky a nákladů).

## Spuštění
```bash
pip install -r requirements.txt
ADMIN_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(16))") uvicorn main:app --port 8000
```
Studenti: `http://server/` → kód semináře + jméno. Lektor: `/admin/KOD` → token lektora.
Nasazení na Render: `render.yaml` (token se vygeneruje v Environment služby). Testy: `pip install -r requirements-dev.txt && pytest -q`.

## Bezpečnost
Sdílené jádro `seminar_core.py` podle OWASP Top 10:2025, podrobně viz [SECURITY.md](SECURITY.md).
