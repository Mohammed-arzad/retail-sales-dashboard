"""Import the retail CSV into PostgreSQL.

    python -m backend.scripts.import_dataset data/data.csv            # first import
    python -m backend.scripts.import_dataset data/data.csv --reset    # replace previously imported data
    python -m backend.scripts.import_dataset data/data.csv --demo-payments   # also generate DEMO payment rows
"""
import argparse
import logging

from ..database import Base, SessionLocal, engine
from ..services import import_service, user_service


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv_path")
    ap.add_argument("--reset", action="store_true", help="delete previously imported rows first")
    ap.add_argument("--demo-payments", action="store_true",
                    help="generate random payment methods (the CSV contains none) - for demos only")
    ap.add_argument("--limit", type=int, help="import only the first N CSV rows (quick tests)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user_service.ensure_roles(db)
        result = import_service.import_csv(db, args.csv_path, reset=args.reset, simulate_payments=args.demo_payments,
                                           limit=args.limit)
    print("Imported:", result)


if __name__ == "__main__":
    main()
