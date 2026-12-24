#!/usr/bin/env python3
"""
Solar Pipeline - CLI Version
Solar forecast, battery prognosis and home energy balance.
"""

import argparse
import sys
import webbrowser

from src.config import SOURCES, ConfigError, load_config, validate_config
from src.solar_pipeline import REPORT_FILE, run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Solar forecast and home energy balance")
    parser.add_argument('--soc', type=float, metavar='PERCENT',
                        help="battery level at the start of the first day, for example --soc 65")
    parser.add_argument('--source', choices=SOURCES,
                        help="forecast source for this run only")
    parser.add_argument('--open', action='store_true',
                        help="open the report in your browser when done")
    args = parser.parse_args()

    try:
        config = load_config()
        if args.source:
            config['source'] = args.source
        if args.soc is not None:
            config['battery']['start_soc'] = args.soc
        validate_config(config)
        success = run_pipeline(config)
    except ConfigError as e:
        print(f"Problem in your settings: {e}", file=sys.stderr)
        return 1
    except PermissionError as e:
        print(f"Cannot write {e.filename}. Is it open in Excel? Close it and try again.",
              file=sys.stderr)
        return 1

    if success and args.open:
        webbrowser.open(REPORT_FILE.as_uri())
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
