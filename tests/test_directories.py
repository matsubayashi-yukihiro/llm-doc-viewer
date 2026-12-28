"""Exercise directory imports with independent, temporary source and library trees."""

import io
import json
import os
import threading
import time
from pathlib import Path

import pymupdf as pdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from folio import directories, llm
from folio import storage as st
from folio.app import app

BASE = "/api/library"
URL = BASE + "/directories"
HEAD = {"X-Folio": "1"}


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "HOME", tmp_path / "storage")
    monkeypatch.setenv("FOLIO_PROVIDER", "http")
    root = tmp_path / "手元の docs"
    root.mkdir()
    return root


@pytest.fixture
def client(source):
    with TestClient(app, headers=HEAD) as c:
        yield c


def register(client, source, mode="manual", **kwargs):
    response = client.post(URL, json=dict(path=str(source), mode=mode, **kwargs))
    assert response.status_code == 202, response.text
    return response.json()


def finished(client, key, after=0):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        states = client.get(URL).json()["tasks"]
        task = next(t for t in states if t["id"] == key)
        if task["state"] == "idle" and (task["checked"] or 0) > after:
            return task
        time.sleep(0.03)
    pytest.fail(f"Job did not finish: {states}")


def sync(client, task):
    assert client.post(URL + "/" + task["id"] + "/sync").status_code == 202
    return finished(client, task["id"])["result"]


def docs(client, folder="all"):
    response = client.get(BASE + "/files", params={"folder": folder})
    assert response.is_success, response.text
    return response.json()["docs"]


def test_path_import_is_local_recursive_and_one_time(client, source, tmp_path):
    sub = source / "下位"
    sub.mkdir()
    (sub / "1.MD").write_text("# Example")
    (source / "2.markdown").write_text("# Example")
    (source / "bad.pdf").write_bytes(b"not a pdf")
    (source / "ignore.txt").write_text("# Not a document")
    (source / ".private.md").write_text("# Hidden")
    (source / ".hidden").mkdir()
    (source / ".hidden" / "x.md").write_text("# Hidden")
    (source / "cycle").symlink_to(source)
    secret = tmp_path / "secret.md"
    secret.write_text("# Outside")
    (source / "link.md").symlink_to(secret)
    os.mkfifo(source / "pipe.pdf")
    top = client.post(BASE + "/folders", json={"name": "研究"}).json()["id"]
    task = register(client, source, mode="once", destination=top)
    result = finished(client, task["id"])["result"]
    assert result["done"] == result["total"] == 3
    assert result["added"] == result["reused"] == result["failed"] == 1
    assert "bad.pdf" in result["errors"][0]
    assert len(docs(client, top)) == len(docs(client)) == 1
    assert not client.post(URL + "/" + task["id"] + "/sync").is_success
    with st.db() as con:
        assert not con.execute("SELECT 1 FROM sync_sources").fetchall()
        assert not con.execute("SELECT 1 FROM sync_files").fetchall()
    assert str(source) not in client.get(BASE).text
    assert (sub / "1.MD").read_text() == "# Example" and secret.read_text() == "# Outside"


def test_lookup_keeps_archived_tabs_original_library_path(client, source):
    parent = client.post(BASE + "/folders", json={"name": "研究"}).json()["id"]
    note = source / "record.md"
    note.write_text("# Original")
    task = register(client, source, destination=parent)
    assert finished(client, task["id"])["result"]["added"] == 1
    original = docs(client)[0]
    client.put(BASE + "/folders/" + task["folder"], json={"name": "資料"}).raise_for_status()
    note.write_text("# Updated")
    assert sync(client, task)["updated"] == 1
    archived, = client.post(BASE + "/lookup", json=[original["id"]]).json()
    assert archived["archived"] and archived["folder"] is None
    assert archived["location"] == "研究/資料/record.md"


