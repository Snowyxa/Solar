#!/usr/bin/env python3
"""
Solar Pipeline - GUI version
Solar forecast, battery prognosis and home energy balance.
"""

import argparse
import sys

from src.config import SOURCES, ConfigError, load_config, validate_config
from src.solar_pipeline import run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Solar forecast and home energy balance")
    parser.add_argument('--no-gui', action='store_true',
                        help="run and exit, without the window. Useful for daily automation")
    parser.add_argument('--soc', type=float, metavar='PERCENT',
                        help="battery level at the start of the first day, for example --soc 65")
    parser.add_argument('--source', choices=SOURCES,
                        help="forecast source for this run only")
    args = parser.parse_args()

    try:
        config = load_config()
        if args.source:
            config['source'] = args.source
        if args.soc is not None:
            config['battery']['start_soc'] = args.soc
        validate_config(config)
        if args.no_gui:
            return 0 if run_pipeline(config) else 1
    except ConfigError as e:
        print(f"Problem in your settings: {e}", file=sys.stderr)
        return 1
    except PermissionError as e:
        print(f"Cannot write {e.filename}. Is it open in Excel? Close it and try again.",
              file=sys.stderr)
        return 1

    from gui.viewer import launch_gui
    launch_gui(config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
