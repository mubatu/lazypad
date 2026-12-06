"""Run with: python -m lazypad [--no-open]"""

import argparse
import asyncio
import logging
import sys

from . import config, server


def main() -> int:
    parser = argparse.ArgumentParser(prog="lazypad", description="Control your Mac from your phone.")
    parser.add_argument("--no-open", action="store_true", help="don't open the QR page on start")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    config.HOME.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(config.LOG_FILE)]
    if sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )
    return asyncio.run(server.run(open_page=not args.no_open))


if __name__ == "__main__":
    sys.exit(main())
