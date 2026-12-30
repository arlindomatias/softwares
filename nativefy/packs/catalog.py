"""Writes catalog.toml for a folder of built packs.

  python3 packs/catalog.py OUT_DIR SERIAL APP_VERSION DATE

OUT_DIR holds ID.txt for each packs/ID/pack.toml. Each is renamed to
ID-VERSION.txt. SERIAL must be higher than that of the last catalog.
"""

import hashlib
import json
import sys
import tomllib
from pathlib import Path

out, serial, app, date = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
notes = f"https://github.com/arlindomatias/softwares/releases/tag/nativefy-v{app}"
text = f'schema = 1\nserial = {serial}\npublished = "{date}"\n\n'
text += f'[app]\nversion = "{app}"\nnotes = "{notes}"\n'
for path in sorted(Path(__file__).parent.glob("*/pack.toml")):
    pack = tomllib.loads(path.read_text(encoding="utf8"))
    file = f"{pack['id']}-{pack['version']}.txt"
    (out / f"{pack['id']}.txt").rename(out / file)
    data = (out / file).read_bytes()
    pack |= {"file": file, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    text += "\n[[packs]]\n"
    # A JSON string or number is also valid TOML.
    text += "".join(f"{key} = {json.dumps(value)}\n" for key, value in pack.items())
(out / "catalog.toml").write_text(text, encoding="utf8")
