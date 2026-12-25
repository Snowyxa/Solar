"""The Solar window: settings on the left, the answer, a chart and a table on the right."""

from __future__ import annotations

import copy
import ctypes
import json
import logging
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import ttk

import pandas as pd

from gui.settings_file import save_settings
from src import solar_pipeline
from src.config import CONFIG_FILE, SOURCES, ConfigError, validate_config
from src.home_energy import headline, summarize_home_energy
from src.report import grid_step

THEME_FILE = solar_pipeline.DATA_DIR / "gui_theme.json"

THEMES = {
    'light': {'page': '#f9f9f9', 'card': '#ffffff', 'ink': '#191919', 'muted': '#666666',
              'line': '#e7e7e7', 'base': '#c2c2c2', 'select': '#e7f0fb', 'button': '#191919',
              'button_ink': '#ffffff', 'error': '#b3261e',
              'solar': '#f47230', 'battery': '#00b894', 'grid': '#257de0'},
    'dark': {'page': '#0b0b0b', 'card': '#191919', 'ink': '#efefef', 'muted': '#9c9c9c',
             'line': '#303030', 'base': '#474747', 'select': '#26364a', 'button': '#efefef',
             'button_ink': '#191919', 'error': '#ff8a80',
             'solar': '#e76624', 'battery': '#00a888', 'grid': '#338ced'},
}

# (section, setting, label). Section None = top of config.yaml.
FIELDS = [
    ("Home", [
        ('home', 'daily_use_kwh', "Use per day (kWh)"),
    ]),
    ("Battery", [
        ('battery', 'count', "Batteries"),
        ('battery', 'capacity_kwh_per_battery', "Size of one (kWh)"),
        ('battery', 'max_charge_rate_kw_per_battery', "Charge speed (kW)"),
        ('battery', 'min_soc', "Lowest level (%)"),
        ('battery', 'max_soc', "Highest level (%)"),
        ('battery', 'start_soc', "Level at start (%)"),
    ]),
    ("Solar panels", [
        ('solar_panel', 'count', "Panels"),
        ('solar_panel', 'area_per_panel_m2', "Size of one (m²)"),
        ('solar_panel', 'efficiency', "Efficiency (0.2 = 20%)"),
    ]),
    ("Forecast", [
        (None, 'location', "Town"),
        (None, 'source', "Source"),
    ]),
]
LABELS = {(section, key): label for _, rows in FIELDS for section, key, label in rows}

# View name -> [(CSV column, heading, number format)]
TABLES = {
    'Home energy': [
        ('Date', "Day", None), ('Production_kWh', "Solar kWh", "{:.1f}"),
        ('BatteryEnd_SOC', "Battery at end", "{:.0f}%"),
        ('ToGrid_kWh', "To grid kWh", "{:.1f}"), ('FromGrid_kWh', "From grid kWh", "{:.1f}"),
    ],
    'Solar': [
        ('Date', "Day", None), ('SolarRadiation_kWh_m2', "Sun kWh/m²", "{:.2f}"),
        ('PerPanelYield_kWh', "One panel kWh", "{:.2f}"), ('TotalYield_kWh', "All panels kWh", "{:.2f}"),
        ('ChargePercentage', "Battery charge", "{:.1f}%"),
    ],
    'History': [
        ('Date', "Day", None), ('FetchedAt', "Saved on", None),
        ('SolarRadiation_kWh_m2', "Sun kWh/m²", "{:.2f}"), ('TotalYield_kWh', "All panels kWh", "{:.2f}"),
        ('ChargePercentage', "Battery charge", "{:.1f}%"),
    ],
}


