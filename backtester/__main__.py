import argparse
import logging
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO, format="%(message)s")
for noisy in ("urllib3",):
    logging.getLogger(noisy).setLevel(logging.WARNING)

from backtester import data, study  # noqa: E402

ap = argparse.ArgumentParser(prog="python -m backtester")
ap.add_argument("command", choices=["fetch", "study", "crosscheck", "study2"])
ap.add_argument("--final", action="store_true", help="also run the one-time daily holdout")
ap.add_argument("--refresh", action="store_true", help="fetch: re-download cached history")
args = ap.parse_args()

if args.command == "fetch":
    data.fetch_all(refresh=args.refresh)
    data.fetch_extra(refresh=args.refresh)
elif args.command == "study":
    study.study(final=args.final)
elif args.command == "study2":
    from backtester import study2
    study2.study2(final=args.final)
else:
    study.crosscheck()
