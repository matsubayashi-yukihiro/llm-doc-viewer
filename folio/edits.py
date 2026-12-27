"""Review frozen chat edits. Only an explicit decision can publish a file."""

import difflib
import io
import json
import os
import uuid
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from . import directories, workspace
from . import storage as st

router = APIRouter(prefix="/api/edits")
CONFLICT = "変更案の作成後に原本または作業先が変わりました。最新版で改めて編集を依頼してください。"
MAX_DIFF_LINES = 10000


class Decision(BaseModel, extra="forbid"):
    action: Literal["overwrite", "create", "discard"]


def pending(con, key):
    # Avoid loading a large BLOB just to discard it or decline a preview.
    row = con.execute(
        "SELECT message,turn,target,length(content) AS size FROM pending_edits WHERE id=?", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(409, "この変更案は処理済みです。画面を再読み込みしてください。")
    return row, json.loads(row["target"])


def content(con, key):
    return st.one(con, "SELECT content FROM pending_edits WHERE id=?", key)["content"]


def check_file(fd, name, target):
    try:
        info = workspace.regular(fd, name)
    except FileNotFoundError:
        if target["stamp"] is None:
            return None
        raise HTTPException(409, CONFLICT) from None
    if directories.signature(info) != target["stamp"]:
        raise HTTPException(409, CONFLICT)
    return info


@contextmanager
def destination(con, target):
    # A pending edit is not a permanent grant to a folder. Recheck the saved
    # registration and pin each component, including the target's parent.
    root, relative = Path(target["path"]), Path(target["relative"])
    if not workspace.allowed(root) or relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(409, CONFLICT)
    if target["source"]:
        if not con.execute(
            "SELECT 1 FROM sync_sources WHERE id=? AND path=?", (target["source"], str(root))
        ).fetchone():
            raise HTTPException(409, CONFLICT)
        # A related image can change the rendered document ID independently
        # of the Markdown file. Validate the registered original by its stamp.
        if target.get("doc") and not con.execute(
            "SELECT 1 FROM sync_files WHERE source=:source AND relative=:relative AND stamp=:stamp",
            target,
        ).fetchone():
            raise HTTPException(409, CONFLICT)
    elif str(root) not in workspace.access(con, [])["roots"]:
        raise HTTPException(409, CONFLICT)
    try:
        with directories.directory(root / relative.parent) as fd:
            parent = os.fstat(fd)
            if [parent.st_dev, parent.st_ino] != target["parent"]:
                raise HTTPException(409, CONFLICT)
            info = check_file(fd, relative.name, target)
            yield fd, relative.name, info
    except OSError as exc:
        raise HTTPException(409, "原本と作業先の状態、アクセス権限を確認してください。") from exc


@router.get("/{key}/download")
def download(key: str):
    with st.db() as con:
        _, target = pending(con, key)
        data = content(con, key)
    name = quote(Path(target["relative"]).name)
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


@router.get("/{key}/diff")
def diff(key: str):
    with st.db() as con:
        row, target = pending(con, key)
        with destination(con, target) as (fd, name, info):
            if row["size"] + (target["before"] or 0) > 1024 * 1024:
                return None
            after = content(con, key)
            before = b""
            if info:
                with workspace.read_file(fd, name) as src:
                    before = src.read(info.st_size + 1)
                    if directories.stamp(src) != target["stamp"]:
                        raise HTTPException(409, CONFLICT)
    return text_diff(before, after)


def text_diff(before, after):
    # Count exactly the lines compared, retaining LF, CRLF and CR differences.
    sides = []
    for data in (before, after):
        if b"\0" in data:
            return None
        try:
            lines = list(islice(io.StringIO(data.decode(), newline=""), MAX_DIFF_LINES + 1))
        except UnicodeDecodeError:
            return None
        if len(lines) > MAX_DIFF_LINES:
            return None
        sides.append(lines)
    result = []
    for line in difflib.unified_diff(*sides, fromfile="原本", tofile="変更案"):
        if line.endswith("\r"):
            line = line[:-1] + "␍\n"
        elif not line.endswith("\n"):
            line += "\n（末尾に改行なし）\n"
        result.append(line)
    return "".join(result)


def publish(con, target, data):
    with destination(con, target) as (fd, name, info):
        if info and not os.access(name, os.W_OK, dir_fd=fd, follow_symlinks=False):
            raise HTTPException(409, "原本への書き込み権限がありません。")
        tmp = ".folio-" + uuid.uuid4().hex
        out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(out, "wb") as stream:
                stream.write(data)
                stream.flush()
                if info:
                    os.fchmod(stream.fileno(), info.st_mode & 0o777)
                os.fsync(stream.fileno())
            check_file(fd, name, target)
            if info:
                os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
                return
            # A file that appeared after approval must never be overwritten.
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            try:
                os.unlink(tmp, dir_fd=fd)
            except FileNotFoundError:
                pass


def answer(con, table, owner):
    return json.loads(st.one(con, f"SELECT trace FROM {table} WHERE id=?", owner)["trace"])


def update(con, table, owner, trace):
    con.execute(f"UPDATE {table} SET trace=? WHERE id=?", (st.encode(trace), owner))


@router.post("/{key}")
def decide(key: str, body: Decision, request: Request):
    worker = request.app.state.directories
    apply = body.action != "discard"
    # Serialize with folder sync and consume the decision once, even across
    # browser tabs. The caller supplies neither bytes nor a destination path.
    with worker.importing, st.db(True) as con:
        row, target = pending(con, key)
        if apply and body.action != ("create" if target["stamp"] is None else "overwrite"):
            raise HTTPException(409, CONFLICT)
        data = content(con, key) if apply else None
        table, owner = (
            ("messages", row["message"]) if row["message"] else ("library_turns", row["turn"])
        )
        trace = answer(con, table, owner)
        work = trace["work"]
        edit = next(e for e in work["edits"] if e["id"] == key)
        edit["status"] = "applied" if apply else "discarded"
        update(con, table, owner, trace)
        con.execute("DELETE FROM pending_edits WHERE id=?", (key,))
        if not apply:
            return work
        affected = list(
            con.execute(
                """SELECT f.source,f.relative,f.doc FROM sync_files f
               LEFT JOIN sync_images i USING(source,relative)
               WHERE f.source=:source AND (f.relative=:relative OR EXISTS
                 (SELECT 1 FROM json_each(i.manifest) WHERE key=:relative))""",
                target,
            )
        )
        publish(con, target, data)

    # Import only after committing the decision. A conversion failure cannot
    # undo a successful write and must not present a second overwrite button.
    if affected:
        files, warnings = [], []
        for link in affected:
            try:
                doc = worker.reload_file(link["source"], link["relative"])
                if doc["id"] != link["doc"]:
                    files.append(st.describe({k: doc[k] for k in ("id", "name", "total")}))
            except (OSError, HTTPException):
                warnings.append(
                    f"保存しましたが、{link['relative']} の新版を取り込めません。同期元を確認してください。"
                )
        with st.db(True) as con:
            # Another window can delete the branch while the published file
            # is reimported. Still return the successful write and new files.
            current = con.execute(f"SELECT trace FROM {table} WHERE id=?", (owner,)).fetchone()
            if current:
                trace = json.loads(current[0])
                work = trace["work"]
            work["warnings"].extend(warnings)
            # Approving text and images separately can archive an intermediate
            # edition already linked from this answer.
            retired = {
                row["doc"]
                for row in con.execute(
                    "SELECT doc FROM sync_archive WHERE doc IN (SELECT value FROM json_each(?))",
                    (st.encode([link["doc"] for link in affected]),),
                )
            }
            work["files"] = [f for f in work["files"] if f["id"] not in retired]
            for file in files:
                if file not in work["files"]:
                    work["files"].append(file)
            if current:
                update(con, table, owner, trace)
    return work
