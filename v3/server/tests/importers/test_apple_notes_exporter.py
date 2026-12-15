"""The Apple Notes export script (``clients/apple-notes/apple-notes-export.js``).

It runs on a Mac under JavaScript for Automation, so these tests run it
under Node with a stand-in for Notes' scripting objects and the ObjC bridge
(the way the golden fixture ``import-apple-notes`` was made): the stand-in
writes real files, and fails the folder or file a test names, as
Foundation does by returning ``false``. They hold what the rc16 review
found (#906, #927): a failed write is no "Exported", and an earlier export
in the folder is refused instead of mixed into the new one.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "clients" / "apple-notes" / "apple-notes-export.js"
PNG = "iVBORw0KGgo="

#: Runs the script with a stand-in for JXA. argv: script, output folder, the
#: path part whose folder or file fails ("" for none). Prints the result as
#: JSON: {"ok": message} or {"error": message}.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const [script, out, failOn] = process.argv.slice(1);
const fails = (p) => failOn !== '' && String(p).includes(failOn);
const wrap = (v) => ({
  v,
  writeToFileAtomicallyEncodingError(p) {
    if (fails(p.v)) return false;
    fs.writeFileSync(p.v, v);
    return true;
  },
});
const $ = (v) => wrap(v);
$.NSUTF8StringEncoding = 4;
$.NSDataBase64DecodingIgnoreUnknownCharacters = 1;
$.NSFileManager = {
  defaultManager: {
    createDirectoryAtPathWithIntermediateDirectoriesAttributesError(p) {
      if (fails(p.v)) return false;
      fs.mkdirSync(p.v, { recursive: true });
      return true;
    },
    contentsOfDirectoryAtPathError(p) {
      try { return fs.readdirSync(p.v); } catch (e) { return undefined; }
    },
  },
};
$.NSData = {
  alloc: {
    initWithBase64EncodedStringOptions(d) {
      return {
        writeToFileAtomically(p) {
          if (fails(p.v)) return false;
          fs.writeFileSync(p.v, Buffer.from(d.v, 'base64'));
          return true;
        },
      };
    },
  },
};
const account = { name: () => 'iCloud', container: () => { throw new Error('top'); } };
const folder = { name: () => 'Work', container: () => account };
const when = new Date('2026-12-01T10:00:00Z');
const notes = {
  'x-coredata://A/ICNote/p1': {
    name: () => 'Plan', body: () => '<div>Plan <img src="data:image/png;base64,PNGDATA"></div>',
  },
  'x-coredata://A/ICNote/p2': { name: () => 'Ideas', body: () => '<div>Ideas</div>' },
};
const Notes = {
  notes: {
    id: () => Object.keys(notes),
    byId: (id) => Object.assign({
      container: () => folder, creationDate: () => when, modificationDate: () => when,
      passwordProtected: () => false, shared: () => false, attachments: () => [],
    }, notes[id]),
  },
};
Object.assign(globalThis, {
  $, Application: () => Notes, ObjC: { import() {}, unwrap: (x) => x },
});
vm.runInThisContext(fs.readFileSync(script, 'utf8'));
try {
  console.log(JSON.stringify({ ok: run([out]) }));
} catch (e) {
  console.log(JSON.stringify({ error: e.message }));
}
""".replace("PNGDATA", PNG)


def _export(out: Path, fail_on: str = "") -> dict[str, str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs node")
    done = subprocess.run(
        [node, "-e", HARNESS, str(SCRIPT), str(out), fail_on],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    result: dict[str, str] = json.loads(done.stdout)
    return result


def test_an_export_writes_every_note_and_picture(tmp_path: Path) -> None:
    out = tmp_path / "apple-notes-export"
    assert _export(out) == {"ok": f"Exported 2 notes (0 locked, left out) and 1 pictures to {out}"}
    assert len(list((out / "notes" / "iCloud" / "Work").glob("*.json"))) == 2
    assert (out / "attachments" / "p1" / "image-1.png").is_file()
    assert json.loads((out / "palaia-apple-notes.json").read_text())["notes"] == 2


@pytest.mark.parametrize(
    ("fail_on", "what"),
    [
        ("/notes/iCloud/Work/Ideas", "write"),
        ("/notes/iCloud/Work", "create the folder"),
        ("image-1.png", "write the picture"),
        ("palaia-apple-notes.json", "write"),
    ],
)
def test_a_failed_write_stops_the_export_with_the_command_to_run(
    tmp_path: Path, fail_on: str, what: str
) -> None:
    out = tmp_path / "apple-notes-export"
    result = _export(out, fail_on)
    assert "ok" not in result
    error = result["error"]
    assert error.startswith(f"Could not {what} {out}")
    assert fail_on in error.split(":")[0]
    assert f"osascript -l JavaScript apple-notes-export.js '{out}-" in error


def test_an_earlier_export_in_the_folder_is_refused(tmp_path: Path) -> None:
    """Notes renamed or deleted since the earlier export would stay beside
    the new ones, and the importer could take the older copy (#906)."""
    out = tmp_path / "apple-notes-export"
    assert "ok" in _export(out)
    before = sorted(p.relative_to(out) for p in out.rglob("*"))
    error = _export(out)["error"]
    assert error.startswith(f"{out} is not empty")
    assert f"osascript -l JavaScript apple-notes-export.js '{out}-" in error
    assert sorted(p.relative_to(out) for p in out.rglob("*")) == before
