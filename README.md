# GS Purchase Import

Automate gemstone purchase intake into **EZ JEMS** ERP.

Manager drops a short Excel (Report No + Password + Unit Price + per-stone FWD LOC / FWD SSP). The server fetches each cert image from `aglthai.com`, reads the fields off the image with Google Gemini, applies glossaries, generates Item# codes using BULK PI's convention, and emits a 29-column file matching EZ JEMS's `GS_BULK_IMPORT.xlsx` template. Manager imports the output file directly into EZ JEMS.

**One file in, one file out.** Replaces hand-typing ~10 fields per stone off every certificate.

---

## Stock IDs, SS vs PP and colour (2026-11-25)

- **Column K (`Item #`) for single stones.** The manager enters the last stock ID already in the ERP (e.g. `T001448`) on the upload page (or `--last-stock-id` on the CLI). Every single stone (`IT = SS`) then gets the next ID in intake order (`T001449`, `T001450`, …), keeping the prefix and zero-padding. Failed rows don't use up IDs. Enter the true last ID (include Sold / Purchased stock) and refresh it per upload; the page shows the range assigned and pre-fills the next start. Without a last ID, single-stone Item # is left blank and the row is flagged amber.
- **`IT` is SS or PP per row**, no longer a constant. One stone under the certificate = **SS**; more than one = **PP** (parcel packet, keeps the BULK PI item code). Piece count: optional `Pcs` column in the intake Excel, else the stone count Gemini reads off the certificate, else SS. `Type` (SS/PP) overrides both. If Excel `Pcs` and the certificate count disagree the row is flagged amber.
- **Colour.** `"Vivid Blue (Cornflower Blue)"` → `Color` = Blue (BLU). The template has no intensity/overtone column, so the full AGL wording is written to `Remarks` whenever it says more than the base colour. Same wording always maps the same way.
- **`ERP_VALUE_STYLE`** (`code` default | `name`): `code` writes `Color`/`Shape` as the 3-letter codes in the real template's sample row (BLU, OVL); `name` writes EZ JEMS dropdown names (Blue, Oval). Flip it if a test import shows the ERP expects names.
- **Stone-type codes** now match EZ JEMS's own Type list (TOP, SPL, AQU, MOR, QUA, RBL, TSAV, HGN, …). Stones with no code in that list (kyanite, turquoise, jade, lapis) come back unmatched (amber) rather than inventing a code. Master lists transcribed from EZ JEMS live in `gemstone_intake/data/*.csv`.

---

## Status

~90% complete. End-to-end pipeline runs green on the bulk demo (15 stones, 14 ok + 1 amber). Three stubs remain, each replaceable in one file without touching callers — see [docs/ERP_FIELD_MAPPING.md](docs/ERP_FIELD_MAPPING.md).

| Stub | Replace with |
|------|--------------|
| AGL HTML selectors (`gemstone_intake/extract.py`) | one captured real AGL Thai response HTML |
| Measurement-code rule (`gemstone_intake/item_code.py`) | exact rule from BULK PI GENERATOR's `buildGemstoneCode` |
| Glossary entries marked "confirm" (`gemstone_intake/glossaries.py`) | ERP stock export joined with AGL fetcher output |

---

## Pipeline

```
Manager's intake Excel
[Report No | Password | Unit Price | FWD LOC | FWD SSP | Lot No? | Pcs? | Type?]
          │
          ▼
gemstone_intake.fetch.fetch_report_image(report_no, password)
    • POSTs to aglthai.com/report_check.php (ports Certificate-Scrapper logic)
    • returns raw cert image bytes per row
          │
          ▼
gemstone_intake.vision.extract_from_image(image_bytes)
    • sends the image to Google Gemini (requires GEMINI_API_KEY)
    • returns AGLReport JSON {variety, weight_ct, shape, colour, dimensions, treatment, origin}
          │
          ▼
glossaries + constants layer
    • AGL variety → ERP ST + Item# prefix (3-letter short code)
    • AGL shape   → ERP 3-letter + 2-digit code (OCT → EME override)
    • AGL colour  → ERP 3-letter code (collapses Cornflower Blue → BLU etc.)
    • attach constants (Clarity=EC0, SBK=A, IT=PP, Inv Effect=1, Lab=AGL)
          │
          ▼
item_code.build_gemstone_item_code()
    • SS (1 stone): Item # = next sequential stock ID after the last ERP ID (e.g. T001449)
    • PP (parcel, >1 stone): Item # = BULK PI item code (e.g. RUB10RED55)
          │
          ▼
pipeline.write_output()
    • 29-col GS_BULK_IMPORT.xlsx-shaped file
    • side columns (__Status, __Warnings, __Raw AGL *)
    • amber-tinted partials; red rows skipped
          │
          ▼
Manager imports into EZ JEMS
```

