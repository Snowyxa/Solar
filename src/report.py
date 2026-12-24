"""HTML report: the answer, one chart and one table on a single page."""

from datetime import datetime
from html import escape

from .home_energy import headline, summarize_home_energy

CSS = """
:root {
    color-scheme: light;
    --page: #f9f9f9; --card: #ffffff; --ink: #191919; --muted: #666666;
    --line: #e7e7e7; --base: #c2c2c2;
    --solar: #f47230; --battery: #00b894; --grid: #257de0;
}
:root[data-theme="dark"] {
    color-scheme: dark;
    --page: #0b0b0b; --card: #191919; --ink: #efefef; --muted: #9c9c9c;
    --line: #303030; --base: #474747;
    --solar: #e76624; --battery: #00a888; --grid: #338ced;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; background: var(--page); color: var(--ink); padding: 40px 20px; }
main { max-width: 760px; margin: 0 auto; }
.top { display: flex; justify-content: space-between; align-items: center; }
button { font: inherit; font-size: 13px; color: var(--muted); background: none; border: 1px solid var(--line); border-radius: 8px; padding: 4px 12px; cursor: pointer; }
button:hover { color: var(--ink); }
.muted, footer { color: var(--muted); }
h1 { font-size: 34px; line-height: 1.2; font-weight: 650; letter-spacing: -0.02em; margin: 6px 0; }
h2 { font-size: 15px; font-weight: 600; }
.numbers { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin: 28px 0; }
.numbers b { display: block; font-size: 24px; font-weight: 600; }
.numbers small { font-size: 14px; font-weight: 400; color: var(--muted); }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin-bottom: 16px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 13px; color: var(--muted); }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; }
.solar { background: var(--solar); } .battery { background: var(--battery); } .grid { background: var(--grid); }
.plot { position: relative; display: flex; height: 180px; margin: 30px 0 0 34px; border-bottom: 1px solid var(--base); }
.tick { position: absolute; left: 0; right: 0; border-top: 1px solid var(--line); }
.tick span { position: absolute; right: 100%; top: -9px; padding-right: 8px; font-size: 12px; line-height: 18px; color: var(--muted); }
.day { position: relative; flex: 1; display: flex; flex-direction: column-reverse; align-items: center; outline: none; }
.day > i { width: 62%; max-width: 24px; border-top: 2px solid var(--card); }
.day > i:last-of-type { border-radius: 6px 6px 0 0; }
.day:hover, .day:focus-visible { background: color-mix(in srgb, var(--ink) 6%, transparent); }
.tip { display: none; position: absolute; bottom: calc(100% + 6px); z-index: 1; white-space: nowrap; background: var(--ink); color: var(--card); border-radius: 8px; padding: 8px 12px; font-size: 13px; pointer-events: none; }
.day:hover .tip, .day:focus-visible .tip { display: block; }
.day.first .tip { left: 0; } .day.last .tip { right: 0; }
.days { display: flex; margin: 6px 0 0 34px; font-size: 12px; line-height: 1.3; color: var(--muted); text-align: center; }
.days span { flex: 1; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th { font-size: 13px; font-weight: 500; color: var(--muted); }
th, td { padding: 9px 8px; text-align: right; white-space: nowrap; border-bottom: 1px solid var(--line); }
th:first-child, td:first-child { text-align: left; padding-left: 0; }
th:last-child, td:last-child { padding-right: 0; }
tr:last-child td { border-bottom: 0; }
.level { display: inline-block; position: relative; width: 90px; height: 8px; margin-right: 10px; border-radius: 4px; background: color-mix(in srgb, var(--battery) 22%, var(--card)); }
.level i { display: block; height: 100%; border-radius: 4px; background: var(--battery); }
.level u { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--muted); }
.note { font-size: 13px; color: var(--muted); margin-top: 12px; }
summary { cursor: pointer; font-weight: 600; }
details .scroll { margin-top: 10px; }
footer { font-size: 13px; margin-top: 24px; }
a { color: inherit; }
@media (max-width: 520px) { h1 { font-size: 27px; } .numbers b { font-size: 19px; } .level { display: none; } .card { padding: 16px; } th, td { padding: 9px 6px; } }
"""

