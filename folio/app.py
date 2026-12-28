from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import APP_NAME, catalog, codex, directories, edits, library_chat, llm, markdown_images, markup, naming
from . import storage as st
from .calculations import save_plots
from .context import Question, freeze, lineage, plan, resolve
from .storage import db, document, encode, one
from .workspace import Workspace, access


def uid():
    return uuid.uuid4().hex


def worker(jobs, stop):
    while not stop.is_set():
        doc = jobs.get()
        if doc is None:
            return
        try:
            st.index(doc, stop)
        except Exception:
            logging.exception("Index interrupted for %s", doc)


@asynccontextmanager
async def lifespan(app):
    st.init()
    st.upgrade_html()
    app.state.previews = OrderedDict()
    app.state.preview_lock = threading.Lock()
    app.state.streams = {}
    jobs = app.state.jobs = queue.Queue()
    stop = threading.Event()
    with db() as con:
        for doc in st.pending_indexes(con):
            jobs.put(doc)
    thread = threading.Thread(target=worker, args=(jobs, stop), daemon=True)
    thread.start()
    sync = app.state.directories = directories.Worker(jobs)
    sync.start()
    try:
        yield
    finally:
        sync.close()
        stop.set()
        jobs.put(None)
        thread.join(timeout=5)


app = FastAPI(
    title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
)
app.include_router(catalog.router)
app.include_router(directories.router)
app.include_router(edits.router)
app.include_router(library_chat.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if request.headers.get("x-folio") != "1" or (
            origin and urlsplit(origin).netloc != request.headers.get("host")
        ):
            return JSONResponse({"detail": "同じ画面から操作してください。"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self' blob: data:; "
        "connect-src 'self' blob:; media-src 'none'; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'none'",
    )
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/library")
def library():
    with db() as con:
        # Bootstrap only recent files. The client looks up any older open tabs by ID.
        docs = [
            st.describe(r)
            for r in con.execute(
                f"SELECT {catalog.COLUMNS} FROM documents WHERE {catalog.ACTIVE} ORDER BY opened DESC,id LIMIT 50"
            )
        ]
        folders = catalog.folders(con)
        archive = con.execute("SELECT count(*) FROM sync_archive").fetchone()[0]
        count = con.execute("SELECT count(*) FROM documents").fetchone()[0] - archive
        version = catalog.version(con)
        projects = [
            r[0]
            for r in con.execute(
                "SELECT project FROM documents WHERE project!='' UNION SELECT project FROM memories"
            )
        ]
    return dict(
        docs=docs,
        projects=projects,
        config=llm.config(),
        folders=folders,
        count=count,
        archive=archive,
        version=version,
    )


@app.post("/api/codex/models")
def codex_models():
    config = llm.config()
    if config["provider"] != "codex":
        raise HTTPException(422, "Codex 接続が選択されていません。")
    options = [m for m in codex.models() if not config["vision"] or m["vision"]]
    if not options:
        raise HTTPException(422, "現在の入力設定に対応する Codex モデルがありません。")
    return options


@app.post("/api/import/markdown-images")
def image_paths(file: UploadFile = File(...), directory: str = Form("")):
    """Let the picker attach only referenced files from the user's selection."""
    try:
        html, _ = markup.markdown_content(file.file.read())
    except ValueError as exc:
        raise HTTPException(422, "空の文書か、UTF-8でないMarkdownです。") from exc
    refs = markdown_images.References(html, Path(directory))
    return sorted({str(path) for path in refs.paths.values()})


@app.post("/api/import")
def upload(
    file: UploadFile = File(...),
    folder: str = Form(""),
    directory: str = Form(""),
    images: list[UploadFile] | None = File(None),
):
    selected = {image.filename: image.file for image in images or []}

    def read_image(path, limit):
        image = selected.get(str(path))
        if image:
            image.seek(0)
            return image.read(limit + 1)

    d = st.import_document(
        file.file,
        file.filename or "document.pdf",
        destination=folder or None,
        subfolders=catalog.parts(directory) if directory else (),
        read_image=read_image if selected else None,
        image_parent=Path(directory),
    )
    app.state.jobs.put(d["id"])
    return d


@app.post("/api/sample")
def sample():
    with open(st.ROOT / "assets/manual.pdf", "rb") as stream:
        d = st.import_document(stream, "AURA H1 取扱説明書.pdf")
    app.state.jobs.put(d["id"])
    return d


def memory_rows(con, project):
    if not project:
        return []
    return [
        {**dict(r), "version": llm.fingerprint(r["text"])}
        for r in con.execute("SELECT * FROM memories WHERE project=? ORDER BY rowid", (project,))
    ]


@app.get("/api/docs/{doc}")
def read(doc: str):
    if st.upgrade_markdown(doc):
        app.state.jobs.put(doc)
    with db() as con:
        d = document(con, doc)
        data = dict(
            document=d,
            sync=directories.file_link(con, doc),
            threads=st.threads(con, doc),
            progress=st.progress(con, doc),
            memory=memory_rows(con, d["project"]),
        )
    if d["format"] == "html":
        data["preferInteractive"] = markup.prefer_interactive(st.original_path(doc, "html"))
    return data


@app.get("/api/docs/{doc}/progress")
def progress(doc: str):
    with db() as con:
        return st.progress(con, doc)


@app.get("/api/docs/{doc}/sections")
def sections(doc: str):
    with db() as con:
        return st.outline(con, document(con, doc))


@app.get("/api/docs/{doc}/file")
def pdf_file(doc: str):
    if st.upgrade_markdown(doc):
        app.state.jobs.put(doc)
    with db() as con:
        document(con, doc)
    return FileResponse(
        st.path(doc), media_type="application/pdf", headers={"Content-Disposition": "attachment"}
    )


@app.get("/api/docs/{doc}/download")
def download(doc: str):
    with db() as con:
        d = document(con, doc)
    # Serve the original bytes as an attachment, including untrusted HTML.
    source = st.original_path(doc, d["format"])
    if not source.is_file():
        raise HTTPException(404, "取り込み時のファイルが見つかりません。")
    return FileResponse(
        source, media_type="application/octet-stream", filename=naming.download_name(d)
    )


@app.get("/api/docs/{doc}/interactive")
def interactive_html(doc: str, request: Request):
    # Only the viewer can request an executable copy. Keep the opaque origin
    # enforced by the response too, independent of the embedding element.
    if (
        request.headers.get("sec-fetch-dest") != "iframe"
        or request.headers.get("sec-fetch-site") != "same-origin"
    ):
        raise HTTPException(403, "文書の「JavaScript 表示」から開いてください。")
    with db() as con:
        if document(con, doc)["format"] != "html":
            raise HTTPException(404, "HTML 文書ではありません。")
    try:
        html = markup.interactive_html(st.original_path(doc, "html"))
    except FileNotFoundError as exc:
        raise HTTPException(404, "取り込み時のファイルが見つかりません。") from exc
    except ValueError as exc:
        raise HTTPException(422, "HTML を読み取れません。") from exc
    # Allow local submit handlers (e.g. recalculating with new inputs), while
    # form-action forbids sending form data to any actual destination.
    headers = {
        "Content-Security-Policy": (
            "sandbox allow-scripts allow-forms; default-src 'none'; "
            "script-src 'unsafe-inline' data: blob:; "
            "worker-src blob:; style-src 'unsafe-inline' data:; font-src data: blob:; "
            "img-src data: blob:; connect-src 'none'; frame-src 'none'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
        ),
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), display-capture=()",
        "X-DNS-Prefetch-Control": "off",
    }
    return Response(html, media_type="text/html", headers=headers)


@app.post("/api/docs/{doc}/name/suggest")
def suggest_name(doc: str, req: naming.SuggestionRequest):
    return {"stem": naming.suggest(doc, req)}


class Rename(BaseModel):
    previous: str
    stem: str


@app.put("/api/docs/{doc}/name")
def rename(doc: str, body: Rename):
    with db(True) as con:
        d = document(con, doc)
        if d["name"] != body.previous:
            raise HTTPException(
                409, "別の画面でファイル名が変更されました。画面を再読み込みしてください。"
            )
        name = naming.filename(body.stem, d["extension"])
        con.execute("UPDATE documents SET name=? WHERE id=?", (name, doc))
    return {"name": name}


@app.get("/api/plots/{key}")
def plot(key: str):
    with db() as con:
        png = one(con, "SELECT png FROM plots WHERE id=?", key)["png"]
    return Response(png, media_type="image/png")


@app.get("/api/docs/{doc}/image/{p}")
def image(doc: str, p: int, box: str = "", size: int = 1600):
    with db() as con:
        d = document(con, doc)
    try:
        rect = tuple(float(n) for n in box.split(",")) if box else None
        if not 1 <= p <= d["total"] or (
            rect and (len(rect) != 4 or any(not abs(x) < 1e8 for x in rect))
        ):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "ページまたは座標が不正です。")
    return Response(st.render(doc, p, rect, max(80, min(size, 1800))), media_type="image/png")


