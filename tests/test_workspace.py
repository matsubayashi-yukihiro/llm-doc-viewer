"""File editing via the App Server protocol, never with real library data."""

import os
import queue
import shutil
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from folio import llm, workspace
from folio import storage as st
from folio.app import app

REQUEST = dict(q="直接修正して", origin={"type": "doc"}, mode="live", scope="search")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "HOME", tmp_path / "data")
    monkeypatch.delenv("FOLIO_WORKSPACE_ROOTS", raising=False)
    stub = tmp_path / "codex"
    shutil.copyfile(Path(__file__).with_name("codex_stub.py"), stub)
    stub.chmod(0o700)
    monkeypatch.setenv("FOLIO_PROVIDER", "codex")
    monkeypatch.setenv("FOLIO_CODEX_BIN", str(stub))
    monkeypatch.setenv("STUB_LOG", str(tmp_path / "calls"))
    monkeypatch.setenv("STUB_MODE", "edit")
    with TestClient(app, headers={"X-Folio": "1"}) as c:
        yield c


def sync_doc(c, folder):
    folder.mkdir(parents=True)
    path = folder / "reading.md"
    path.write_text("# file-preview\n")
    url = "/api/library/directories"
    c.post(url, json={"path": str(folder), "mode": "manual"}).raise_for_status()
    end = time.monotonic() + 20
    while c.get(url).json()["tasks"][0]["state"] != "idle":
        assert time.monotonic() < end
        time.sleep(0.03)
    return path, c.get("/api/library").json()["docs"][0]["id"]


def preview(c, base):
    return c.post(base + "/preview", json=REQUEST).raise_for_status().json()


@pytest.mark.parametrize("library", [False, True])
def test_edit_synced_original_and_reopen_revision(client, tmp_path, library):
    path, doc = sync_doc(client, tmp_path / '資料 "test"' / "docs")
    base = "/api/docs/" + doc
    if library:
        config = llm.config()
        resp = (
            client.post(
                "/api/library/ask",
                json=dict(
                    q=REQUEST["q"],
                    task="search",
                    connection=dict(mode="live", **config),
                    selection=dict(version=client.get("/api/library").json()["version"], ids=[doc]),
                ),
            )
            .raise_for_status()
            .json()
        )
        assert resp["created"]
        trace = client.get("/api/library/threads/" + resp["thread"]).json()[0]["trace"]
    else:
        plan = preview(client, base)
        assert plan["workspace"]["roots"] == [str(path.parent)]
        assert plan["workspace"]["links"][doc][0]["relative"] == path.name
        client.post(base + "/ask", json={**REQUEST, "confirm": plan["confirm"]}).raise_for_status()
        trace = client.get(base).json()["threads"][0]["messages"][-1]["trace"]
    assert path.read_text() == "# file-revised\n"
    assert trace["work"]["commands"] == 1 and not trace["work"]["warnings"]
    (updated,) = trace["work"]["files"]
    assert updated["id"] != doc
    assert client.get("/api/docs/" + updated["id"] + "/download").content == path.read_bytes()
    assert client.get(base + "/download").text == "# file-preview\n"
    assert client.get("/api/library").json()["archive"] == 1
    assert preview(client, base)["workspace"]["roots"] == []


def test_edit_unlinked_html_is_new_document(client):
    data = b"<h1>file-preview</h1>"
    doc = (
        client.post("/api/import", files={"file": ("reading.html", data)}).raise_for_status().json()
    )
    base = "/api/docs/" + doc["id"]
    plan = preview(client, base)
    assert plan["workspace"] == dict(roots=[], links={})
    client.post(base + "/ask", json={**REQUEST, "confirm": plan["confirm"]}).raise_for_status()
    answer = client.get(base).json()["threads"][0]["messages"][-1]
    (result,) = answer["trace"]["work"]["files"]
    assert client.get(base + "/download").content == data
    assert client.get("/api/docs/" + result["id"] + "/download").content == b"<h1>file-revised</h1>"


def test_workspace_file_detects_unsynced_replacement(client, tmp_path):
    path, doc = sync_doc(client, tmp_path / "docs")
    with st.db() as con:
        access = workspace.access(con, [doc])
    work = workspace.Workspace(access, [doc], app.state.directories)
    replacement = path.with_suffix(".new")
    replacement.write_text("# A different document")
    replacement.replace(path)
    result = work.file(1, None)
    assert not result["success"] and "再読み込み" in result["contentItems"][0]["text"]
    assert path.read_text() == "# A different document"


def test_access_checked_again_before_send_and_wrong_policy_fails_closed(
    client, tmp_path, monkeypatch
):
    _, doc = sync_doc(client, tmp_path / "docs")
    base = "/api/docs/" + doc
    req = {**REQUEST, "confirm": preview(client, base)["confirm"]}
    root = tmp_path / "other"
    root.mkdir()
    monkeypatch.setenv("FOLIO_WORKSPACE_ROOTS", str(root))
    assert client.post(base + "/ask", json=req).status_code == 409
    assert not (tmp_path / "calls").exists()
    monkeypatch.setenv("STUB_MODE", "unsafe")
    req["confirm"] = preview(client, base)["confirm"]
    result = client.post(base + "/ask", json=req)
    assert result.status_code == 502 and "保護" in result.text
    assert "turn/start" not in (tmp_path / "calls").read_text()


def test_protected_paths_and_symlink_swap(client, tmp_path, monkeypatch):
    root = tmp_path / "docs"
    root.mkdir()
    work = workspace.Workspace(dict(roots=[str(root)], links={}), [], None)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    argv = work.cli(str(scratch), tmp_path / "codex")
    profile = tomllib.loads("\n".join(argv[1::2]))["permissions"][work.profile]
    assert profile["network"]["enabled"] is False
    fs = profile["filesystem"]
    assert {p for p, mode in fs.items() if mode == "write"} == {str(root), str(scratch)}
    for path in (st.ROOT, st.HOME, Path.home() / ".codex"):
        assert fs[str(path)] == "deny"
        assert not workspace.allowed(path)
        assert not workspace.allowed(path.parent)
    root.rename(tmp_path / "old")
    root.symlink_to(st.ROOT)
    assert not workspace.allowed(root)
    with pytest.raises(HTTPException, match="保護"):
        work.cli(str(scratch), tmp_path / "codex")
    monkeypatch.setenv("FOLIO_WORKSPACE_ROOTS", str(root))
    with st.db() as con, pytest.raises(HTTPException, match="FOLIO_WORKSPACE_ROOTS"):
        workspace.access(con, [])


def test_never_import_symlinks_or_special_outputs(client, tmp_path):
    work = workspace.Workspace(dict(roots=[], links={}), [], SimpleNamespace(jobs=queue.Queue()))
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    work.cli(str(scratch), tmp_path / "codex")
    secret = tmp_path / "secret.md"
    secret.write_text("sensitive")
    (work.output / "link.md").symlink_to(secret)
    (work.output / "hard.md").hardlink_to(secret)
    os.mkfifo(work.output / "fifo.md")
    work.trace["commands"] += 1
    work.finish()
    assert work.trace["warnings"] and not work.trace["files"]
    assert client.get("/api/library").json()["count"] == 0
    assert secret.read_text() == "sensitive"