def test_changed_deleted_and_restored_files_keep_history(client, source):
    sub = source / "sub"
    sub.mkdir()
    note = sub / "memo.md"
    note.write_text("# First")
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    root = task["folder"]
    assert [f["path"] for f in client.get(BASE).json()["folders"]] == [
        source.name,
        source.name + "/sub",
    ]
    first = docs(client, root)[0]
    base = "/api/docs/" + first["id"]
    assert client.post(base + "/ask", json={"q": "hello", "origin": {"type": "doc"}}).is_success
    original = client.get(base).json()
    opened = original["document"]["opened"]
    version = client.get(BASE).json()["version"]
    assert sync(client, task)["unchanged"] == 1
    assert client.get(BASE).json()["version"] == version
    assert client.get(base).json()["document"]["opened"] == opened
    note.write_bytes(b"\0")
    assert sync(client, task)["failed"] == 1
    assert docs(client) == [first] and not docs(client, "archive")
    note.write_text("# Other")
    assert sync(client, task)["updated"] == 1
    latest = docs(client, root)[0]
    assert latest["id"] != first["id"]
    archived = docs(client, "archive")
    assert archived[0]["id"] == first["id"] and archived[0]["location"].endswith("sub/memo.md")
    assert client.get(base).json()["threads"] == original["threads"]
    assert client.get(base + "/download").text == "# First"
    assert not docs(client, "") and docs(client) == [latest]
    summary = client.get(BASE).json()
    assert summary["count"] == summary["archive"] == 1
    assert (
        client.post(
            BASE + "/move",
            json={
                "selection": {"ids": [first["id"]], "version": summary["version"]},
                "destination": None,
            },
        ).status_code
        == 409
    )
    note.unlink()
    assert sync(client, task)["removed"] == 1
    assert not docs(client) and len(docs(client, "archive")) == 2
    note.write_text("# First")
    assert sync(client, task)["added"] == 1
    assert docs(client, root) == [first]
    assert client.get(base).json()["threads"] == original["threads"]
    result = client.post(
        BASE + "/move",
        json={
            "selection": {"folder": "archive", "version": client.get(BASE).json()["version"]},
            "destination": None,
        },
    )
    assert result.is_success and docs(client, "")[0]["id"] == latest["id"]
    assert not docs(client, "archive")
    assert note.read_text() == "# First"


def test_reload_only_the_registered_file(client, source, tmp_path):
    note = source / "a.md"
    note.write_text("# Before")
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    first = docs(client)[0]["id"]
    url = URL + "/" + task["id"] + "/reload"
    base = "/api/docs/" + first
    assert client.get(base).json()["sync"] == {"source": task["id"], "relative": note.name}

    def reload_note():
        return client.post(url, json={"relative": note.name})

    assert reload_note().json()["id"] == first
    (source / "other.md").write_text("# Ignore")
    outside = tmp_path / "outside.md"
    outside.write_text("# Private")
    for path in ("other.md", "../outside.md", str(outside)):
        assert client.post(url, json={"relative": path}).status_code == 404
    note.unlink()
    assert reload_note().status_code == 409
    note.symlink_to(outside)
    assert reload_note().status_code == 409
    note.unlink()
    note.write_text("# After")
    latest = reload_note().json()["id"]
    assert latest != first and [doc["id"] for doc in docs(client)] == [latest]
    assert client.get(base + "/download").text == "# Before"
    assert client.get(base).json()["sync"] is None
    assert reload_note().json()["id"] == latest
    assert client.delete(URL + "/" + task["id"]).is_success
    assert reload_note().status_code == 404


