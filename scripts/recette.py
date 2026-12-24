"""Run offline acceptance and emit only scenario status and aggregate timing."""

import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    matrix = (root / "docs/recette.md").read_text()
    rows = dict(re.findall(r"^\| (T\d\d) \| ([^|]+) \|", matrix, re.MULTILINE))
    with TemporaryDirectory() as temp:
        report = Path(temp) / "report.xml"
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-o",
                "junit_family=legacy",
                f"--junitxml={report}",
            ],
            check=False,
            cwd=root,
            capture_output=True,
        )
        if not report.is_file():
            print("Rapport indisponible")
            return 1
        xml = ET.parse(report)
    states: dict[str, list[bool]] = {}
    for case in xml.iter("testcase"):
        name = case.attrib["name"].split("[")[0]
        states.setdefault(name, []).append(
            not any(
                case.find(tag) is not None for tag in ("error", "failure", "skipped")
            )
        )
    success = run.returncode == 0
    for i in range(1, 19):
        code = f"T{i:02}"
        tests = re.findall(r"`(test_\w+)`", rows.get(code, ""))
        passed = bool(tests) and all(all(states.get(name, [False])) for name in tests)
        print(code, "simulation réussie" if passed else "à vérifier")
        success &= passed
    for prop in xml.findall(".//property[@name='p95_ms']"):
        print(f"p95 local {float(prop.attrib['value']):.3f} ms")
    print("Suite réussie" if success else "Contrôler la suite pytest")
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