Rate-limited to one AGL call every 2 seconds (matches Certificate-Scrapper's convention). Expect ~3 s per row end-to-end.

---

## Install (local)

```bash
pip install -r requirements.txt
pytest tests/ -q                          # 64 tests, all green
PYTHONPATH=. python demo/build_bulk_demo.py   # offline 15-stone demo (file-based)
```

## Run (web app, locally)

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="your-gemini-key"   # from https://aistudio.google.com
export INTAKE_API_KEY="dev"               # optional; locks /run behind X-API-Key
python -m app.app
# UI at http://localhost:8080
```

## Required / optional env vars

| Var | Required | Purpose |
|-----|----------|---------|
| `GEMINI_API_KEY`   | **yes** for `/run` | Google Gemini key for the vision extractor |
| `INTAKE_API_KEY`   | optional | if set, every `/run` request must carry a matching `X-API-Key` header |
| `GEMINI_MODEL`     | optional | default `gemini-2.0-flash`; override to e.g. `gemini-1.5-pro` for higher accuracy |
| `AGL_LOOKUP_DELAY` | optional | seconds between AGL calls, default `2.0` |

## Deploy to Fly.io

Mirrors `Diacrown/Certificate-Scrapper`'s deployment — same provider, same region.

```bash
fly launch --no-deploy
fly secrets set GEMINI_API_KEY="your-gemini-key"
fly secrets set INTAKE_API_KEY="$(openssl rand -hex 24)"
fly deploy
fly open
```

Full deploy guide: [docs/DEPLOY.md](docs/DEPLOY.md).

---

## Repo layout

```
.
├── gemstone_intake/            # Python package
│   ├── fetch.py                # AGL cert fetcher (ports Certificate-Scrapper)
│   ├── vision.py               # Gemini-based cert-image → AGLReport extractor
│   ├── extract.py              # HTML → AGLReport (used by offline file-based path)
│   ├── constants.py            # ERP constants + 29-column template order
│   ├── glossaries.py           # 5 mapping tables (variety/shape/colour/treatment/origin)
│   ├── item_code.py            # Item# generator (ports BULK PI logic)
│   ├── mapping.py              # AGLReport + intake row → ERP row dict
│   ├── pipeline.py             # run_pipeline_live (live) + run_pipeline (offline)
│   ├── cli.py                  # command-line wrapper
│   └── flask_blueprint.py      # drop-in blueprint for existing Flask apps
├── app/                        # Flask web app for hosted use
│   ├── app.py                  # Flask entry; POST /run live pipeline
│   └── templates/index.html    # VS Code-themed single-upload UI
├── tests/                      # 64 unit tests
├── demo/                       # offline file-based demos
├── docs/
│   ├── DEPLOY.md               # Fly.io deployment walkthrough
│   └── ERP_FIELD_MAPPING.md    # Full 29-column mapping + Sonesh answers
├── Dockerfile                  # python:3.11-slim + gunicorn (600s timeout)
├── fly.toml                    # Fly.io app config (bom region)
├── requirements.txt            # pinned deps
└── .dockerignore / .gitignore
```

---

## Related internal tools

- **[Diacrown/Certificate-Scrapper](https://github.com/Diacrown/Certificate-Scrapper)** — AGL / IGI / HRD / GIA lab-report fetcher. Upstream of this tool; same hosting pattern.
- **BULK PI GENERATOR** — colored-stone + diamond PP-code generator (single-file HTML). Source of the Item# generation convention this tool reuses.
