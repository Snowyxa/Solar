"""HTML report: one page with the answer, the home energy table and the solar table."""

from datetime import datetime
from html import escape

from .home_energy import summarize_home_energy


def _home_energy_html(home_data, config):
    """The "can I live on solar and battery?" part of the report."""
    battery = config['battery']
    total = summarize_home_energy(home_data)
    grid_free = total['GridFreeDays'] == total['Days']
    low, high = battery['min_soc'], battery['max_soc']

    if grid_free:
        title = "Yes, you can live on solar and battery"
        detail = f"No grid power is needed for the next {total['Days']} days."
    else:
        title = "No, you still need the grid"
        detail = (f"{total['GridFreeDays']} of {total['Days']} days work without the grid. "
                  f"Solar gives {total['Production_kWh'] / total['Days']:.1f} kWh per day on average, "
                  f"your home uses {config['home']['daily_use_kwh']:g} kWh.")

    rows = ""
    for r in home_data:
        from_grid_color = "#4CAF50" if r['GridFree'] == 'yes' else "#FF9800"
        rows += f"""
        <tr>
            <td>{r['Date']}</td>
            <td>{r['DayName']}</td>
            <td>{r['Production_kWh']:.2f}</td>
            <td>{r['HomeUse_kWh']:.2f}</td>
            <td>{r['BatteryEnd_SOC']:.0f}%</td>
            <td><div class="soc"><div class="soc-fill" style="width: {r['BatteryEnd_SOC']}%"></div><span class="soc-mark" style="left: {low}%"></span><span class="soc-mark" style="left: calc({high}% - 2px)"></span></div></td>
            <td>{r['ToGrid_kWh']:.2f}</td>
            <td style="color: {from_grid_color}; font-weight: bold;">{r['FromGrid_kWh']:.2f}</td>
        </tr>"""

    return f"""
        <div class="answer {'yes' if grid_free else 'no'}">
            <strong>{title}</strong>
            {detail}
        </div>
        <div class="stats">
            <div class="stat">
                <div class="stat-label">Own power</div>
                <div class="stat-value">{total['OwnPower_pct']:.0f}%</div>
                <div class="stat-detail">of home use, from solar and battery</div>
            </div>
            <div class="stat">
                <div class="stat-label">From grid</div>
                <div class="stat-value">{total['FromGrid_kWh']:.1f} kWh</div>
                <div class="stat-detail">in {total['Days']} days</div>
            </div>
            <div class="stat">
                <div class="stat-label">To grid</div>
                <div class="stat-value">{total['ToGrid_kWh']:.1f} kWh</div>
                <div class="stat-detail">solar left over</div>
            </div>
        </div>
        <h2>Home energy per day</h2>
        <div class="table-wrap"><table>
            <thead>
                <tr>
                    <th>Date</th>
                    <th>Day</th>
                    <th>Solar (kWh)</th>
                    <th>Home use (kWh)</th>
                    <th>Battery at end</th>
                    <th class="bar-col">Battery</th>
                    <th>To grid (kWh)</th>
                    <th>From grid (kWh)</th>
                </tr>
            </thead>
            <tbody>
                {rows}
            </tbody>
        </table></div>
        <p class="note">White lines = your minimum ({low:g}%) and maximum ({high:g}%) battery level. The first day starts at {home_data[0]['BatteryStart_SOC']:g}%.</p>
"""