@app.put("/api/docs/{doc}/view")
def save_view(doc: str, state: dict):
    with db(True) as con:
        con.execute(
            "UPDATE documents SET view=?,opened=? WHERE id=?", (encode(state), time.time(), doc)
        )
    return True


class Project(BaseModel):
    project: str = Field(max_length=100)


@app.put("/api/docs/{doc}/project")
def assign(doc: str, body: Project):
    with db(True) as con:
        con.execute("UPDATE documents SET project=? WHERE id=?", (body.project.strip(), doc))
    return True


class Note(BaseModel):
    id: str = ""
    text: str = Field(min_length=1, max_length=6000)


@app.put("/api/docs/{doc}/memory")
def remember(doc: str, body: Note):
    with db(True) as con:
        project = document(con, doc)["project"]
        if not project or not body.text.strip():
            raise HTTPException(422, "プロジェクト名と記憶を指定してください。")
        if body.id:
            con.execute(
                "UPDATE memories SET text=? WHERE project=? AND id=?",
                (body.text.strip(), project, body.id),
            )
        else:
            con.execute("INSERT INTO memories VALUES(?,?,?)", (uid(), project, body.text.strip()))
    return True


@app.delete("/api/docs/{doc}/memory/{mid}")
def forget(doc: str, mid: str):
    with db(True) as con:
        project = document(con, doc)["project"]
        con.execute("DELETE FROM memories WHERE project=? AND id=?", (project, mid))
    return True


