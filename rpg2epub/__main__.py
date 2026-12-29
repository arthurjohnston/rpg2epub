"""python3 -m rpg2epub BOOK.pdf [FOLDER ...] -o OUTPUT_FOLDER"""
import argparse
import collections
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

from .convert import convert
from .games import GAMES
from .kinds import KINDS


def main():
    ap = argparse.ArgumentParser(prog="rpg2epub", description="Convert roleplaying PDFs to EPUB for e-readers.")
    ap.add_argument("inputs", nargs="+", help="PDF files or folders")
    ap.add_argument("-o", "--output", default="epubs", help="output folder (default: epubs)")
    ap.add_argument("--type", choices=KINDS, help="treat every input as this type (default: work it out per file)")
    ap.add_argument("--game", choices=[g.name for g in GAMES] + ["generic"], help="use this game's rules (default: work it out)")
    ap.add_argument("--color", action="store_true", help="keep images in color (default: grayscale)")
    ap.add_argument("-j", "--jobs", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)),
                    help="how many books to convert at once (default: %(default)s)")
    args = ap.parse_args()
    files = []
    for item in args.inputs:
        if os.path.isdir(item):
            for root, _, names in os.walk(item):
                files += [os.path.join(root, n) for n in names if n.lower().endswith(".pdf")]
        elif os.path.isfile(item):
            files.append(item)
        else:
            ap.error(f"no such file or folder: {item}")
    if not files:
        ap.error("no PDF files found in: " + ", ".join(args.inputs))
    os.makedirs(args.output, exist_ok=True)
    files.sort(key=os.path.getsize, reverse=True)
    counts = collections.Counter()
    with ProcessPoolExecutor(max(1, min(args.jobs, len(files))), max_tasks_per_child=1) as pool:
        jobs = {pool.submit(convert, (f, args.output, args.color, args.type, args.game)): f for f in files}
        for job in as_completed(jobs):
            try:
                state, path, message = job.result()
            except Exception as exc:        # the worker itself died
                state, path, message = "failed", jobs[job], repr(exc)
            counts[state] += 1
            print(f"[{state}] {os.path.basename(path)}: {message}", flush=True)
    print(", ".join(f"{v} {k}" for k, v in counts.items()) + f". Output folder: {os.path.abspath(args.output)}")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
