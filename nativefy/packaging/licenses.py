"""Print the licenses of the Rust crates in the program, for the package.

python3 packaging/licenses.py > THIRD-PARTY.txt
It fails if a crate has no license text.
"""

import json
import re
import subprocess
from pathlib import Path

TARGET = "x86_64-unknown-linux-gnu"
FILES = re.compile(r"(licen[sc]e|copying|copyright|notice|unlicense)", re.IGNORECASE)


def run(*command):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout


def main():
    data = json.loads(run("cargo", "metadata", "--locked", "--format-version=1"))
    packages = {(p["name"], p["version"]): p for p in data["packages"]}
    # The tree knows the enabled features. Build scripts and tests are not in the program.
    tree = run("cargo", "tree", "--locked", "-p", "nativefy-gui", "-e", "normal", "--target", TARGET,
               "--prefix", "none", "-f", "{p}")
    used = sorted({(name, version[1:]) for name, version, *_ in map(str.split, tree.splitlines())})
    folder = {name: Path(packages[name, version]["manifest_path"]).parent for name, version in used}
    print("Nativefy contains these Rust crates. Their license texts follow the list.")
    print("The source of each one is at https://crates.io/crates/NAME/VERSION.")
    print("None was changed, except harper-brill. Nativefy replaces it with a stand-in")
    print("without its trained models. The source of the stand-in is in the Nativefy repository.\n")
    texts = {}
    for name, version in used:
        if name.startswith("nativefy-"):
            continue
        print(f"{name} {version}: {packages[name, version]['license']}")
        # These crates leave out the license file of their repository.
        home = folder["iced"] if name.startswith("iced_") else folder["harper-brill" if name == "harper-core" else name]
        files = [f for f in sorted(home.iterdir()) if f.is_file() and FILES.search(f.name) and f.suffix != ".rs"]
        assert files, f"{name} has no license text"
        for file in files:
            texts.setdefault(file.read_text(errors="replace").strip(), []).append(name)
    print("\nharper-core and harper-brill: Copyright 2024 Automattic Inc.")
    for text, names in texts.items():
        print(f"\n{'=' * 78}\n{', '.join(dict.fromkeys(names))}\n{'=' * 78}\n\n{text}")


if __name__ == "__main__":
    main()
