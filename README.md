# Lavalink Regulatory

Compiles all materials for Lavalink's semiannual FCC data filings — **BDC
availability** (coverage polygons, technology/speed attributes, methodology
dossier, engineering certification) and **Form 477 subscription data**
(subscriber counts by census tract) — into an archived, upload-ready bundle
per cycle, with a filing checklist and deadline tracker.

The FCC portals have no submission API; a human uploads the bundle. This app
makes sure the bundle is complete, defensible, and reproducible.

![Dashboard](docs/img/regulatory-dashboard.png)

## Architecture

```
run.py                     entry point (--config/--host/--port/--debug)
regulatory/
  config.py                YAML + env config (UISP_CRM_KEY, SPECTMAP_TOKEN, …)
  cycles.py                filing-cycle calendar (as-of Jun 30 → due Sep 1, …)
  plans.py                 canonical plan registry (config/plans.yaml)
  crm.py                   UISP CRM client / snapshot source (read-only)
  spectmap_client.py       SpectMap API client (coverage.geojson, aps)
  tracts.py                local TIGER census-tract point-in-polygon
  bdc.py                   BDC availability artifacts (polygons + attributes)
  f477.py                  Form 477 subscription counts
  qa.py                    pre-filing cross-checks
  docsgen.py               methodology + certification documents
  pipeline.py              the compile pipeline
  filings.py               bundle archive + per-cycle checklist
  server.py                Flask app factory
static/                    vanilla-JS dashboard (spectmap theme)
tools/fetch_tiger.py       one-time TIGER tract boundary download
tools/make_demo_data.py    fictional demo dataset (runs with zero config)
config/plans.yaml          ★ canonical plan/speed registry (source of truth)
config/obligations.yaml    tracked recurring obligations
data/filings/<as-of>/      one immutable bundle per cycle (gitignored)
```

Propagation truth lives in **lavalink-spectmap** (`/api/coverage.geojson`,
R14): footprints are computed there at point-serviceability rigor (clear
verdicts only) and consumed here over HTTP, so the filed map can never drift
from the serviceability tool that accepts installs.

## Key design decisions

- **Polygons, clear-only**: availability is filed as coverage polygons
  (tech code 70) covering only "clear" verdicts — the same points the public
  lookup calls SERVED. Two footprints: baseline 100/20, wave 300/50
  (derived from `config/plans.yaml`, max advertised per tier).
- **No customer-data egress**: census tracts are assigned locally against
  TIGER boundaries. Clients without coordinates are flagged for fixing in
  UISP, never sent to an external geocoder.
- **As-of dates**: subscriber counts reconstruct the as-of date from CRM
  activeFrom/activeTo; network state is live UISP state with a checklist
  attestation that nothing material changed since the as-of date. Every
  bundle archives its input snapshots.
- **QA gate**: active subscribers outside the filed footprint are flagged —
  BDC requires subscriber locations be reported as served, so these are
  either footprint under-claims or bad CRM coordinates.

## Running

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tools/make_demo_data.py     # demo mode (no config needed)
.venv/bin/python run.py                      # http://127.0.0.1:8082
```

Demo mode kicks in automatically when no CRM key is configured (bundled
fictional "Ruby Valley" data). For production, copy
`config/config_example.yaml` → `config/config.yaml`, set provider/engineer
identity, and provide `UISP_CRM_KEY`, `SPECTMAP_URL`, `SPECTMAP_TOKEN` via
the environment. Fetch real tract boundaries once with
`python tools/fetch_tiger.py`.

Tests: `.venv/bin/python -m pytest`

![Filing checklist](docs/img/regulatory-checklist.png)

## Deployment

Run it like any small Flask app: a checkout on an internal host, a systemd
(`--user`) unit that starts `run.py`, and secrets supplied via environment
variables (`UISP_CRM_KEY`, `SPECTMAP_TOKEN`, `REGULATORY_TOKEN`) from a file
outside the repo. Bind a loopback or private/VPN interface only — never a
public one, and put no public vhost in front of it.

**Security model**: this is an internal ops tool designed to live on a
trusted operations network behind a VPN. Reads are open to whoever can reach
the bind address; state-changing endpoints (compile, checklist writes) honor
an optional shared-secret token (`X-Api-Token`) and fall back to
loopback-only callers when no token is configured. It is not hardened for
exposure to the public internet.