@app.post("/api/docs/{doc}/messages/{mid}/save")
def save_message(doc: str, mid: str):
    with db(True) as con:
        con.execute(
            """UPDATE messages SET saved=1-saved WHERE id=?
                       AND thread IN (SELECT id FROM threads WHERE doc=?)""",
            (mid, doc),
        )
    return True


def find_tab(con, doc, tab):
    return one(
        con,
        "SELECT b.* FROM tabs b JOIN threads t ON b.thread=t.id WHERE t.doc=? AND b.id=?",
        doc,
        tab,
    )


@app.post("/api/docs/{doc}/tabs/{tab}/select")
def select(doc: str, tab: str):
    with db(True) as con:
        t = find_tab(con, doc, tab)
        con.execute("UPDATE threads SET active=? WHERE id=?", (tab, t["thread"]))
    return True


@app.post("/api/docs/{doc}/tabs/{tab}/fork/{mid}")
def branch(doc: str, tab: str, mid: str):
    with db(True) as con:
        t = find_tab(con, doc, tab)
        thread = t["thread"]
        if not any(m["id"] == mid for m in lineage(con, thread, t["tip"])):
            raise HTTPException(422, "現在の枝にある発言から分岐してください。")
        number = con.execute("SELECT MAX(number)+1 FROM tabs WHERE thread=?", (thread,)).fetchone()[
            0
        ]
        new = uid()
        con.execute(
            "INSERT INTO tabs VALUES(?,?,?,?,?,?,?)", (new, thread, number, mid, mid, tab, "")
        )
        con.execute("UPDATE threads SET active=?,updated=? WHERE id=?", (new, time.time(), thread))
        return {"thread": thread, "tab": new}


