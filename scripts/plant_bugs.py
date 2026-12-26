"""Put a bug into a copy of the code, see if a test notices, and go on to the next one.

    uv run python scripts/plant_bugs.py                   # every bug, which takes ten minutes
    uv run python scripts/plant_bugs.py fuel.py web/      # only in files with this in their name

The bugs are in tests/planted_bugs.py. One that gets past the tests is a test that is missing.
"""

import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory

ROOT = Path(__file__).parent.parent
sys.path.append(str(ROOT))

from tests.planted_bugs import BUGS  # noqa: E402

AT_ONCE = 3
# The tests that should notice. If they don't, all the others get a try.
FIRST = {
    "planner/optimizer.py": ["test_optimizer", "test_fuel"],
    "planner/fuel.py": ["test_fuel", "test_trip"],
    "planner/reasons.py": ["test_fuel"],
    "planner/stations.py": ["test_fuel", "test_trip"],
    "planner/routing.py": ["test_routing"],
    "planner/clients.py": ["test_clients", "test_routing"],
    "planner/places.py": ["test_places"],
    "planner/names.py": ["test_places"],
    "planner/geometry.py": ["test_geometry"],
    "planner/regions.py": ["test_regions", "test_routing"],
    "planner/management": ["test_trip", "test_station_positions"],
    "planner/trip.py": ["test_trip"],
    "planner/inputs.py": ["test_api"],
    "planner/api": ["test_api"],
    "planner/web": ["test_pages"],
    "planner/templates": ["test_pages"],
    "config/middleware.py": ["test_api"],
    "config/settings.py": ["test_trip", "test_pages"],
}


def copy_the_code(to: Path) -> Path:
    """What is in Git, with the changes that are not committed yet."""
    listed = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    for name in subprocess.run(listed, cwd=ROOT, capture_output=True, text=True).stdout.split("\n"):  # noqa: S603
        if name and (ROOT / name).is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, to / name)
    return to


def failing_test(copy: Path, *tests: str, processes: int = 0) -> str | None:
    """The first test that fails, or None if all of them pass."""
    command = [sys.executable, "-m", "pytest", "-x", "-q", "--no-header", "--tb=no"]
    command += ["-p", "no:cacheprovider", "--hypothesis-profile=quick", "-n", str(processes)]
    command += [f"tests/{test}.py" for test in tests]
    done = subprocess.run(command, cwd=copy, capture_output=True, encoding="utf-8")  # noqa: S603
    if done.returncode == 0:
        return None
    lines = done.stdout.splitlines() or ["nothing would start"]
    failed = [line for line in lines if line.startswith(("FAILED", "ERROR"))] or lines[-1:]
    return failed[0].split(" - ")[0].partition("::")[2] or failed[0]


def main() -> int:
    wanted = sys.argv[1:] or [""]
    bugs = [
        (file, what, *change)
        for file, changes in BUGS.items()
        for what, change in changes.items()
        if any(part in file for part in wanted)
    ]
    missed = []
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        copies: Queue[Path] = Queue()
        for number in range(AT_ONCE):
            copies.put(copy_the_code(Path(folder, str(number))))

        def plant(bug):
            file, what, right, wrong = bug
            copy = copies.get()
            path = copy / file
            code = path.read_text(encoding="utf-8")
            path.write_text(code.replace(right, wrong), encoding="utf-8", newline="\n")
            try:
                first = next(tests for part, tests in FIRST.items() if file.startswith(part))
                return file, what, failing_test(copy, *first) or failing_test(copy)
            finally:
                path.write_text(code, encoding="utf-8", newline="\n")
                copies.put(copy)

        if failing := failing_test(copies.queue[0], processes=AT_ONCE):
            print(f"The tests have to pass without a bug first, and {failing} fails.")
            return 1
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for file, what, caught_by in pool.map(plant, bugs):
                print(f"{'caught' if caught_by else 'MISSED'}  {file}: {what}", flush=True)
                if caught_by:
                    print(f"        by {caught_by}", flush=True)
                else:
                    missed.append(what)
    print(f"The tests caught {len(bugs) - len(missed)} of {len(bugs)} bugs.")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
