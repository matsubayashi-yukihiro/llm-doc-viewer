"""File editing via the App Server protocol, never with real library data."""

import json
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

from folio import edits, llm, workspace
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


def propose(c, doc):
    base = "/api/docs/" + doc
    req = {**REQUEST, "confirm": preview(c, base)["confirm"]}
    c.post(base + "/ask", json=req).raise_for_status()
    return c.get(base).json()["threads"][0]["messages"][-1]["trace"]["work"]


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
def test_diff_bounds_and_missing_final_newline(ending):
    assert edits.text_diff(b"", ending * (edits.MAX_DIFF_LINES + 1)) is None
    diff = edits.text_diff(b"old" + ending, b"new" + ending + b"last")
    assert "-old" in diff and "+new" in diff and "+last" in diff
    assert diff.count("末尾に改行なし") == 1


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
        assert not resp["created"]

        def saved():
            return client.get("/api/library/threads/" + resp["thread"]).json()[0]["trace"]["work"]
    else:
        plan = preview(client, base)
        assert plan["workspace"]["roots"] == [str(path.parent)]
        assert plan["workspace"]["links"][doc][0]["relative"] == path.name
        client.post(base + "/ask", json={**REQUEST, "confirm": plan["confirm"]}).raise_for_status()

        def saved():
            return client.get(base).json()["threads"][0]["messages"][-1]["trace"]["work"]

    work = saved()
    assert work["commands"] == 1 and not work["warnings"] and not work["files"]
    (edit,) = work["edits"]
    assert edit["path"] == str(path) and edit["status"] == "pending"
    url = "/api/edits/" + edit["id"]
    assert client.get(url + "/download").text == "# file-revised\n"
    diff = client.get(url + "/diff").json()
    assert "-# file-preview" in diff and "+# file-revised" in diff
    assert client.post(url, json={}).status_code == 422
    assert client.post(url, json={"action": "overwrite", "path": "/other"}).status_code == 422
    assert client.post(url, json={"action": "create"}).status_code == 409
    assert path.read_text() == "# file-preview\n"
    assert client.get("/api/library").json()["archive"] == 0
    assert preview(client, base)["workspace"]["roots"] == [str(path.parent)]
    applied = client.post(url, json={"action": "overwrite"}).raise_for_status().json()
    assert applied == saved() and applied["edits"][0]["status"] == "applied"
    assert client.post(url, json={"action": "overwrite"}).status_code == 409
    assert client.get(url + "/download").status_code == 409
    assert path.read_text() == "# file-revised\n"
    (updated,) = applied["files"]
    assert updated["id"] != doc
    assert client.get("/api/docs/" + updated["id"] + "/download").content == path.read_bytes()
    assert client.get(base + "/download").text == "# file-preview\n"
    assert client.get("/api/library").json()["archive"] == 1
    assert preview(client, base)["workspace"]["roots"] == []


def test_delete_branch_while_reloading_approved_edit(client, tmp_path, monkeypatch):
    path, doc = sync_doc(client, tmp_path / "docs")
    base = "/api/docs/" + doc
    main = client.post(base + "/ask", json={"origin": REQUEST["origin"], "q": "main"}).json()
    branch = client.post(f"{base}/tabs/{main['tab']}/fork/{main['answer']}").json()["tab"]
    req = dict(q=REQUEST["q"], mode="live", scope="search", tab=branch, parent=main["answer"])
    req["confirm"] = client.post(base + "/preview", json=req).raise_for_status().json()["confirm"]
    tip = client.post(base + "/ask", json=req).raise_for_status().json()["answer"]
    reply = client.get(base).json()["threads"][0]["messages"][-1]
    (edit,) = reply["trace"]["work"]["edits"]
    worker = app.state.directories
    reload_file = worker.reload_file

    def after_publish(*args):
        assert path.read_text() == "# file-revised\n"
        client.delete(f"{base}/tabs/{branch}", params={"tip": tip}).raise_for_status()
        return reload_file(*args)

    monkeypatch.setattr(worker, "reload_file", after_publish)
    result = client.post("/api/edits/" + edit["id"], json={"action": "overwrite"})
    assert result.status_code == 200, result.text
    applied = result.json()
    assert applied["edits"][0]["status"] == "applied"
    assert applied["files"][0]["id"] != doc
    assert len(client.get(base).json()["threads"][0]["tabs"]) == 1