@app.delete("/api/docs/{doc}/tabs/{tab}")
def delete_branch(doc: str, tab: str, tip: str | None = None):
    with st.deleting_branch(tab) as con:
        t = find_tab(con, doc, tab)
        if t["number"] == 0:
            raise HTTPException(409, "メインは削除できません。")
        # A cancellation without a tip is valid only for an unsent fork.
        if t["tip"] != (tip or t["fork"]):
            raise HTTPException(409, "分岐が更新されました。再読み込みしてから削除してください。")
        if con.execute(
            "SELECT 1 FROM tabs b JOIN messages m ON m.id=b.fork WHERE m.tab=?", (tab,)
        ).fetchone():
            raise HTTPException(409, "この分岐の発言から作った分岐を先に削除してください。")
        if con.execute(
            """SELECT 1 FROM refs r JOIN messages m ON m.id=r.target
               JOIN messages other ON other.id=r.message WHERE m.tab=? AND other.tab<>?""",
            (tab, tab),
        ).fetchone():
            raise HTTPException(409, "ほかの会話や分岐で引用されている発言があるため削除できません。")
        # A fork made from an inherited message can still return to its source.
        con.execute("UPDATE tabs SET source=? WHERE source=?", (t["source"], tab))
        con.execute("DELETE FROM tabs WHERE id=?", (tab,))
        st.delete_branch_messages(con, tab)
        target = one(
            con,
            """SELECT b.id FROM tabs b JOIN threads t ON t.id=b.thread
               WHERE b.thread=? ORDER BY (b.id=t.active) DESC,(b.id=?) DESC,b.number LIMIT 1""",
            t["thread"],
            t["source"],
        )
        con.execute("UPDATE threads SET active=? WHERE id=?", (target["id"], t["thread"]))
        return {"thread": t["thread"], "tab": target["id"]}


@app.post("/api/docs/{doc}/preview")
def preview(doc: str, req: Question):
    with db() as con:
        config = llm.config()
        body = plan(con, doc, req, config)
    token = llm.fingerprint(body)
    if req.mode == "live":
        # Retain a bounded number of previews while the index can still change.
        with app.state.preview_lock:
            previews = app.state.previews
            previews[token] = (time.monotonic(), config["vision"], freeze(body))
            previews.move_to_end(token)
            if len(previews) > 16:
                previews.popitem(last=False)
    return {**body, "confirm": token}


# Request-scoped dependencies also cover streaming, including save and cancellation.
def document_question(req: Question):
    with st.pending_answer(req.tab, *req.refs):
        yield req


def library_question(req: library_chat.Question):
    with st.pending_answer(req.thread, req.parent):
        yield req


@app.post("/api/docs/{doc}/ask")
def ask(doc: str, request: Request, req: Question = Depends(document_question)):
    config = llm.config()
    frozen = None
    if req.mode == "live":
        with app.state.preview_lock:
            entry = app.state.previews.get(req.confirm)
        if entry and time.monotonic() - entry[0] < 900 and entry[1] == config["vision"]:
            frozen = entry[2]
    with db() as con:
        body = plan(con, doc, req, config, frozen)
    if req.mode == "live":
        if not config["ready"]:
            if config["provider"] == "codex":
                raise HTTPException(422, codex.MISSING)
            raise HTTPException(422, "モデルの接続先とサーバー側のAPIキーを確認してください。")
        if frozen is None or req.confirm != llm.fingerprint(body):
            raise HTTPException(
                409,
                "参照内容が変わったか、確認期限が切れました。送信内容をもう一度確認してください。",
            )
    # Check the preview before opening the stream so conflicts still return HTTP 409.
    if "workspace" in body:
        body["_workspace"] = Workspace(body["workspace"], [doc], app.state.directories)
    if req.mode == "live" and request.headers.get("accept") == "application/x-ndjson":
        return answer_stream(
            lambda emit: llm.complete(body, emit),
            lambda result: save_answer(doc, req, body, *result),
        )
    return save_answer(doc, req, body, *llm.complete(body))


@app.post("/api/library/ask")
def ask_library(request: Request, req: library_chat.Question = Depends(library_question)):
    prepared = library_chat.prepare(req)
    body, files, _ = prepared
    if body["provider"] == "codex" and req.task in ("auto", "review", "search"):
        ids = [d["id"] for d in files]
        with db() as con:
            body["_workspace"] = Workspace(access(con, ids), ids, app.state.directories)

    def run(emit):
        return library_chat.run(req, prepared, emit)

    def save(result):
        return library_chat.save(req, prepared, result, app.state.jobs)

    if request.headers.get("accept") == "application/x-ndjson":
        return answer_stream(run, save)
    return save(run(lambda *_: None))