def test_moves_duplicates_and_manual_organization(client, source):
    existing = client.post("/api/import", files={"file": ("manual.md", b"# Common")}).json()
    (source / "a.md").write_text("# Common")
    (source / "b.md").write_text("# More")
    task = register(client, source)
    report = finished(client, task["id"])["result"]
    assert report["reused"] == report["added"] == 1
    root = task["folder"]
    b = docs(client, root)[0]
    nested = source / "new"
    nested.mkdir()
    (source / "b.md").rename(nested / "renamed.md")
    (source / "a.md").unlink()
    assert sync(client, task)["failed"] == 0
    renamed = docs(client, root)[0]
    assert (
        renamed["id"] == b["id"] and renamed["name"] == "renamed.md" and renamed["folder"] != root
    )
    assert docs(client, "")[0]["id"] == existing["id"]
    assert not docs(client, "archive")
    (source / "duplicate.md").write_text("# More")
    sync(client, task)
    (nested / "renamed.md").unlink()
    sync(client, task)
    assert docs(client, root)[0]["folder"] == root
    assert client.post(
        BASE + "/move",
        json={
            "selection": {"folder": root, "version": client.get(BASE).json()["version"]},
            "destination": None,
        },
    ).is_success
    (source / "duplicate.md").write_text("# Updated")
    assert sync(client, task)["updated"] == 1
    assert len(docs(client, "")) == 2
    assert not docs(client, "archive")
    assert len(docs(client, root)) == 1


def test_registration_survives_restart_and_auto_sync_can_be_disabled(source):
    note = source / "a.md"
    note.write_text("One")
    with TestClient(app, headers=HEAD) as c:
        task = register(c, source, "auto")
        key = task["id"]
        previous = finished(c, key)
        assert c.post(URL, json={"path": str(source / ".." / source.name)}).status_code == 409
        assert c.put(BASE + "/folders/" + task["folder"], json={"name": "Local"}).is_success
    note.write_text("Two")
    with TestClient(app, headers=HEAD) as c:
        assert finished(c, key, previous["checked"])["result"]["updated"] == 1
        assert len(docs(c, task["folder"])) == 1
        assert c.put(URL + "/" + key, json={"automatic": False}).is_success
    note.write_text("Three")
    with TestClient(app, headers=HEAD) as c:
        assert finished(c, key)["mode"] == "manual"
        assert sync(c, task)["updated"] == 1
        source.rename(source.with_name("offline"))
        assert sync(c, task)["failed"] == 1
        assert len(docs(c)) == 1 and len(docs(c, "archive")) == 2
        source.symlink_to(source.with_name("offline"))
        assert sync(c, task)["failed"] == 1
        assert c.delete(URL + "/" + key).is_success
        assert c.get(URL).json()["tasks"] == []
        assert len(docs(c)) == 1 and len(docs(c, "archive")) == 2


def test_automatic_interval_and_cancel(source, monkeypatch):
    started, resume = threading.Event(), threading.Event()
    original = st.import_document

    def delayed(*args, **kwargs):
        started.set()
        assert resume.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(directories, "INTERVAL", 0.35)
    monkeypatch.setattr(st, "import_document", delayed)
    with TestClient(app, headers=HEAD) as c:
        task = register(c, source, "auto")
        key = task["id"]
        previous = finished(c, key)
        assert c.delete(BASE + "/folders/" + task["folder"]).status_code == 409
        (source / "a.md").write_text("One")
        (source / "b.md").write_text("Two")
        try:
            assert started.wait(5)
            assert c.post(URL + "/" + key + "/sync").status_code == 409
            assert c.put(URL + "/" + key, json={"automatic": False}).is_success
            assert c.post(URL + "/" + key + "/cancel").is_success
        finally:
            resume.set()
        result = finished(c, key, previous["checked"])["result"]
        assert result["cancelled"] and result["done"] == 1
        assert sync(c, task)["added"] == 1


def test_invalid_paths_origin_and_custom_storage_exclusion(client, source, tmp_path):
    note = source / "a.md"
    note.write_text("# Test")
    for path in ["relative", " ", "\0", note, source / "missing", st.HOME]:
        assert client.post(URL, json={"path": str(path)}).status_code == 422
    assert (
        client.post(URL, json={"path": str(source)}, headers={"Origin": "http://other"}).status_code
        == 403
    )
    (st.HOME / "private.md").write_text("# Inside library")
    task = register(client, tmp_path)
    result = finished(client, task["id"])["result"]
    assert result["added"] == result["total"] == 1
    assert sync(client, task)["total"] == 1


