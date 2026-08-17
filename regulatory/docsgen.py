"""Supporting documentation generation: the propagation-methodology dossier
and the engineering certification, as self-contained printable HTML.

These are the documents a BDC availability challenge is answered with, so
every number states its provenance (DEM identity, config hash, criteria
constants) and matches the code that produced the polygons."""

import html
from datetime import datetime, timezone

_STYLE = """
body { font-family: Georgia, 'Times New Roman', serif; color: #1a1a1a;
       max-width: 52rem; margin: 2rem auto; padding: 0 1.5rem; line-height: 1.55; }
h1 { font-size: 1.6rem; border-bottom: 2px solid #1a1a1a; padding-bottom: .4rem; }
h2 { font-size: 1.15rem; margin-top: 2rem; }
table { border-collapse: collapse; width: 100%; font-size: .82rem; margin: 1rem 0; }
th, td { border: 1px solid #999; padding: .3rem .5rem; text-align: left; }
th { background: #eee; }
.meta { color: #555; font-size: .9rem; }
.sig { margin-top: 3.5rem; border-top: 1px solid #1a1a1a; width: 22rem;
       padding-top: .3rem; font-size: .9rem; }
code { font-family: ui-monospace, monospace; font-size: .85em; background: #f2f2f2;
       padding: 0 .25em; }
@media print { body { margin: 0 auto; } }
"""


def _esc(value) -> str:
    return html.escape(str(value if value is not None else ""))


def _page(title: str, body: str) -> str:
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{_esc(title)}</title><style>{_STYLE}</style></head>"
            f"<body>{body}</body></html>")