def answer_stream(run, save):
    key = uid()
    return StreamingResponse(
        stream_result(key, run, save),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "X-Folio-Stream": key},
    )


@app.post("/api/streams/{key}/cancel")
async def cancel_stream(key: str):
    # A browser can keep a connection open after aborting fetch. Cancel the
    # generating task on the ASGI loop, leaving already finished turns intact.
    task = app.state.streams.get(key)
    return {"cancelled": task.cancel() if task else False}


async def stream_result(key, run, save):
    # Both providers run synchronously in a worker. Keep the ASGI loop free to
    # flush deltas and handle other documents while inference is in progress.
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()
    closed = threading.Event()

    def emit(kind, text):
        if closed.is_set():
            raise asyncio.CancelledError
        loop.call_soon_threadsafe(events.put_nowait, {"type": kind, "text": text})

    task = asyncio.create_task(asyncio.to_thread(run, emit))
    app.state.streams[key] = task
    task.add_done_callback(lambda _: events.put_nowait(None))
    try:
        while (event := await events.get()) is not None:
            yield encode(event) + "\n"
        if task.cancelled():
            yield encode({"type": "cancelled"}) + "\n"
            return
        result = await task
        target = await asyncio.to_thread(save, result)
        yield encode({"type": "done", "target": target}) + "\n"
    except HTTPException as exc:
        yield encode({"type": "error", "text": exc.detail}) + "\n"
    except Exception:
        logging.exception("Answer stream failed")
        yield encode({"type": "error", "text": "回答の取得または保存に失敗しました。"}) + "\n"
    finally:
        app.state.streams.pop(key, None)
        closed.set()
        task.cancel()


def save_answer(doc, req, body, answer, model):
    trace = llm.trace({**body, "model": model}, answer)
    with db(True) as con:
        # Never overwrite an existing tip if another window sent during inference.
        resolve(con, doc, req)
        if any(
            not con.execute("SELECT 1 FROM messages WHERE id=?", (ref,)).fetchone()
            for ref in trace["refs"]
        ):
            raise HTTPException(409, "回答待ちの間に引用元の分岐が削除されました。")
        tab = req.tab or uid()
        if req.tab:
            thread = find_tab(con, doc, tab)["thread"]
        else:
            thread = uid()
            con.execute(
                "INSERT INTO threads VALUES(?,?,?,?,?,?)",
                (thread, doc, encode(body["origin"]), req.q, tab, time.time()),
            )
        user, reply = uid(), uid()
        save_plots(con, body)
        con.executemany(
            """INSERT INTO messages(id,thread,parent,role,text,trace,tab)
                           VALUES(?,?,?,?,?,?,?)""",
            [
                (
                    user,
                    thread,
                    req.parent,
                    "user",
                    req.q,
                    encode(
                        {"refs": trace["refs"], "scope": body["scope"], "target": body["target"]}
                    ),
                    tab,
                ),
                (reply, thread, user, "answer", answer, encode(trace), tab),
            ],
        )
        con.executemany("INSERT INTO refs VALUES(?,?)", [(user, r) for r in trace["refs"]])
        if work := body.get("_workspace"):
            work.save(con, message=reply)
        if req.tab:
            con.execute(
                "UPDATE tabs SET tip=?,label=CASE WHEN label='' THEN ? ELSE label END WHERE id=?",
                (reply, req.q, tab),
            )
        else:
            con.execute(
                "INSERT INTO tabs VALUES(?,?,?,?,?,?,?)", (tab, thread, 0, reply, None, None, req.q)
            )
        # The user can select a different branch while the model is working.
        # Only explicit navigation changes the selection of an existing thread.
        con.execute("UPDATE threads SET updated=? WHERE id=?", (time.time(), thread))
    return dict(thread=thread, tab=tab, answer=reply)


app.mount("/", StaticFiles(directory=st.ROOT / "dist", html=True, check_dir=False), name="web")