@pytest.mark.parametrize("change", ["none", "modify", "replace", "symlink", "unlink", "hardlink"])
def test_discard_and_conflicts_leave_original_alone(client, tmp_path, change):
    path, doc = sync_doc(client, tmp_path / "docs")
    (edit,) = propose(client, doc)["edits"]
    url = "/api/edits/" + edit["id"]
    other = tmp_path / "other.md"
    other.write_text("# someone else's work")
    if change == "modify":
        path.write_text("# file-edited!\n")
    elif change == "replace":
        other.replace(path)
    elif change == "symlink":
        path.unlink()
        path.symlink_to(other)
    elif change == "hardlink":
        (tmp_path / "second").hardlink_to(path)
    elif change == "unlink":
        key = client.get("/api/docs/" + doc).json()["sync"]["source"]
        client.delete("/api/library/directories/" + key).raise_for_status()
    before = path.read_bytes()
    if change != "none":
        assert client.post(url, json={"action": "overwrite"}).status_code == 409
        assert client.get(url + "/diff").status_code == 409
    result = client.post(url, json={"action": "discard"}).raise_for_status().json()
    assert result["edits"][0]["status"] == "discarded" and not result["files"]
    assert client.post(url, json={"action": "overwrite"}).status_code == 409
    assert client.get(url + "/download").status_code == 409
    assert path.read_bytes() == before
    assert client.get("/api/library").json()["archive"] == 0
    with st.db() as con:
        assert not con.execute("SELECT * FROM pending_edits").fetchall()


def test_independent_decisions_for_related_and_new_files(client, tmp_path, monkeypatch):
    path, doc = sync_doc(client, tmp_path / "docs")
    root = tmp_path / "extras"
    root.mkdir()
    monkeypatch.setenv("FOLIO_WORKSPACE_ROOTS", str(root))
    asset = root / "asset.bin"
    asset.write_bytes(b"before")
    asset.chmod(0o640)
    new, collision = root / "new.md", root / "collision.md"

    def complete(plan):
        work = plan["_workspace"]
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        work.cli(scratch, tmp_path / "codex")
        assert not work.related(str(path))["success"]
        assert not work.related(str(root / ".." / "secret"))["success"]
        assert not work.related(str(tmp_path / "other"))["success"]
        for filename in (asset, new, collision):
            data = json.loads(work.related(str(filename))["contentItems"][0]["text"])
            copy = Path(data["paths"][0])
            copy.write_bytes(b"after\0" if filename == asset else b"# New")
            assert work.related(str(filename))["success"]
        # A read or an identical rewrite must not generate a proposal.
        data = json.loads(work.file(1, None)["contentItems"][0]["text"])
        Path(data["paths"][0]).write_bytes(path.read_bytes())
        work.trace["patches"] = 4
        work.finish()
        return "変更案", plan["model"]

    monkeypatch.setattr(llm, "complete", complete)
    work = propose(client, doc)
    urls = {Path(edit["path"]): "/api/edits/" + edit["id"] for edit in work["edits"]}
    assert set(urls) == {asset, new, collision}
    assert not new.exists() and not collision.exists()
    assert client.get(urls[asset] + "/diff").json() is None
    assert asset.read_bytes() == b"before"
    client.post(urls[asset], json={"action": "overwrite"}).raise_for_status()
    assert asset.read_bytes() == b"after\0" and asset.stat().st_mode & 0o777 == 0o640
    assert not new.exists() and not collision.exists()
    collision.write_text("other work")
    assert client.post(urls[collision], json={"action": "create"}).status_code == 409
    assert collision.read_text() == "other work"
    result = client.post(urls[new], json={"action": "create"}).raise_for_status().json()
    assert new.read_text() == "# New"
    assert [edit["status"] for edit in result["edits"]] == ["applied", "applied", "pending"]
    assert path.read_text() == "# file-preview\n"


def test_failed_answer_cannot_publish_or_leave_pending_edits(client, tmp_path, monkeypatch):
    path, doc = sync_doc(client, tmp_path / "docs")
    base = "/api/docs/" + doc
    monkeypatch.setenv("STUB_MODE", "edit_failed")
    result = client.post(
        base + "/ask", json={**REQUEST, "confirm": preview(client, base)["confirm"]}
    )
    assert result.status_code == 429
    assert path.read_text() == "# file-preview\n"
    assert not client.get(base).json()["threads"]
    with st.db() as con:
        assert not con.execute("SELECT * FROM pending_edits").fetchall()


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
    assert {p for p, mode in fs.items() if mode == "write"} == {str(scratch)}
    assert fs[str(root)] == "read"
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