def test_switch_once_to_sync_uses_same_destination(client, source):
    sub = source / "例"
    sub.mkdir()
    note = sub / "v.md"
    note.write_text("# First")
    once = register(client, source, "once")
    assert finished(client, once["id"])["result"]["added"] == 1
    task = register(client, source)
    assert task["folder"] == once["folder"]
    assert finished(client, task["id"])["result"]["reused"] == 1
    assert len(client.get(URL).json()["tasks"]) == 1
    old = docs(client)[0]
    timestamp = note.stat().st_mtime_ns
    note.write_text("# Other")
    os.utime(note, ns=(timestamp, timestamp))
    assert sync(client, task)["updated"] == 1
    assert len(docs(client)) == 1 and docs(client)[0]["id"] != old["id"]
    assert docs(client, "archive")[0]["id"] == old["id"]


def test_failed_subtree_scan_does_not_archive_documents(client, source, monkeypatch):
    sub = source / "more"
    sub.mkdir()
    (sub / "private.md").write_text("# Still here")
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    first = docs(client)

    def unreadable(*args, **kwargs):
        kwargs["onerror"](PermissionError(13, "unreadable", "more"))
        return iter(())

    monkeypatch.setattr(os, "fwalk", unreadable)
    assert sync(client, task)["failed"] == 1
    assert docs(client) == first and not docs(client, "archive")


def test_markdown_pagination_retries_locally_and_preserves_source(client, source, monkeypatch):
    note = source / "table.md"
    note.write_text("# Table\n\n| A | B |\n|---|---|\n| 1 | 2 |\n")

    def cannot_paginate(*args):
        raise st.markup.PaginationError

    monkeypatch.setattr(st.markup, "render_markdown", cannot_paginate)
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    saved = docs(client)[0]
    assert saved["format"] == "markdown" and saved["total"] == 1
    assert client.get("/api/docs/" + saved["id"] + "/download").content == note.read_bytes()


def png(color="red"):
    out = io.BytesIO()
    Image.new("RGB", (100, 60), color).save(out, "PNG")
    return out.getvalue()


SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="240" height="70">
<rect width="240" height="70" fill="#00ccff"/></svg>"""


def test_markdown_local_images_and_versioned_sync(client, source, tmp_path):
    sub = source / "notes"
    sub.mkdir()
    figure = source / "試料 1.png"
    figure.write_bytes(png())
    (sub / "graph.svg").write_bytes(SVG)
    secret = tmp_path / "secret.png"
    secret.write_bytes(png("green"))
    (source / ".hidden.png").write_bytes(png("black"))
    (sub / "link.png").symlink_to(secret)
    (sub / "outside").symlink_to(tmp_path)
    os.mkfifo(sub / "pipe.png")
    note = sub / "report.md"
    note.write_text(
        "# Results $x_2$\n\n![Plot][figure]\n\n[figure]: ../試料%201.png?v=2\n\n"
        '<img alt="Graph" src="./graph.svg">\n\n'
        "![](link.png) ![](outside/secret.png) ![](../../secret.png) ![](../.hidden.png) "
        "![](pipe.png) ![](https://example.invalid/remote.png)\n\n"
        "\x60![](example.png)\x60"
    )
    task = register(client, source)
    result = finished(client, task["id"])["result"]
    assert result["added"] == result["total"] == 1, result
    saved = docs(client)[0]
    path = "/api/docs/" + saved["id"]
    old = client.get(path + "/file").content
    assert client.get(path + "/download").content == note.read_bytes()
    with st.PDF_LOCK, pdf.open(stream=old, filetype="pdf") as doc:
        page = doc[0]
        assert "Plot" not in page.get_text() and "Graph" not in page.get_text()
        assert "example.png" in page.get_text() and "$x" not in page.get_text()
        assert any(d["fill"] == pytest.approx((0, 0.8, 1)) for d in page.get_drawings())
        assert len(page.get_images()) == 1
        assert page.get_pixmap().pixel(55, int(page.get_image_info()[0]["bbox"][1]) + 10) == (
            255,
            0,
            0,
        )
    assert sync(client, task)["unchanged"] == 1
    figure.write_bytes(png("blue"))
    assert sync(client, task)["updated"] == 1
    latest = docs(client)[0]
    assert latest["id"] != saved["id"] and docs(client, "archive")[0]["id"] == saved["id"]
    assert client.get(path + "/file").content == old
    with st.PDF_LOCK, pdf.open(st.path(latest["id"])) as doc:
        page = doc[0]
        assert page.get_pixmap().pixel(55, int(page.get_image_info()[0]["bbox"][1]) + 10) == (
            0,
            0,
            255,
        )
    figure.write_bytes(png())
    assert sync(client, task)["updated"] == 1
    assert docs(client)[0]["id"] == saved["id"]


def test_browser_markdown_images_are_selected_by_relative_path(client):
    content = b"# Report\n\n![Chart](../plots/a%20b.png)\n\n![](./diagram.svg)"
    files = [("file", ("a.md", content))]
    data = {"directory": "folder/notes"}
    paths = client.post("/api/import/markdown-images", files=files, data=data).json()
    assert paths == ["folder/notes/diagram.svg", "folder/plots/a b.png"]
    files.extend([("images", (paths[1], png())), ("images", (paths[0], SVG))])
    response = client.post("/api/import", files=files, data=data)
    assert response.is_success, response.text
    doc = response.json()["id"]
    with st.PDF_LOCK, pdf.open(st.path(doc)) as file:
        assert len(file[0].get_images()) == 1
        assert any(d["fill"] == pytest.approx((0, 0.8, 1)) for d in file[0].get_drawings())
        assert "Chart" not in file[0].get_text()
    assert client.get(f"/api/docs/{doc}/download").content == content


def test_removing_last_markdown_image_keeps_the_illustrated_edition(client, source):
    note = source / "report.md"
    note.write_text("# Report\n\n![Chart](chart.png)")
    chart = source / "chart.png"
    chart.write_bytes(png())
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    first = docs(client)[0]["id"]
    original = st.path(first).read_bytes()

    chart.unlink()
    assert sync(client, task)["updated"] == 1
    missing = docs(client)[0]["id"]
    assert missing != first and st.path(first).read_bytes() == original
    with st.PDF_LOCK, pdf.open(st.path(missing)) as file:
        assert "〔Chart〕" in file[0].get_text() and not file[0].get_images()
    assert sync(client, task)["unchanged"] == 1
    chart.write_bytes(png())
    assert sync(client, task)["updated"] == 1
    assert docs(client)[0]["id"] == first


def test_identical_markdown_in_two_folders_uses_only_each_folders_images(client, source):
    for name in ("a", "b"):
        directory = source / name
        directory.mkdir()
        (directory / "report.md").write_text("# Report\n\n![Chart](chart.png)")
    (source / "b" / "chart.png").write_bytes(png())
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 2
    by_folder = {d["folder"]: d["id"] for d in docs(client)}
    folders = {f["name"]: f["id"] for f in client.get(BASE).json()["folders"]}
    for name, expected in (("a", 0), ("b", 1)):
        with st.PDF_LOCK, pdf.open(st.path(by_folder[folders[name]])) as file:
            assert len(file[0].get_images()) == expected
    assert sync(client, task)["unchanged"] == 2


@pytest.mark.parametrize("order", ["image", "image-first", "text-first"])
def test_workspace_refresh_with_related_image(client, source, tmp_path, monkeypatch, order):
    report = source / "report.md"
    initial = "# Report\n\n![Chart](chart.png)"
    revised = initial.replace("Report", "Revised")
    report.write_text(initial)
    chart = source / "chart.png"
    chart.write_bytes(png())
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    first = docs(client)[0]["id"]

    def complete(plan):
        work = plan["_workspace"]
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        work.cli(scratch, "/bin/true")
        result = work.related(str(chart))
        copy = Path(json.loads(result["contentItems"][0]["text"])["paths"][0])
        copy.write_bytes(png("blue"))
        if order != "image":
            result = work.file(1, None)
            copy = Path(json.loads(result["contentItems"][0]["text"])["paths"][0])
            copy.write_text(revised)
        work.trace["commands"] = 1
        work.finish()
        return "変更案", plan["model"]

    monkeypatch.setenv("FOLIO_PROVIDER", "codex")
    monkeypatch.setenv("FOLIO_CODEX_BIN", "/bin/true")
    monkeypatch.setattr(llm, "complete", complete)
    base = "/api/docs/" + first
    req = dict(q="図を修正して", mode="live", origin={"type": "doc"}, scope="search")
    req["confirm"] = client.post(base + "/preview", json=req).raise_for_status().json()["confirm"]
    client.post(base + "/ask", json=req).raise_for_status()
    work = client.get(base).json()["threads"][0]["messages"][-1]["trace"]["work"]
    urls = {Path(e["path"]): "/api/edits/" + e["id"] for e in work["edits"]}
    assert chart.read_bytes() == png() and docs(client)[0]["id"] == first
    paths = [chart] if order == "image" else [chart, report]
    if order == "text-first":
        paths.reverse()
    assert set(urls) == set(paths)
    previous = first
    for path in paths:
        client.get(urls[path] + "/diff").raise_for_status()
        result = client.post(urls[path], json={"action": "overwrite"})
        applied = result.raise_for_status().json()
        assert not applied["warnings"]
        (latest,) = applied["files"]
        assert latest["id"] == docs(client)[0]["id"] != previous
        previous = latest["id"]
    assert chart.read_bytes() == png("blue")
    assert report.read_text() == (initial if order == "image" else revised)
    assert sync(client, task)["unchanged"] == 1


def test_synced_legacy_markdown_restores_figures_without_moving_marks(client, source, tmp_path):
    note = source / "illustrated.md"
    note.write_text("# Before\n\n![Diagram](figure.svg)\n\n## Caption\n\nAfter")
    task = register(client, source)
    assert finished(client, task["id"])["result"]["added"] == 1
    doc = docs(client)[0]["id"]
    base = "/api/docs/" + doc
    deadline = time.monotonic() + 5
    while not client.get(base + "/progress").json()["ready"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    # Simulate a pre-image-sync import with a saved thread above the missing figure.
    old = tmp_path / "old.pdf"
    st.markup.print_markdown("<h1>Before</h1><p>〔Diagram〕</p><h2>Caption</h2><p>After</p>", old)
    with st.PDF_LOCK, pdf.open(old) as file:
        top = file[0].search_for("Before")[0]
        box = list(top * ~file[0].transformation_matrix)
        caption = file[0].search_for("Caption")[0]
        dest = file.get_toc(simple=False)[1][3]["to"].y
    old.replace(st.path(doc))
    origin = {"type": "rect", "p": 1, "boxes": [{"p": 1, "box": box}]}
    with st.db(True) as con:
        con.execute("DELETE FROM sync_images")
        con.execute("DELETE FROM markdown_images")
        con.execute("INSERT INTO threads VALUES('t',?,?,'mark',NULL,1)", (doc, st.encode(origin)))
    crop = st.render(doc, 1, box)
    (source / "figure.svg").write_bytes(SVG)
    assert sync(client, task)["failed"] == 0
    assert docs(client)[0]["id"] == doc
    assert client.get(base).json()["threads"][0]["origin"] == origin
    assert client.get(base + "/download").content == note.read_bytes()
    assert st.render(doc, 1, box) == crop
    with st.PDF_LOCK, pdf.open(st.path(doc)) as file:
        assert len(file) == 1 and "Diagram" not in file[0].get_text()
        shape = next(d for d in file[0].get_drawings() if d["fill"] == pytest.approx((0, 0.8, 1)))
        below = file[0].search_for("Caption")[0]
        assert top.y1 < shape["rect"].y0 < shape["rect"].y1 < below.y0
        assert file.get_toc(simple=False)[1][3]["to"].y - dest == pytest.approx(
            below.y0 - caption.y0, abs=0.1
        )
    updated = st.path(doc).read_bytes()
    assert sync(client, task)["unchanged"] == 1 and st.path(doc).read_bytes() == updated
