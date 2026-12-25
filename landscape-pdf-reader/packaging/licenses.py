"""Print the licenses of the Rust crates in the program, for the package.

python3 packaging/licenses.py [target] > THIRD-PARTY.txt
"""

import json
import re
import subprocess
import sys
from pathlib import Path

TARGET = sys.argv[1] if len(sys.argv) > 1 else "x86_64-unknown-linux-gnu"
FILES = re.compile(r"(licen[sc]e|copying|copyright|notice|unlicense)", re.IGNORECASE)


def main():
    command = ["cargo", "metadata", "--locked", "--format-version=1", "--filter-platform", TARGET]
    data = json.loads(subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout)
    packages = {package["id"]: package for package in data["packages"]}
    nodes = {node["id"]: node for node in data["resolve"]["nodes"]}
    # Build scripts and tests are not in the program.
    used, waiting = set(), list(data["workspace_members"])
    while waiting:
        current = waiting.pop()
        if current in used:
            continue
        used.add(current)
        waiting += [dependency["pkg"] for dependency in nodes[current]["deps"]
                    if any(kind["kind"] is None for kind in dependency["dep_kinds"])]
    texts = {}
    for package in sorted((packages[i] for i in used), key=lambda p: (p["name"], p["version"])):
        if not package["source"]:
            continue
        print(f"{package['name']} {package['version']}: {package['license'] or 'see its text'}")
        folder = Path(package["manifest_path"]).parent
        for file in sorted(folder.iterdir()):
            if file.is_file() and FILES.search(file.name) and file.suffix not in (".rs", ".py"):
                text = file.read_text(errors="replace").strip()
                texts.setdefault(text, []).append(package["name"])
    for text, names in texts.items():
        print(f"\n{'=' * 78}\n{', '.join(dict.fromkeys(names))}\n{'=' * 78}\n\n{text}")


if __name__ == "__main__":
    main()
