"""First use of the Ascend C knowledge base on a fresh server."""
import json
import sqlite3
from pathlib import Path

from scripts import query_kb
from workflow.controlled.knowledge import lookup, pin_index


def test_snapshot_installs_offline_and_resolves_sources(tmp_path, monkeypatch):
    repo = tmp_path / "server copy"
    root = repo / "knowledge/ascendc_8.3rc1"
    db = root / "index/kb.sqlite"
    db.parent.mkdir(parents=True)
    package = root / "snapshot.zip"
    package.symlink_to(query_kb.SNAPSHOT)
    manifest = query_kb.SNAPSHOT.parent / "index/snapshot.json"
    monkeypatch.setattr(query_kb, "DEFAULT_DB", db)
    monkeypatch.setattr(query_kb, "SNAPSHOT", package)
    monkeypatch.setattr(query_kb, "REPO_ROOT", repo)
    monkeypatch.setenv("ASCEND_TOOLKIT_HOME", str(tmp_path / "toolkit"))

    assert not pin_index(tmp_path / "custom.sqlite")["exists"]
    assert not db.exists()
    index = pin_index(db)
    assert index["version"] == json.loads(manifest.read_text())["cann_version"]
    assert (db.parent / "manifest.json").read_bytes() == manifest.read_bytes()
    symbol = query_kb.query_symbol(db, "DataCopyPad")["results"][0]
    assert symbol["name"] == "DataCopyPad"
    assert Path(symbol["abs_path"]).is_relative_to(tmp_path / "toolkit")
    sample = query_kb.query_example(db, "MatmulCustomMultiCore")["results"][0]
    assert Path(sample["abs_path"]).is_file()
    doc = query_kb.query_search(db, "Matmul", kind="docs", tier="official_doc")["docs"][0]
    assert Path(doc["abs_path"]).is_file()
    # The general CLI still serves source examples. Controlled only sees the SDK interface.
    assert not lookup(index, "example", "MatmulCustomMultiCore")["results"]
    overloads = lookup(index, "symbol", "AscendC::Abs")["results"]
    assert overloads and all(d["name"] == "Abs" and "basic_api/interface/" in d["header_path"]
                             and "abs_path" not in d for d in overloads)


def test_existing_local_index_takes_precedence(tmp_path, monkeypatch):
    db = tmp_path / "kb.sqlite"
    monkeypatch.setattr(query_kb, "DEFAULT_DB", db)
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE meta(key, value)")
        con.execute("INSERT INTO meta VALUES('cann_version', 'local-build')")
    assert pin_index(db)["version"] == "local-build"