def parse_fields(texts: dict, config: dict) -> tuple[dict, dict]:
    """Turn the text in the form into (changed values, full checked config)."""
    values: dict = {}
    for (section, key), text in texts.items():
        text = text.strip()
        if section is None:
            if not text:
                raise ConfigError(f"Fill in: {LABELS[section, key]}")
            values[key] = text
            continue
        if key == 'start_soc' and not text:
            number = None
        else:
            try:
                number = float(text.replace(',', '.'))
            except ValueError:
                raise ConfigError(f"{LABELS[section, key]} must be a number") from None
            # Keep 10 as 10 and 10.0 as 10.0: the history treats a changed setting as new.
            if text.lstrip('-').isdecimal():
                number = int(text)
        values.setdefault(section, {})[key] = number

    full = copy.deepcopy(config)
    for key, value in values.items():
        if isinstance(value, dict):
            full[key].update(value)
        else:
            full[key] = value
    return values, validate_config(full)


def short_date(text) -> str:
    date = datetime.strptime(str(text), '%Y-%m-%d')
    return f"{date:%a} {date.day} {date:%b}"


class LastError(logging.Handler):
    """Remembers the last error, so the window can show it."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.message = ""

    def emit(self, record):
        message = record.getMessage()
        if message.startswith("No forecast data found") and self.message:
            return  # the message before it says why
        if message.startswith("Failed to fetch"):
            message = "Could not reach the website. Check your internet."
        self.message = message


class SolarWindow:
    def __init__(self, root: tk.Tk, config: dict):
        self.root = root
        self.config = config
        self.scale = root.winfo_fpixels('1i') / 96
        self.results: queue.Queue = queue.Queue()
        self.last_error = LastError()
        logging.getLogger('src').addHandler(self.last_error)
        self.home_rows: list[dict] = []
        self.solar_rows: list[dict] = []
        self.hovered = None
        self.theme = self._load_theme()

        root.title("Solar")
        width = min(self.px(1120), root.winfo_screenwidth() - 40)
        height = min(self.px(800), root.winfo_screenheight() - 100)
        root.geometry(f"{width}x{height}")
        root.minsize(min(self.px(860), width), min(self.px(640), height))

        self.inputs: dict = {}
        self.view = tk.StringVar(value='Home energy')
        self.status_text = tk.StringVar()
        self.status_is_error = False
        self._build()
        self._apply_theme()
        self._load_results()

    def px(self, value: float) -> int:
        return round(value * self.scale)

    # --- Layout ------------------------------------------------------------

    def _build(self):
        px = self.px
        self.side = ttk.Frame(self.root, style='Card.TFrame', padding=(px(20), px(14)))
        self.side.pack(side=tk.LEFT, fill=tk.Y)
        for title, rows in FIELDS:
            ttk.Label(self.side, text=title, style='CardTitle.TLabel').pack(anchor=tk.W, pady=(px(8), px(2)))
            for section, key, label in rows:
                self._add_field(section, key, label)
        ttk.Label(self.side, text="Level at start: leave empty for the lowest level.",
                  style='CardMuted.TLabel').pack(anchor=tk.W, pady=(px(8), 0))
        self.save_button = ttk.Button(self.side, text="Save and update", style='Main.TButton',
                                      command=lambda: self.update(save=True))
        self.save_button.pack(fill=tk.X, pady=(px(12), px(6)))
        self.try_button = ttk.Button(self.side, text="Try without saving", command=self.update)
        self.try_button.pack(fill=tk.X)

        main = ttk.Frame(self.root, padding=(px(28), px(18)))
        main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        top = ttk.Frame(main)
        top.pack(fill=tk.X)
        self.period = ttk.Label(top, style='Muted.TLabel')
        self.period.pack(side=tk.LEFT)
        self.theme_button = ttk.Button(top, command=self._switch_theme)
        self.theme_button.pack(side=tk.RIGHT)
        self.report_button = ttk.Button(top, text="Open report", command=self._open_report)
        self.report_button.pack(side=tk.RIGHT, padx=px(8))

        self.title = ttk.Label(main, style='Title.TLabel')
        self.title.pack(anchor=tk.W, pady=(px(4), 0))
        self.detail = ttk.Label(main)
        self.detail.pack(anchor=tk.W)

        numbers = ttk.Frame(main)
        numbers.pack(fill=tk.X, pady=px(12))
        self.numbers = []
        for column in range(3):
            numbers.columnconfigure(column, weight=1, uniform='numbers')
            name = ttk.Label(numbers, style='Muted.TLabel')
            name.grid(row=0, column=column, sticky=tk.W)
            value = ttk.Label(numbers, style='Number.TLabel')
            value.grid(row=1, column=column, sticky=tk.W)
            self.numbers.append((name, value))

        # Packed from the bottom first, so a small window shrinks the table and not this line.
        self.status = ttk.Label(main, textvariable=self.status_text, style='Muted.TLabel')
        self.status.pack(side=tk.BOTTOM, anchor=tk.W, pady=(px(8), 0))

        self.chart = tk.Canvas(main, height=px(230), highlightthickness=1)
        self.chart.pack(fill=tk.X)
        self.chart.bind('<Configure>', lambda e: self._draw_chart())
        self.chart.bind('<Motion>', self._hover)
        self.chart.bind('<Leave>', self._hover)

        tabs = ttk.Frame(main)
        tabs.pack(fill=tk.X, pady=(px(12), px(6)))
        for name in TABLES:
            ttk.Radiobutton(tabs, text=name, value=name, variable=self.view, style='Tab.Toolbutton',
                            command=self._fill_table).pack(side=tk.LEFT, padx=(0, px(6)))

        table = ttk.Frame(main)
        table.pack(fill=tk.BOTH, expand=True)
        self.table = ttk.Treeview(table, show='headings', height=5, selectmode='browse')
        scrollbar = ttk.Scrollbar(table, orient=tk.VERTICAL, command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.table.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _add_field(self, section, key, label):
        value = self.config[key] if section is None else self.config[section][key]
        variable = tk.StringVar(value="" if value is None else str(value))
        row = ttk.Frame(self.side, style='Card.TFrame')
        row.pack(fill=tk.X, pady=self.px(2))
        ttk.Label(row, text=label, style='Card.TLabel').pack(side=tk.LEFT, padx=(0, self.px(12)))
        if key == 'source':
            widget = ttk.Combobox(row, textvariable=variable, values=SOURCES, state='readonly', width=11)
        else:
            widget = ttk.Entry(row, textvariable=variable, width=13 if section is None else 8,
                               justify=tk.LEFT if section is None else tk.RIGHT)
            widget.bind('<Return>', lambda e: self.update(save=True))
        widget.pack(side=tk.RIGHT)
        self.inputs[section, key] = variable

    # --- Light and dark ----------------------------------------------------

    def _load_theme(self) -> str:
        try:
            theme = json.loads(THEME_FILE.read_text(encoding='utf-8'))['theme']
        except (OSError, ValueError, KeyError, TypeError):
            theme = 'dark'  # the window has always been dark
        return theme if theme in THEMES else 'dark'

    def _switch_theme(self):
        self.theme = 'light' if self.theme == 'dark' else 'dark'
        self._apply_theme()
        self._draw_chart()
        try:
            THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
            THEME_FILE.write_text(json.dumps({'theme': self.theme}), encoding='utf-8')
        except OSError:
            pass  # not remembering the theme is no reason to bother the user

    def _apply_theme(self):
        c, px, font = THEMES[self.theme], self.px, 'Segoe UI'
        self.theme_button.config(text="Light mode" if self.theme == 'dark' else "Dark mode")
        self.root.configure(bg=c['page'])
        self.chart.configure(bg=c['card'], highlightbackground=c['line'])

        s = ttk.Style(self.root)
        s.theme_use('clam')
        s.configure('.', background=c['page'], foreground=c['ink'], font=(font, 10), bordercolor=c['line'],
                    lightcolor=c['card'], darkcolor=c['card'], focuscolor=c['muted'])
        s.configure('Card.TFrame', background=c['card'])
        s.configure('Card.TLabel', background=c['card'])
        s.configure('CardTitle.TLabel', background=c['card'], font=(font, 10, 'bold'))
        s.configure('CardMuted.TLabel', background=c['card'], foreground=c['muted'], font=(font, 8))
        s.configure('Muted.TLabel', foreground=c['muted'])
        s.configure('Error.TLabel', foreground=c['error'])
        s.configure('Title.TLabel', font=(font, 20, 'bold'))
        s.configure('Number.TLabel', font=(font, 15, 'bold'))

        s.configure('TButton', background=c['card'], foreground=c['ink'], relief='flat', padding=(px(12), px(5)))
        s.map('TButton', background=[('active', c['line'])], foreground=[('disabled', c['muted'])])
        s.configure('Main.TButton', background=c['button'], foreground=c['button_ink'], font=(font, 10, 'bold'))
        s.map('Main.TButton', background=[('disabled', c['line']), ('active', c['muted'])],
              foreground=[('disabled', c['muted'])])
        s.configure('Tab.Toolbutton', background=c['page'], foreground=c['muted'], relief='flat',
                    padding=(px(10), px(4)))
        s.map('Tab.Toolbutton', background=[('selected', c['line']), ('active', c['line'])],
              foreground=[('selected', c['ink'])])

        for name in ('TEntry', 'TCombobox'):
            s.configure(name, fieldbackground=c['page'], foreground=c['ink'], insertcolor=c['ink'],
                        background=c['card'], arrowcolor=c['ink'], bordercolor=c['base'], padding=px(3))
            s.map(name, fieldbackground=[('readonly', c['page'])], foreground=[('readonly', c['ink'])],
                  bordercolor=[('focus', c['grid'])],
                  selectbackground=[('readonly', c['page']), ('!readonly', c['select'])],
                  selectforeground=[('readonly', c['ink']), ('!readonly', c['ink'])])
        for option, color in (('background', 'card'), ('foreground', 'ink'),
                              ('selectBackground', 'select'), ('selectForeground', 'ink')):
            self.root.option_add(f'*TCombobox*Listbox.{option}', c[color])

        s.configure('Treeview', background=c['card'], fieldbackground=c['card'], foreground=c['ink'],
                    rowheight=px(26))
        s.map('Treeview', background=[('selected', c['select'])], foreground=[('selected', c['ink'])])
        s.configure('Treeview.Heading', background=c['page'], foreground=c['muted'], relief='flat',
                    padding=px(4))
        s.map('Treeview.Heading', background=[('active', c['page'])])
        s.configure('TScrollbar', background=c['line'], troughcolor=c['page'], arrowcolor=c['muted'],
                    relief='flat')
        s.map('TScrollbar', background=[('disabled', c['page']), ('active', c['base'])])

    # --- Getting the forecast ----------------------------------------------

    def _say(self, text: str, error: bool = False):
        self.status_text.set(text)
        self.status.configure(style='Error.TLabel' if error else 'Muted.TLabel')

    def update(self, save: bool = False):
        """Get a new forecast with the numbers in the form."""
        if self.save_button.instate(['disabled']):
            return
        try:
            values, config = parse_fields({k: v.get() for k, v in self.inputs.items()}, self.config)
            if save:
                save_settings(CONFIG_FILE, values)
        except ConfigError as e:
            self._say(str(e), error=True)
            return
        except OSError as e:
            self._say(f"Could not save the settings: {e}", error=True)
            return

        self.save_button.state(['disabled'])
        self.try_button.state(['disabled'])
        self._say("Getting the forecast...")
        self.last_error.message = ""
        # The download runs beside the window. Only _wait touches the window.
        threading.Thread(target=self._work, args=(config,), daemon=True).start()
        self.root.after(100, self._wait, save)

    def _work(self, config):
        try:
            if solar_pipeline.run_pipeline(config):
                self.results.put("")
            else:
                self.results.put(self.last_error.message or "Could not get the forecast.")
        except PermissionError as e:
            self.results.put(f"Cannot write {e.filename}. Is it open in Excel? Close it and try again.")
        except Exception as e:
            logging.getLogger(__name__).exception("Update failed")
            self.results.put(f"Something went wrong: {e}")

    def _wait(self, saved: bool):
        try:
            error = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._wait, saved)
            return
        self.save_button.state(['!disabled'])
        self.try_button.state(['!disabled'])
        if error:
            self._say(error, error=True)
            return
        self._load_results()
        self._say(("Settings saved. " if saved else "") + f"Updated at {datetime.now():%H:%M}.")

    # --- Showing the results -----------------------------------------------

    @staticmethod
    def _read(path) -> list[dict]:
        try:
            return pd.read_csv(path).to_dict('records')
        except (OSError, ValueError):  # not there yet, or not readable
            return []

    def _load_results(self):
        folder = solar_pipeline.PROGNOSIS_DIR
        self.home_rows = self._read(folder / "home_energy.csv")
        self.solar_rows = self._read(folder / "battery_prognosis.csv")
        self.hovered = None
        self.report_button.state(['!disabled' if solar_pipeline.REPORT_FILE.exists() else 'disabled'])

        rows = self.home_rows or self.solar_rows
        self.period.config(text=f"{short_date(rows[0]['Date'])} to {short_date(rows[-1]['Date'])} · "
                                f"{rows[0]['Source']}" if rows else "Solar")
        if self.home_rows:
            total = summarize_home_energy(self.home_rows)
            title, detail = headline(total)
            numbers = [("Own power", f"{total['OwnPower_pct']:.0f}%"),
                       ("From grid", f"{total['FromGrid_kWh']:.1f} kWh"),
                       ("To grid", f"{total['ToGrid_kWh']:.1f} kWh")]
        elif self.solar_rows:
            solar = [r['TotalYield_kWh'] for r in self.solar_rows]
            title = f"{sum(solar):.0f} kWh of solar in {len(solar)} days"
            detail = "Fill in your home use to see if you can live without the grid."
            numbers = [("Average per day", f"{sum(solar) / len(solar):.1f} kWh"),
                       ("Best day", f"{max(solar):.1f} kWh"), ("Worst day", f"{min(solar):.1f} kWh")]
        else:
            title, detail, numbers = "No forecast yet", "Check your numbers, then update.", [("", "")] * 3
        self.title.config(text=title)
        self.detail.config(text=detail)
        for (name, value), (name_text, value_text) in zip(self.numbers, numbers):
            name.config(text=name_text)
            value.config(text=value_text)
        self._draw_chart()
        self._fill_table()

    def _fill_table(self):
        view = self.view.get()
        if view == 'History':
            rows = self._read(solar_pipeline.HISTORY_PROGNOSIS_DIR / "battery_prognosis.csv")
            rows.sort(key=lambda r: (str(r['Date']), str(r['FetchedAt'])), reverse=True)
        else:
            rows = self.home_rows if view == 'Home energy' else self.solar_rows

        columns = TABLES[view]
        self.table.delete(*self.table.get_children())
        self.table['columns'] = [name for name, _, _ in columns]
        for i, (name, heading, _) in enumerate(columns):
            side = tk.W if i == 0 else tk.E
            self.table.heading(name, text=heading, anchor=side)
            self.table.column(name, anchor=side, width=self.px(110), stretch=True)
        for row in rows:
            cells = []
            for name, _, form in columns:
                value = row.get(name)
                if value is None or pd.isna(value):
                    cells.append("")
                elif name == 'Date':
                    cells.append(short_date(value))
                else:
                    cells.append(form.format(value) if form else value)
            self.table.insert('', tk.END, values=cells)

    def _chart_data(self):
        if self.home_rows:
            return ("What powers your home each day (kWh)", self.home_rows,
                    [('solar', "Solar", 'SolarToHome_kWh'), ('battery', "Battery", 'BatteryDischarge_kWh'),
                     ('grid', "Grid", 'FromGrid_kWh')])
        return "Solar made each day (kWh)", self.solar_rows, [('solar', "Solar", 'TotalYield_kWh')]

    def _chart_area(self):
        """Left, right, top and bottom of the plot, in pixels."""
        px = self.px
        return px(48), self.chart.winfo_width() - px(16), px(62), self.chart.winfo_height() - px(44)

    def _draw_chart(self):
        chart, px, c = self.chart, self.px, THEMES[self.theme]
        chart.delete('all')
        title, rows, parts = self._chart_data()
        left, right, top, bottom = self._chart_area()
        if not rows or right <= left or bottom <= top:
            return
        small = ('Segoe UI', 9)
        chart.create_text(px(16), px(16), text=title, anchor=tk.W, fill=c['ink'], font=('Segoe UI', 10, 'bold'))
        if len(parts) > 1:
            x = px(16)
            for color, name, _ in parts:
                chart.create_rectangle(x, px(31), x + px(10), px(41), fill=c[color], width=0)
                label = chart.create_text(x + px(15), px(36), text=name, anchor=tk.W, fill=c['muted'], font=small)
                x = chart.bbox(label)[2] + px(14)

        highest = max(max(sum(r[col] for _, _, col in parts) for r in rows), 0.1)
        step = grid_step(highest)
        for i in range(1, int(highest / step + 1e-9) + 1):
            y = bottom - (bottom - top) * i * step / highest
            chart.create_line(left, y, right, y, fill=c['line'])
            chart.create_text(left - px(8), y, text=f"{i * step:g}", anchor=tk.E, fill=c['muted'], font=small)

        slot = (right - left) / len(rows)
        half = min(px(24), slot * 0.62) / 2
        for i, row in enumerate(rows):
            middle = left + slot * (i + 0.5)
            if i == self.hovered:
                chart.create_rectangle(middle - slot / 2, top, middle + slot / 2, bottom, fill=c['line'], width=0)
            y = bottom
            for color, _, col in parts:
                height = (bottom - top) * row[col] / highest
                if height >= 1:
                    gap = px(2) if y < bottom and height > px(3) else 0
                    chart.create_rectangle(middle - half, y - height, middle + half, y - gap, fill=c[color], width=0)
                    y -= height
            date = datetime.strptime(row['Date'], '%Y-%m-%d')
            chart.create_text(middle, bottom + px(6), text=f"{date:%a}"[:2] + f"\n{date.day}", anchor=tk.N,
                              justify=tk.CENTER, fill=c['muted'], font=small)
        chart.create_line(left, bottom, right, bottom, fill=c['base'])
        if self.hovered is not None:
            row = rows[self.hovered]
            text = f"{short_date(row['Date'])}   " + "   ".join(f"{name} {row[col]:.1f}" for _, name, col in parts)
            chart.create_text(right, px(36), text=text, anchor=tk.E, fill=c['ink'], font=small)

    def _hover(self, event):
        rows = self._chart_data()[1]
        left, right, top, bottom = self._chart_area()
        inside = rows and left <= event.x < right and top <= event.y <= bottom and event.type != tk.EventType.Leave
        hovered = int((event.x - left) / (right - left) * len(rows)) if inside else None
        if hovered != self.hovered:
            self.hovered = hovered
            self._draw_chart()

    def _open_report(self):
        webbrowser.open(solar_pipeline.REPORT_FILE.as_uri())


def launch_gui(config: dict):
    """Open the window and get a fresh forecast."""
    if sys.platform == 'win32':
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-resolution screens
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    window = SolarWindow(root, config)
    root.after(200, window.update)
    root.mainloop()