def generate_html_report(prognosis_data, home_data, config, location, report_file):
    """Generate a nice HTML report file."""
    location = escape(str(location))
    panel_cfg = config.get('solar_panel', {})
    battery_cfg = config.get('battery', {})
    system_eff = config.get('system', {}).get('efficiency', 0.85)
    
    total_production = sum(r['Production_kWh'] for r in prognosis_data)
    avg_charge = sum(r['ChargePercentage'] for r in prognosis_data) / len(prognosis_data)
    best_day = max(prognosis_data, key=lambda x: x['ChargePercentage'])
    
    # Build table rows
    rows_html = ""
    for r in prognosis_data:
        charge_pct = r['ChargePercentage']
        if charge_pct >= 50:
            color = "#4CAF50"  # green
        elif charge_pct >= 25:
            color = "#FF9800"  # orange
        else:
            color = "#f44336"  # red
        
        rows_html += f"""
        <tr>
            <td>{r['Date']}</td>
            <td>{r['DayName']}</td>
            <td>{r['SolarRadiation_kWh_m2']:.2f}</td>
            <td>{r['Production_kWh']:.2f}</td>
            <td style="color: {color}; font-weight: bold;">{charge_pct:.1f}%</td>
            <td><div style="background: linear-gradient(90deg, {color} {charge_pct}%, #333 {charge_pct}%); height: 20px; border-radius: 4px;"></div></td>
        </tr>"""
    
    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Solar Forecast - {location}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #1a1a2e; 
            color: #eee; 
            padding: 20px;
            min-height: 100vh;
        }}
        .container {{ max-width: 1000px; margin: 0 auto; }}
        h1 {{ 
            color: #ffd700; 
            margin-bottom: 5px;
            font-size: 28px;
        }}
        h2 {{ font-size: 18px; margin: 30px 0 12px; }}
        .answer {{ padding: 18px; border-radius: 8px; margin-bottom: 15px; background: #252540; border-left: 6px solid; }}
        .answer.yes {{ border-color: #4CAF50; }}
        .answer.no {{ border-color: #FF9800; }}
        .answer strong {{ display: block; font-size: 22px; margin-bottom: 4px; }}
        .note {{ color: #aaa; font-size: 13px; margin-top: 8px; }}
        .table-wrap {{ overflow-x: auto; }}
        .soc {{ position: relative; background: #333; height: 20px; border-radius: 4px; overflow: hidden; min-width: 100px; }}
        .soc-fill {{ background: #4CAF50; height: 100%; }}
        .soc-mark {{ position: absolute; top: 0; bottom: 0; width: 2px; background: #fff; }}
        .subtitle {{ color: #aaa; margin-bottom: 20px; }}
        .stats {{ 
            display: grid; 
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); 
            gap: 15px; 
            margin-bottom: 25px; 
        }}
        .stat {{ 
            background: #252540; 
            padding: 15px; 
            border-radius: 8px;
            border-left: 4px solid #ffd700;
        }}
        .stat-label {{ color: #aaa; font-size: 12px; text-transform: uppercase; }}
        .stat-value {{ font-size: 24px; font-weight: bold; color: #fff; }}
        .stat-detail {{ font-size: 12px; color: #aaa; }}
        table {{ 
            width: 100%; 
            border-collapse: collapse; 
            background: #252540;
            border-radius: 8px;
            overflow: hidden;
        }}
        th {{ 
            background: #1a1a2e; 
            padding: 12px 8px; 
            text-align: left;
            color: #ffd700;
            font-weight: 600;
        }}
        td {{ padding: 10px 8px; border-bottom: 1px solid #333; }}
        tr:hover {{ background: #2a2a4a; }}
        .bar-col {{ width: 150px; }}
        .footer {{ margin-top: 20px; color: #aaa; font-size: 12px; text-align: center; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>☀️ Solar Forecast - {location}</h1>
        <p class="subtitle">Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Forecast: {prognosis_data[0]['Date']} to {prognosis_data[-1]['Date']}</p>
        
        {_home_energy_html(home_data, config) if home_data else ''}
        <h2>Solar production</h2>
        <div class="stats">
            <div class="stat">
                <div class="stat-label">System</div>
                <div class="stat-value">{panel_cfg.get('count', 1)} Panels</div>
                <div class="stat-detail">{panel_cfg.get('area_per_panel_m2', 1.8)}m² @ {round(panel_cfg.get('efficiency', 0.2)*100)}% eff</div>
            </div>
            <div class="stat">
                <div class="stat-label">Battery</div>
                <div class="stat-value">{battery_cfg.get('capacity_kwh_per_battery', 10) * battery_cfg.get('count', 1):.0f} kWh</div>
                <div class="stat-detail">{battery_cfg.get('count', 1)}x {battery_cfg.get('capacity_kwh_per_battery', 10)} kWh</div>
            </div>
            <div class="stat">
                <div class="stat-label">Total Production ({len(prognosis_data)} days)</div>
                <div class="stat-value">{total_production:.1f} kWh</div>
                <div class="stat-detail">Avg {total_production/len(prognosis_data):.1f} kWh/day</div>
            </div>
            <div class="stat">
                <div class="stat-label">Avg Charge</div>
                <div class="stat-value">{avg_charge:.1f}%</div>
                <div class="stat-detail">Best: {best_day['DayName'][:3]} {best_day['ChargePercentage']:.0f}%</div>
            </div>
        </div>
        
        <div class="table-wrap"><table>
            <thead>
                <tr>
                    <th>Date</th>
                    <th>Day</th>
                    <th>Solar (kWh/m²)</th>
                    <th>Production (kWh)</th>
                    <th>Charge %</th>
                    <th class="bar-col">Battery</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table></div>
        <p class="note">Charge % = how far one day of solar would fill an empty battery, before any home use.</p>
        
        <p class="footer">Solar Pipeline CLI • System efficiency: {round(system_eff*100)}%</p>
    </div>
</body>
</html>"""
    
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(html, encoding='utf-8')
    return report_file