# Starts with the light/dark setting of the computer. The button changes it and remembers it.
THEME_START = """
const root = document.documentElement;
function setTheme(name) { root.dataset.theme = name; }
let saved = null;
try { saved = localStorage.getItem('solar-theme'); } catch (e) {}
setTheme(saved || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
"""
THEME_BUTTON = """
const button = document.getElementById('theme');
function label() { button.textContent = root.dataset.theme === 'dark' ? 'Light mode' : 'Dark mode'; }
button.onclick = () => {
    setTheme(root.dataset.theme === 'dark' ? 'light' : 'dark');
    try { localStorage.setItem('solar-theme', root.dataset.theme); } catch (e) {}
    label();
};
label();
"""

SOURCE_LINKS = {
    'tutiempo.net': 'https://en.tutiempo.net',
    'open-meteo.com': 'https://open-meteo.com',
}


def _date(row):
    return datetime.strptime(row['Date'], '%Y-%m-%d')


def _short(row):
    """For example: Fri 25 Dec"""
    date = _date(row)
    return f"{date:%a} {date.day} {date:%b}"


def grid_step(top):
    """Distance between grid lines: a round number that gives two to four lines."""
    return next(n * 10 ** e for e in range(-2, 9) for n in (1, 2, 5) if top / (n * 10 ** e) < 5)


def _chart(rows, parts, describe):
    """Stacked columns, one per day. parts = [(css class, column name), ...]"""
    top = max(max(sum(r[col] for _, col in parts) for r in rows), 0.1)
    html = ""
    for i, r in enumerate(rows):
        bars = "".join(f'<i class="{css}" style="height:{r[col] / top * 100:.2f}%"></i>'
                       for css, col in parts if r[col] > 0)
        side = "first" if i < len(rows) / 2 else "last"
        text = describe(r)
        html += (f'<div class="day {side}" tabindex="0" role="img" aria-label="{_short(r)}: {", ".join(text)}">{bars}'
                 f'<div class="tip"><b>{_short(r)}</b><br>{"<br>".join(text)}</div></div>')
    step = grid_step(top)
    ticks = "".join(f'<div class="tick" style="bottom:{i * step / top * 100:.2f}%"><span>{i * step:g}</span></div>'
                    for i in range(1, int(top / step + 1e-9) + 1))
    days = "".join(f"<span>{r['DayName'][:2]}<br>{_date(r).day}</span>" for r in rows)
    return f'<div class="plot">{ticks}{html}</div><div class="days">{days}</div>'


def _home_energy(rows, config):
    battery = config['battery']
    low, high = battery['min_soc'], battery['max_soc']
    total = summarize_home_energy(rows)
    title, detail = headline(total)

    chart = _chart(
        rows,
        [('solar', 'SolarToHome_kWh'), ('battery', 'BatteryDischarge_kWh'), ('grid', 'FromGrid_kWh')],
        lambda r: [f"Solar {r['SolarToHome_kWh']:.1f} kWh", f"Battery {r['BatteryDischarge_kWh']:.1f} kWh",
                   f"Grid {r['FromGrid_kWh']:.1f} kWh"])
    table = "".join(f"""
        <tr><td>{_short(r)}</td><td>{r['Production_kWh']:.1f}</td>
        <td><span class="level"><i style="width:{r['BatteryEnd_SOC']}%"></i><u style="left:{low}%"></u><u style="left:{high}%"></u></span>{r['BatteryEnd_SOC']:.0f}%</td>
        <td>{r['ToGrid_kWh']:.1f}</td><td>{r['FromGrid_kWh']:.1f}</td></tr>""" for r in rows)

    return f"""
    <h1>{title}</h1>
    <p>{detail}</p>
    <section class="numbers">
        <div><span class="muted">Own power</span><b>{total['OwnPower_pct']:.0f}%</b></div>
        <div><span class="muted">From grid</span><b>{total['FromGrid_kWh']:.1f} <small>kWh</small></b></div>
        <div><span class="muted">To grid</span><b>{total['ToGrid_kWh']:.1f} <small>kWh</small></b></div>
    </section>
    <section class="card">
        <h2>What powers your home each day (kWh)</h2>
        <div class="legend"><span><i class="solar"></i>Solar</span><span><i class="battery"></i>Battery</span><span><i class="grid"></i>Grid</span></div>
        {chart}
    </section>
    <section class="card">
        <div class="scroll"><table>
            <tr><th>Day</th><th>Solar</th><th>Battery</th><th>To grid</th><th>From grid</th></tr>{table}
        </table></div>
        <p class="note">Amounts are in kWh. Battery is the level at the end of the day. It stays between your {low:g}% minimum and {high:g}% maximum. The first day starts at {rows[0]['BatteryStart_SOC']:g}%.</p>
    </section>"""


