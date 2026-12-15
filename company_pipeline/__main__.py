"""Local scrape diagnostics or a sequential run of the same DAG functions."""
import argparse
from datetime import datetime, timezone
import json
import logging
from .config import Settings
from .scraper import scrape, read_json
from .tasks import scrape_task, save_raw_task, clean_task, save_cleaned_task


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("scrape", "run"))
    parser.add_argument("--run-id", default="local-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.command == "scrape":
        manifest = scrape(Settings.from_env(), args.run_id)
        print(json.dumps(read_json(manifest["path"])["report"], indent=2))
        return 0 if manifest["count"] else 2
    manifest = scrape_task(args.run_id)
    result = save_cleaned_task(clean_task(save_raw_task(manifest)))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