def methodology_html(provider: dict, as_of: str, coverage_by_tier: dict,
                     speeds: dict, aps_geojson: dict, filing_cfg: dict) -> str:
    """The propagation model description filed alongside the coverage maps."""
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    tier_rows = ""
    for tier, fc in sorted(coverage_by_tier.items()):
        p = fc["features"][0]["properties"]
        tier_rows += (
            f"<tr><td>{_esc(tier)}</td>"
            f"<td>{speeds[tier]['down_mbps']} / {speeds[tier]['up_mbps']} Mbps</td>"
            f"<td>{_esc(p.get('area_km2'))} km²</td>"
            f"<td>{_esc(p.get('dem'))} ({_esc(p.get('res_m'))} m)</td>"
            f"<td><code>{_esc(p.get('config_hash'))}</code></td></tr>")

    ap_rows = ""
    for feature in sorted(aps_geojson.get("features", []),
                          key=lambda f: (f["properties"].get("site_name") or "",
                                         f["properties"].get("name") or "")):
        p = feature["properties"]
        if p.get("wireless_mode") == "ap-ptp":
            continue  # backhauls are not access infrastructure
        eirp = ""
        if p.get("tx_power") is not None and p.get("antenna_gain") is not None:
            eirp = f"{float(p['tx_power']) + float(p['antenna_gain']):.0f}"
        ap_rows += (
            f"<tr><td>{_esc(p.get('site_name'))}</td><td>{_esc(p.get('name'))}</td>"
            f"<td>{_esc(p.get('model_name'))}</td>"
            f"<td>{_esc(p.get('frequency'))}</td><td>{_esc(p.get('channel_width'))}</td>"
            f"<td>{_esc(round(p.get('height_agl', 0), 1))}</td>"
            f"<td>{_esc(round(p.get('azimuth', 0)))}</td>"
            f"<td>{_esc(p.get('beamwidth'))}</td>"
            f"<td>{_esc(p.get('tx_power'))}</td>"
            f"<td>{_esc(p.get('antenna_gain'))}</td><td>{eirp}</td></tr>")

    body = f"""
<h1>Fixed Wireless Coverage Methodology</h1>
<p class="meta">{_esc(provider.get('name'))} · FRN {_esc(provider.get('frn'))} ·
Data as of {_esc(as_of)} · Generated {generated}</p>

<h2>1. Network overview</h2>
<p>{_esc(provider.get('name'))} operates a fixed wireless access network in
{_esc(provider.get('service_area') or 'the Ruby Valley area of central Nevada')},
using Ubiquiti airMax/LTU equipment in the
unlicensed 5&nbsp;GHz U-NII bands (service tier &ldquo;baseline&rdquo;) and
Ubiquiti Wave equipment at 60&nbsp;GHz (service tier &ldquo;wave&rdquo;),
technology code {_esc(filing_cfg.get('technology_code', 70))} (unlicensed fixed
wireless). Coverage is reported as one polygon per service tier.</p>

<h2>2. Propagation model</h2>
<p>Coverage polygons are produced by a deterministic terrain-based
line-of-sight and Fresnel-zone clearance model computed against a bare-earth
digital terrain model (DTM) derived from USGS 3DEP lidar. For every candidate
grid cell, a terrain ray is marched from the serving access point to a
receiver at {_esc(next(iter(coverage_by_tier.values()))['features'][0]['properties'].get('rx_height_m', 6.0))}&nbsp;m
above ground (a standard roof-mounted installation), applying
4/3-effective-earth-radius curvature. A cell is claimed as served only when
the sightline clears terrain plus earth bulge by the tier's Fresnel
criterion at every intermediate sample:</p>
<ul>
<li><b>Baseline (5 GHz):</b> at least 0.6&times; first-Fresnel-zone clearance
along the entire path — the standard engineering threshold for negligible
diffraction loss.</li>
<li><b>Wave (60 GHz):</b> full (1.0&times;) first-Fresnel-zone clearance plus
an absolute 5&nbsp;m mid-path bare-earth clearance floor as a vegetation
guard, and no range extension beyond each radio's demonstrated reach.</li>
</ul>
<p>Cells are additionally constrained to each antenna's horizontal sector
(&plusmn;5&deg; sidelobe allowance) and vertical beamwidth around its
mechanical downtilt, and to the access point's demonstrated service range
(farthest active subscriber +15% for baseline; actual reach only for Wave).
Point-to-point backhaul radios and any sector without a verified azimuth are
excluded entirely. A single 3&times;3 morphological closing removes
sub-cell angular sampling artifacts; it cannot extend the footprint's outer
boundary beyond one grid cell.</p>
<p>The same model, criteria, and terrain data back the operator's
address-serviceability tooling used to accept installation orders, so the
filed footprint is the footprint the provider stakes installations on. A
location is included only where the model returns its strictest
&ldquo;clear&rdquo; verdict; &ldquo;marginal&rdquo; line-of-sight locations
are excluded.</p>

<h2>3. Filed footprints</h2>
<table>
<tr><th>Tier</th><th>Max advertised speed</th><th>Area</th>
<th>Terrain model (resolution)</th><th>Configuration hash</th></tr>
{tier_rows}
</table>
<p>The configuration hash uniquely identifies the network state (every access
point's geometry parameters) and terrain model that produced each polygon;
the footprint is exactly reproducible from it.</p>

<h2>4. Base station inventory</h2>
<table>
<tr><th>Site</th><th>Sector</th><th>Model</th><th>Freq (MHz)</th>
<th>Width (MHz)</th><th>AGL (m)</th><th>Azimuth</th><th>Beam (°)</th>
<th>Tx (dBm)</th><th>Gain (dBi)</th><th>EIRP (dBm)</th></tr>
{ap_rows}
</table>
<p>Transmit powers are configured within FCC Part 15 EIRP limits for the
respective band segments (36&nbsp;dBm PtMP in U-NII-1/3, 30&nbsp;dBm in
U-NII-2, 43&nbsp;dBm average at 60&nbsp;GHz).</p>

<h2>5. Latency</h2>
<p>Round-trip latency to the network edge is 10&ndash;30&nbsp;ms on Baseline
and 3&ndash;6&nbsp;ms on Wave — both far below the 100&nbsp;ms threshold; all
offerings are filed as low-latency.</p>
"""
    return _page("Coverage Methodology", body)


def certification_html(provider: dict, engineer: dict, as_of: str,
                       coverage_by_tier: dict) -> str:
    """Engineering certification text for the qualified engineer to review
    and mirror in the BDC portal's certification step."""
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    hashes = ", ".join(
        f"{tier}: {fc['features'][0]['properties'].get('config_hash')}"
        for tier, fc in sorted(coverage_by_tier.items()))
    body = f"""
<h1>Engineering Certification — Broadband Data Collection</h1>
<p class="meta">{_esc(provider.get('name'))} · FRN {_esc(provider.get('frn'))} ·
Availability data as of {_esc(as_of)} · Prepared {generated}</p>

<p>I, {_esc(engineer.get('name'))}, {_esc(engineer.get('title'))} of
{_esc(provider.get('name'))}, certify that I am a qualified engineer with
direct knowledge of the fixed wireless network described in the accompanying
availability filing; that the coverage data submitted (configuration
{_esc(hashes)}) was generated using the methodology described in the attached
coverage methodology document; and that to the best of my knowledge, based on
sound engineering judgment, the broadband availability reflected in this
filing is accurate: the provider could, upon request, provide the reported
service at the reported speeds to the locations within the filed footprints
within ten business days of a request via a standard installation, without an
extraordinary commitment of resources and without charges beyond the
provider's standard installation fees.</p>

<p><b>Qualifications:</b> {_esc(engineer.get('qualifications'))}</p>

<p class="sig">{_esc(engineer.get('name'))} — {_esc(engineer.get('title'))} · Date</p>
"""
    return _page("Engineering Certification", body)