def _solar_table(rows):
    body = "".join(f"""
        <tr><td>{_short(r)}</td><td>{r['SolarRadiation_kWh_m2']:.2f}</td><td>{r['Production_kWh']:.2f}</td>
        <td>{r['ChargePercentage']:.1f}%</td></tr>""" for r in rows)
    return f"""<div class="scroll"><table>
            <tr><th>Day</th><th>Sun (kWh/m²)</th><th>Solar made (kWh)</th><th>Battery charge</th></tr>{body}
        </table></div>
        <p class="note">Battery charge = how far one day of solar fills an empty battery, before any home use.</p>"""


def _solar_only(rows):
    """Main part of the report when no home use is set."""
    total = sum(r['Production_kWh'] for r in rows)
    best = max(rows, key=lambda r: r['Production_kWh'])
    chart = _chart(rows, [('solar', 'Production_kWh')],
                   lambda r: [f"Solar {r['Production_kWh']:.1f} kWh", f"Battery charge {r['ChargePercentage']:.0f}%"])
    return f"""
    <h1>{total:.0f} kWh of solar in {len(rows)} days</h1>
    <p>The best day is {_short(best)}, with {best['Production_kWh']:.1f} kWh.</p>
    <section class="numbers">
        <div><span class="muted">Average per day</span><b>{total / len(rows):.1f} <small>kWh</small></b></div>
        <div><span class="muted">Best day</span><b>{best['Production_kWh']:.1f} <small>kWh</small></b></div>
        <div><span class="muted">Average charge</span><b>{sum(r['ChargePercentage'] for r in rows) / len(rows):.0f}%</b></div>
    </section>
    <section class="card"><h2>Solar made each day (kWh)</h2>{chart}</section>
    <section class="card">{_solar_table(rows)}</section>"""


def generate_html_report(prognosis_data, home_data, config, location, report_file):
    """Write the report. home_data may be empty: then it shows solar only."""
    location = escape(str(location))
    panels, battery = config['solar_panel'], config['battery']
    source = prognosis_data[0].get('Source', '')
    link = f'<a href="{SOURCE_LINKS[source]}">{source}</a>' if source in SOURCE_LINKS else escape(source)

    if home_data:
        content = _home_energy(home_data, config) + f"""
    <details class="card"><summary>Solar details</summary>{_solar_table(prognosis_data)}</details>"""
        home = f" · Home {config['home']['daily_use_kwh']:g} kWh per day"
    else:
        content, home = _solar_only(prognosis_data), ""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solar forecast - {location}</title>
<style>{CSS}</style>
<script>{THEME_START}</script>
</head>
<body>
<main>
    <div class="top"><p class="muted">{location} · {_short(prognosis_data[0])} to {_short(prognosis_data[-1])}</p><button id="theme">Dark mode</button></div>
    {content}
    <footer>
        {panels['count']} panels · {battery['count'] * battery['capacity_kwh_per_battery']:g} kWh battery{home}<br>
        Forecast from {link} · Updated {datetime.now():%Y-%m-%d %H:%M}
    </footer>
</main>
<script>{THEME_BUTTON}</script>
</body>
</html>"""

    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(html, encoding='utf-8')
    return report_file
