import argparse
import logging
import os
import time
from pathlib import Path

from db import get_connection, init_db

API_DIR = Path(__file__).resolve().parent
REPO_ROOT = API_DIR.parent

# Same locations the notebook uses in CELL 2, overridable from the command line
DEFAULT_RECEIPTS = REPO_ROOT / "receipts_ml" / "Receipt Scanner" / "Receipts (General)" / "Recibos"
DEFAULT_MODEL = REPO_ROOT / "receipts_ml" / "modelo_recibos_lilt_v1"
EXTENSIONS = (".jpg", ".jpeg", ".png", ".pdf")

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("batch")


def parse_args():
    p = argparse.ArgumentParser(description="Run the receipt scanner over a folder and store the results.")
    p.add_argument("--receipts-dir", type=Path, default=DEFAULT_RECEIPTS)
    p.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    p.add_argument("--limit", type=int, default=None, help="only process the first N receipts")
    p.add_argument("--resume", type=int, default=None, help="run id to continue after an interruption")
    return p.parse_args()


def main():
    args = parse_args()

    # scanner.py reads MODEL_DIR when it loads, so it has to be set before the import
    os.environ["MODEL_DIR"] = str(args.model_dir)
    from scanner import scan_receipt

    files = sorted(f for f in args.receipts_dir.iterdir() if f.suffix.lower() in EXTENSIONS)
    if args.limit:
        # Evenly spaced across the folder, same idea as MUESTRA in CELL 13
        step = max(1, len(files) // args.limit)
        files = files[::step][: args.limit]

    init_db()
    conn = get_connection()
    try:
        if args.resume:
            run_id = args.resume
            done = {r["file_name"] for r in conn.execute(
                "SELECT file_name FROM receipt_results WHERE run_id = ?", (run_id,))}
            log.info(f"Resuming run {run_id}: {len(done)} receipts already stored")
        else:
            cur = conn.execute(
                "INSERT INTO batch_runs (model_dir, receipts_dir) VALUES (?, ?)",
                (str(args.model_dir), str(args.receipts_dir)),
            )
            conn.commit()
            run_id = cur.lastrowid
            done = set()
            log.info(f"Started run {run_id}: {len(files)} receipts")

        pending = [f for f in files if f.name not in done]
        t0 = time.time()

        for n, path in enumerate(pending, 1):
            receipt_type = path.name.split()[0].lower()
            t = time.time()
            status, total, complete, error = "ok", 0, 0, None

            # One bad file must not stop the run: record the failure and move on
            try:
                items = scan_receipt(str(path))
                if not items:
                    status = "empty"
                else:
                    total = len(items)
                    complete = sum(1 for i in items if i["desc"] and i["price"])
            except Exception as e:
                status, error = "error", str(e)[:300]

            conn.execute(
                """
                INSERT INTO receipt_results
                    (run_id, file_name, receipt_type, status, lines_total, lines_complete, seconds, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, path.name, receipt_type, status, total, complete, round(time.time() - t, 2), error),
            )
            # Commit per receipt so an interruption loses nothing already processed
            conn.commit()

            if n % 10 == 0 or n == len(pending):
                log.info(f"{n}/{len(pending)}  ({time.time() - t0:.0f}s)")

        conn.execute("UPDATE batch_runs SET finished_at = datetime('now') WHERE id = ?", (run_id,))
        conn.commit()

        # Summary comes from the database, not from counters kept in memory
        row = conn.execute(
            """
            SELECT
                COUNT(*)                                   AS receipts,
                SUM(status = 'error')                      AS errors,
                SUM(lines_total > 0)                       AS with_lines,
                SUM(lines_complete > 0)                    AS usable,
                ROUND(100.0 * SUM(lines_complete > 0) / COUNT(*), 0) AS usable_pct
            FROM receipt_results
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        log.info(
            f"Run {run_id} finished: {row['receipts']} receipts, {row['with_lines']} with lines, "
            f"{row['usable']} usable ({row['usable_pct']:.0f}%), {row['errors']} errors"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()