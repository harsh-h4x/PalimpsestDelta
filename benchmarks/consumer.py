"""Run a bounded synthetic CLI wall-clock measurement; not a throughput SLA."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=1000, choices=(1000, 10000))
    parser.add_argument("--repeats", type=int, choices=(3, 5), default=3)
    opts = parser.parse_args()
    cli = shutil.which("palimpsestdelta")
    if not cli:
        parser.error("Install palimpsestdelta before running this benchmark")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        before = [{"id": f"record-{i}", "value": i, "status": "open"} for i in range(opts.records)]
        after = [dict(record) for record in before[1:]]
        after[0]["status"] = "closed"
        after.append({"id": "added", "value": 0, "status": "open"})
        paths = [root / name for name in ("before.json", "after.json")]
        for path, data in zip(paths, (before, after)):
            path.write_text(json.dumps(data), encoding="utf-8")
        times = []
        for _ in range(opts.repeats):
            start = time.perf_counter()
            process = subprocess.run([cli, *map(str, paths)], cwd=root, capture_output=True, text=True, check=True)
            times.append(time.perf_counter() - start)
            expected = {"added": 1, "removed": 1, "changed": 1, "unchanged": opts.records - 2}
            if json.loads(process.stdout)["counts"] != expected:
                raise RuntimeError("unexpected comparison")
        print(json.dumps({"records_per_input": opts.records, "repeats": opts.repeats, "wall_seconds": times, "median_wall_seconds": statistics.median(times), "includes_process_startup": True}))

if __name__ == "__main__":
    main()
