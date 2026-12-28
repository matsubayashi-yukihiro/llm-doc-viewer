import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { createRoot } from "react-dom/client"
import {
  CircleHelp,
  FolderOpen,
  History,
  Palette,
  Plus,
  Settings as Gear,
  Trash2,
  Upload,
} from "lucide-react"
import {
  api,
  ApiError,
  pageLabel,
  type Data,
  type Doc,
  type FileInfo,
  type Library,
  type Origin,
  type Position,
  type Target,
  type Thread,
  type View,
} from "./api"
import { appName, Icon, Modal } from "./ui"
import type { Engine } from "./engine"
import { InteractiveReader, Reader } from "./Reader"
import { Chat, type Draft } from "./Chat"
import { CodexSettings, useCodexChoice, type ModelControls } from "./CodexSettings"
import { DocumentTabs, useDocumentTabs, type Activity, type OpenDocument } from "./DocumentTabs"
import { workspaceNote } from "./WorkspaceFiles"
import { LibraryManager, QuickOpen } from "./LibraryManager"
import { savedIds } from "./TabStrip"
import { Rename } from "./Rename"
import { ThemePicker, useTheme } from "./Theme"
import "pdfjs-dist/web/pdf_viewer.css"
import "katex/dist/katex.min.css"
import "./style.css"
import "./library.css"

interface Controls extends ModelControls {
  library: Library
  report: (text: string) => void
  reload: () => Promise<Library>
}

function Settings({
  data,
  library,
  live,
  setLive,
  codex,
  refresh,
  close,
  navigate,
  report,
}: Controls & {
  data?: Data
  navigate: (dialog: Dialog) => void
  refresh?: () => Promise<void>
  close: () => void
}) {
  const d = data?.document,
    config = library.config
  const [project, setProject] = useState(d?.project || "")
  const [note, setNote] = useState({ id: "", text: "" })
  const save = async (path: string, body?: unknown) => {
    if (!d || !refresh) return
    try {
      await api("docs/" + d.id + "/" + path, body, body ? "PUT" : "DELETE")
      await refresh()
      setNote({ id: "", text: "" })
    } catch (e) {
      report((e as Error).message)
    }
  }
  return (
    <Modal title="設定" close={close}>
      <div className="settings-actions">
        <button className="action" id="theme" onClick={() => navigate("theme")}>
          <Palette />
          カラーテーマ
        </button>
        <button className="action" id="help" onClick={() => navigate("help")}>
          <CircleHelp />
          使い方
        </button>
      </div>
      <h4>回答モード</h4>
      <label className="memory">
        <input type="radio" checked={!live} onChange={() => setLive(false)} />
        模擬回答（外部送信なし）
      </label>
      <label className="memory">
        <input
          type="radio"
          disabled={!config.ready}
          checked={live}
          onChange={() => setLive(true)}
        />
        {config.provider === "codex" ? "Codex" : config.model}　
        {config.vision ? "画像対応" : "文字入力のみ"}
      </label>
      {live && config.provider === "codex" && config.effort && (
        <>
          <CodexSettings {...codex} />
          <p>{workspaceNote}「このページのみ」「選択範囲のみ」ではファイル操作を無効にします。</p>
        </>
      )}
      <div className="endpoint">{config.url || "無効な接続先"}</div>
      {config.provider === "codex" ? (
        <p>
          {config.ready
            ? "送信すると、Codex CLI のログインを使って質問と資料を OpenAI に送ります。内容は質問欄の「送信内容」で確認できます。"
            : "Codex CLI が見つかりません。PATH または FOLIO_CODEX_BIN を確認して再起動してください。"}
        </p>
      ) : (
        <p>
          {config.ready
            ? "送信すると、質問と資料をこの接続先に送ります。"
            : "接続設定とサーバー側のAPIキーを確認してください。"}{" "}
          接続先とモデルは .folio.toml で設定できます。
        </p>
      )}
      {d && data && (
        <>
          <h4>この文書のプロジェクト</h4>
          <div className="formrow">
            <input
              className="line"
              placeholder="未所属"
              list="projects"
              value={project}
              onChange={(e) => setProject(e.target.value)}
            />
            <datalist id="projects">
              {library.projects.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </datalist>
            <button className="action" onClick={() => save("project", { project })}>
              適用
            </button>
            {d.project && (
              <button
                className="action"
                onClick={() => {
                  setProject("")
                  save("project", { project: "" })
                }}
              >
                解除
              </button>
            )}
          </div>
          {d.project ? (
            <>
              <h4>「{d.project}」の記憶</h4>
              {data.memory.map((m) => (
                <div key={m.id} className="formrow">
                  <button className="note-text" onClick={() => setNote(m)}>
                    {m.text}
                  </button>
                  <Icon
                    name={Trash2}
                    title="記憶を削除"
                    action={() => {
                      if (confirm("このプロジェクトから記憶を削除しますか？"))
                        save("memory/" + m.id)
                    }}
                  />
                </div>
              ))}
              <textarea
                className="line"
                rows={3}
                value={note.text}
                placeholder="共有する用語、目的、前提など"
                onChange={(e) => setNote({ ...note, text: e.target.value })}
              />
              <div className="dialog-buttons">
                {note.id && (
                  <button onClick={() => setNote({ id: "", text: "" })}>キャンセル</button>
                )}
                <button
                  className="primary"
                  disabled={!note.text.trim()}
                  onClick={() => save("memory", { id: note.id, text: note.text })}
                >
                  {note.id ? "記憶を更新" : "記憶を追加"}
                </button>
              </div>
              <small>
                記憶の本文を押すと編集できます。変更は同じプロジェクトの文書に反映されます。
              </small>
            </>
          ) : (
            <p>
              未所属の文書では記憶を使用しません。名前を入力して適用すると同じプロジェクトの文書間で記憶を共有できます。
            </p>
          )}
        </>
      )}
      <div className="dialog-buttons">
        <button className="action" onClick={close}>
          完了
        </button>
      </div>
    </Modal>
  )
}

type Dialog = "settings" | "threads" | "help" | "new" | "theme" | undefined
interface PanelProps extends Controls {
  id: string
  initialPosition?: Position
  open: OpenDocument
  active: boolean
  keepReader: boolean
  modal: Dialog
  setModal: (modal: Dialog) => void
  onActivity: (id: string, value?: Activity) => void
}

function DocumentPanel(props: PanelProps) {
  const { id, active, library } = props
  const [data, setData] = useState<Data>()
  const [error, setError] = useState("")
  const [retry, setRetry] = useState(0)
  const loaded = useRef<Library | null>(null)
  const project = data?.document.project
  useEffect(() => {
    // Load each document on first use. A library change can update shared
    // project memory, but must never replace an in-flight chat or selection.
    if (!active || loaded.current === library || project === "") return
    let ignore = false
    setError("")
    api<Data>("docs/" + id).then(
      (next) => {
        if (ignore) return
        loaded.current = next.document.project ? library : null
        setData((prev) => (prev ? { ...prev, memory: next.memory } : next))
      },
      (e) => {
        if (!ignore) setError(e.message)
      },
    )
    return () => {
      ignore = true
    }
  }, [active, id, library, project, retry])
  return (
    <div
      id={"panel-" + id}
      className="document-panel"
      role="tabpanel"
      aria-labelledby={"doc-" + id}
      hidden={!active}
    >
      {data ? (
        <Workspace {...props} data={data} change={(fn) => setData((prev) => prev && fn(prev))} />
      ) : (
        active && (
          <div className="loading-document" role="status">
            {error || "文書を読み込んでいます…"}
            {error && (
              <button className="action" onClick={() => setRetry(retry + 1)}>
                再試行
              </button>
            )}
          </div>
        )
      )}
    </div>
  )
}

// Keep the rendered canvases and thumbnails together, but only expose one
// set of viewer controls, page IDs and text layers in the document.
function WorkspaceBody({ active, children }: { active: boolean; children: ReactNode }) {
  const [body] = useState(() => {
    const el = document.createElement("main")
    el.className = "workspace"
    return el
  })
  // Attach before Reader and Chat measure their viewports. Detach after
  // their layout cleanups have captured even a just-changed scroll position.
  const attach = useCallback(
    (slot: HTMLDivElement | null) => {
      if (slot && active) slot.append(body)
    },
    [active, body],
  )
  useLayoutEffect(() => {
    if (!active) body.remove()
  }, [active, body])
  return (
    <>
      <div ref={attach} style={{ display: "contents" }} />
      {createPortal(children, body)}
    </>
  )
}

function Workspace({
  data,
  change,
  ...controls
}: PanelProps & {
  data: Data
  change: (fn: (prev: Data) => Data) => void
}) {
  const { reload, report, live, codex, modal, setModal, active, onActivity } = controls
  const doc = data.document,
    id = doc.id,
    base = "docs/" + id
  const engine = useRef<Engine | null>(null)
  const pendingLocation = useRef<Origin | undefined>(undefined)
  // Keep the original link while this tab is open, even if a sync or a
  // completed edit has already moved this edition into the archive.
  const source = useRef(data.sync)
  const isActive = useRef(active)
  isActive.current = active
  const history = useRef<Position[]>([])
  const [view, setView] = useState<View>(() => ({
    rail: innerWidth > 1080,
    pane: innerWidth > 860,
    marks: true,
    position: controls.initialPosition,
    ...doc.view,
  }))
  const state = useRef(view)
  const interactive = doc.format === "html" && (view.interactive ?? data.preferInteractive ?? false)
  useLayoutEffect(() => {
    if (!interactive && engine.current && pendingLocation.current) {
      engine.current.go(pendingLocation.current)
      pendingLocation.current = undefined
    }
  }, [interactive, controls.keepReader, active])
  const [page, setPage] = useState(view.position?.page || 1)
  const [draft, setDraft] = useState<Draft | undefined>(
    data.threads.length ? undefined : { id: 0, origin: { type: "page", p: page, boxes: [] }, prompt: "" },
  )
  const selection = useRef(0)
  const revision = selection.current
  function chooseDraft(next?: Omit<Draft, "id">) {
    selection.current++
    setDraft(next && { ...next, id: selection.current })
  }
  const [focus, setFocus] = useState<{ id: string }>()
  const thread = data.threads.find((t) => t.id === view.thread) || data.threads[0]
  const saveTimer = useRef<number>(0)
  const dirty = useRef(false)
  const flush = useCallback(() => {
    clearTimeout(saveTimer.current)
    if (!dirty.current) return
    dirty.current = false
    void api(base + "/view", state.current, "PUT").catch(() => {
      dirty.current = true
      report("読書位置を保存できませんでした。")
    })
  }, [id])
  const update = useCallback(
    (change: View) => {
      const next = { ...state.current, ...change }
      state.current = next
      if (Object.keys(change).some((k) => k !== "position")) setView(next)
      dirty.current = true
      clearTimeout(saveTimer.current)
      saveTimer.current = window.setTimeout(flush, 180)
    },
    [flush],
  )
  useEffect(() => {
    const leave = () => {
      const position = engine.current?.position()
      if (position) update({ position })
      flush()
    }
    window.addEventListener("pagehide", leave)
    return () => {
      window.removeEventListener("pagehide", leave)
      flush()
    }
  }, [id])
  useEffect(() => {
    if (!active || data.progress.ready) return
    const timer = setInterval(async () => {
      try {
        const progress = await api<Data["progress"]>(base + "/progress")
        change((prev) => ({ ...prev, progress }))
        if (progress.ready) clearInterval(timer)
      } catch {
        clearInterval(timer)
      }
    }, 600)
    return () => clearInterval(timer)
  }, [id, active, data.progress.ready])
  useEffect(() => {
    if (!active) flush()
  }, [active, flush])
  const narrow = () => innerWidth <= 860
  function setPageNumber(n: number) {
    setPage(n)
    setDraft((d) =>
      d?.origin.type === "page" && d.origin.p !== n ? { ...d, origin: { ...d.origin, p: n } } : d,
    )
  }
  const start = (origin: Origin, prompt = "") => {
    setModal(undefined)
    update({ pane: true })
    const selected = origin.boxes.length ? origin : thread?.origin
    chooseDraft({ origin, prompt, selection: selected?.boxes.length ? selected : undefined })
  }
  useLayoutEffect(() => {
    if (modal === "new") start({ type: "page", p: page, boxes: [] })
  }, [modal])
  function locate(o: Origin) {
    if (narrow()) update({ pane: false })
    showPage(o)
  }
  function showPage(o: Origin) {
    if (interactive) {
      pendingLocation.current = o
      update({ interactive: false })
    } else engine.current?.go(o)
  }
  const select = (t: Thread, tab = t.active, jump = false, mid?: string) => {
    setModal(undefined)
    chooseDraft()
    update({ thread: t.id, pane: true })
    setFocus(mid ? { id: mid } : undefined)
    if (tab !== t.active) {
      change((prev) => ({
        ...prev,
        threads: prev.threads.map((row) => (row.id === t.id ? { ...row, active: tab } : row)),
      }))
      void api(base + "/tabs/" + tab + "/select", {}).catch((err) => report(err.message))
    }
    if (jump && t.origin.p) showPage(t.origin)
  }
  async function refresh(target?: Target) {
    const fresh = await api<Data>(base)
    if (target?.answer && fresh.threads.some((t) =>
      t.messages.some((m) => m.id === target.answer && m.trace.work?.files.length),
    )) void reload().catch((err) => report(err.message))
    // A background delete or late reply must not switch to a different
    // window's selection. Only fall back when the local branch is gone.
    if (!target || (target.answer && selection.current !== revision)) {
      change((prev) => {
        const selected = new Map(prev.threads.map((t) => [t.id, t.active]))
        return {
          ...fresh,
          threads: fresh.threads.map((t) => {
            const branch = selected.get(t.id)
            return branch && t.tabs.some((tab) => tab.id === branch) ? { ...t, active: branch } : t
          }),
        }
      })
      return
    }
    change(() => fresh)
    if (target) {
      update({ thread: target.thread })
      setDraft(undefined)
    }
  }
  async function reloadDocument(signal: AbortSignal) {
    const read = () => api<Data>(base, undefined, "GET", signal)
    // A folder can be registered or unlinked while this tab stays mounted.
    let fresh = source.current ? undefined : await read()
    const link = source.current ?? fresh?.sync
    if (link) {
      let next: Doc | undefined
      try {
        next = await api<Doc>(
          "library/directories/" + link.source + "/reload",
          { relative: link.relative },
          "POST",
          signal,
        )
        source.current = link
        fresh = undefined
      } catch (err) {
        // A removed registration leaves the library copy available. Surface
        // actual read and conversion failures while the link still exists.
        if (!(err instanceof ApiError && err.status === 404)) throw err
        source.current = null
      }
      if (next && next.id !== id) {
        if (signal.aborted) return false
        const point = engine.current?.position() ?? state.current.position
        controls.open(
          next,
          isActive.current,
          point && { ...point, page: Math.min(point.page, next.total) },
        )
        void reload().catch((err) => report(err.message))
        if (isActive.current) report("新版を開きました。元の会話は変更前のタブに残っています。")
        return false
      }
    }
    const latest = fresh ?? (await read())
    // Keep the local view, draft and any replies received during the reload.
    change((prev) => ({ ...latest, threads: prev.threads }))
    if (latest.document.name !== doc.name || latest.document.total !== doc.total)
      void reload().catch((err) => report(err.message))
    return true
  }
  return (
    <>
      {/* Detaching an iframe destroys its controls, worker and scroll position.
          The interactive reader has no PDF controls or IDs to detach. */}
      <WorkspaceBody active={active || (interactive && controls.keepReader)}>
        {controls.keepReader && (interactive ? (
          <InteractiveReader
            doc={doc}
            page={page}
            close={() => update({ interactive: false })}
            chat={!view.pane ? () => update({ pane: true }) : undefined}
            reload={reloadDocument}
            report={report}
          />
        ) : (
          <Reader
            visible={active}
            runHtml={() => update({ interactive: true })}
            doc={doc}
            view={state.current}
            history={history.current}
            active={thread?.id || ""}
            progress={data.progress}
            threads={data.threads}
            draft={draft?.origin}
            engine={engine}
            reload={reloadDocument}
            start={start}
            update={update}
            onPage={setPageNumber}
            open={(t) => select(t)}
            report={report}
          />
        ))}
        <Chat
          data={data}
          open={controls.open}
          page={page}
          live={live}
          setLive={controls.setLive}
          codex={codex}
          draft={draft}
          changeOrigin={(origin) => setDraft((d) => d && { ...d, origin })}
          thread={thread}
          active={active}
          onActivity={onActivity}
          hidden={!view.pane}
          focus={focus}
          width={view.width}
          update={(width) => update({ width })}
          close={() => update({ pane: false })}
          cancel={() => chooseDraft()}
          locate={locate}
          select={select}
          refresh={refresh}
          edited={(mid, work) => {
            change((prev) => ({
              ...prev,
              threads: prev.threads.map((t) => ({
                ...t,
                messages: t.messages.map((m) =>
                  m.id === mid ? { ...m, trace: { ...m.trace, work } } : m,
                ),
              })),
            }))
            if (work.files.length) void reload().catch((err) => report(err.message))
          }}
          report={report}
          settings={() => setModal("settings")}
        />
      </WorkspaceBody>
      {modal === "threads" && (
        <Modal title="履歴" close={() => setModal(undefined)}>
          {!data.threads.length && (
            <p>本文を選ぶか、表や図を囲んで「質問」を押すと、会話を開始できます。</p>
          )}
          <div className="choice-list">
            {data.threads.map((t) => (
              <button
                key={t.id}
                aria-pressed={thread === t && !draft}
                onClick={() => select(t, t.active, true)}
              >
                <small>
                  {pageLabel(t.origin)}　{t.tabs.length} タブ
                </small>
                {t.title}
              </button>
            ))}
          </div>
        </Modal>
      )}
      {modal === "settings" && (
        <Settings
          {...controls}
          navigate={setModal}
          data={data}
          refresh={async () => {
            await refresh()
            await reload()
          }}
          close={() => setModal(undefined)}
        />
      )}
    </>
  )
}

function App() {
  const [library, setLibrary] = useState<Library>()
  const [error, setError] = useState("")
  const reload = useCallback(async () => {
    const lib = await api<Library>("library")
    if (!Array.isArray(lib.folders)) {
      throw Error(`文書管理を使うには「${appName}: 起動・再起動」を実行してください。`)
    }
    const ids = savedIds("folio-tabs") ?? [localStorage.getItem("folio-last") || ""]
    const missing = ids.filter((id) => id && id !== "library" && !lib.docs.some((d) => d.id === id))
    if (missing.length && (lib.archive || lib.count > lib.docs.length)) {
      lib.docs.push(...(await api<Library["docs"]>("library/lookup", missing)))
    }
    setLibrary(lib)
    return lib
  }, [])
  function connect() {
    setError("")
    void reload().catch((e) =>
      setError(e instanceof TypeError ? "サーバーに接続できません。" : e.message),
    )
  }
  useEffect(connect, [])
  if (library) return <LibraryView library={library} reload={reload} />
  return (
    <main className="loading-document" role="status">
      {error ? (
        <>
          {error}
          <button className="action" onClick={connect}>
            再接続
          </button>
        </>
      ) : (
        "読み込み中…"
      )}
    </main>
  )
}

function LibraryView({ library, reload }: Pick<Controls, "library" | "reload">) {
  const appearance = useTheme()
  const documents = useDocumentTabs(library)
  const [modal, setModal] = useState<Dialog>()
  const [live, setLive] = useState(() => {
    const saved = localStorage.getItem("folio-live")
    return (
      library.config.ready &&
      (saved === null ? library.config.provider === "codex" : saved === "true")
    )
  })
  const codex = useCodexChoice(library.config)
  const [files, setFiles] = useState(false)
  const [renaming, setRenaming] = useState<FileInfo>()
  const [loading, setLoading] = useState("")
  const [managing, setManaging] = useState<Activity>()
  const [folder, setFolder] = useState("all")
  const addTo = useRef<string | null>(null)
  const [notice, setNotice] = useState("")
  const [drag, setDrag] = useState(false)
  const timer = useRef(0)
  const input = useRef<HTMLInputElement>(null)
  function report(text: string) {
    setNotice(text)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setNotice(""), 4800)
  }
  async function importFiles(
    selected?: FileList,
    destination: string | null = null,
    directory = false,
  ) {
    if (loading) return
    setModal(undefined)
    setFiles(false)
    setNotice("")
    const images = new Map<string, File>()
    const items = selected
      ? Array.from(selected).filter((file) => {
          if (/\.(?:svg|png|jpe?g|gif|webp|avif)$/i.test(file.name)) {
            images.set(file.webkitRelativePath || file.name, file)
            return false
          }
          return !directory || /\.(?:pdf|html?|md|markdown)$/i.test(file.name)
        })
      : [null]
    if (!items.length) return report("取り込めるPDF、HTML、Markdownがありません。")
    const bulk = destination !== null || items.length > 10
    const target =
      destination ?? (!documents.active && !["all", "archive"].includes(folder) ? folder : "")
    const errors: string[] = []
    let imported = 0
    try {
      if (bulk && destination === null) documents.manage()
      for (const [index, file] of items.entries()) {
        setLoading("文書を読み込んでいます… " + (index + 1) + " / " + items.length)
        const form = new FormData()
        if (file) {
          form.append("file", file)
          if (target) form.append("folder", target)
          if (directory)
            form.append("directory", file.webkitRelativePath.split("/").slice(0, -1).join("/"))
        }
        try {
          if (file && images.size && /\.(?:md|markdown)$/i.test(file.name)) {
            const paths = await api<string[]>("import/markdown-images", form)
            for (const path of paths) {
              const image = images.get(path)
              if (image) form.append("images", image, path)
            }
          }
          const doc = await api<Doc>(file ? "import" : "sample", file ? form : {})
          if (!bulk) documents.open(doc, !imported)
          imported++
        } catch (e) {
          errors.push((file ? file.name + "　" : "") + (e as Error).message)
        }
      }
      if (imported) await reload()
      if (errors.length) {
        const more = errors.length > 1 ? "（ほか" + (errors.length - 1) + "件）" : ""
        report(errors[0] + more)
      } else if (bulk)
        report(imported + "件の読み込みが完了しました。同じ内容の文書は元の場所に残ります。")
    } catch (e) {
      report((e as Error).message)
    } finally {
      setLoading("")
    }
  }
  const pick = (destination: string | null = null) => {
    addTo.current = destination
    input.current?.click()
  }
  function pickDirectory(destination: string) {
    const chooser = document.createElement("input")
    chooser.type = "file"
    chooser.webkitdirectory = true
    chooser.onchange = () => {
      if (chooser.files?.length) void importFiles(chooser.files, destination, true)
    }
    chooser.click()
  }
  const controls = {
    library,
    live,
    codex,
    reload,
    report,
    setLive: (value: boolean) => {
      setLive(value)
      localStorage.setItem("folio-live", String(value))
    },
  }
  const close = () => setModal(undefined)
  return (
    <div
      className="app"
      onDragOver={(e) => {
        e.preventDefault()
        if (e.dataTransfer.types.includes("Files")) setDrag(true)
      }}
      onDragLeave={(e) => {
        if (!e.relatedTarget) setDrag(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDrag(false)
        if (e.dataTransfer.files.length) void importFiles(e.dataTransfer.files)
      }}
    >
      <input
        ref={input}
        type="file"
        accept=".pdf,.html,.htm,.md,.markdown,application/pdf,text/html,text/markdown,.png,.jpg,.jpeg,.svg,.gif,.webp,.avif"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files?.length) void importFiles(e.target.files, addTo.current)
          addTo.current = null
          e.target.value = ""
        }}
      />
      <header className="top">
        <DocumentTabs {...documents} folder={folder} managing={managing} rename={setRenaming} />
        <div className="top-actions">
          <button id="open" title="文書を開く" onClick={() => setFiles(true)}>
            <FolderOpen />
            <span>文書を開く</span>
          </button>
          <button
            id="settings"
            title="設定"
            aria-label="設定"
            aria-haspopup="dialog"
            onClick={() => setModal("settings")}
          >
            <Gear />
          </button>
          <button id="threads" title="履歴" onClick={() => setModal("threads")}>
            <History />
            <span>履歴</span>
          </button>
          <button
            className="primary"
            id="newChat"
            title="新しい会話"
            onClick={() => setModal("new")}
          >
            <Plus />
            <span>新しい会話</span>
          </button>
        </div>
      </header>
      <LibraryManager
        active={!documents.active}
        openTabs={documents.visible}
        lastReadId={documents.readers[0]}
        library={library}
        folder={folder}
        setFolder={setFolder}
        live={live}
        setLive={controls.setLive}
        codex={codex}
        reload={reload}
        report={report}
        open={documents.open}
        recent={documents.closed[0]}
        rename={setRenaming}
        loading={!!loading}
        add={pick}
        directory={pickDirectory}
        sample={() => importFiles()}
        dialog={!documents.active ? modal : undefined}
        close={close}
        settings={() => setModal("settings")}
        activity={setManaging}
      />
      {!documents.active && modal === "settings" && (
        <Settings {...controls} navigate={setModal} close={close} />
      )}
      {modal === "help" && (
        <Modal title={`${appName} の使い方`} close={() => setModal(undefined)}>
          <ol>
            <li>
              左端の「文書管理」で文書を検索し、フォルダを作成できます。チェックを付けて「移動」を押すか、フォルダにドラッグします。
            </li>
            <li>
              ファイル名をホイールクリックすると、今の画面のまま別の文書タブを開けます。
              左右のサイドバーは境界をドラッグして幅を変え、ダブルクリックで元に戻せます。
            </li>
            <li>
              JavaScript が必要な HTML は操作画面で開きます。「ページ表示」と「JavaScript 表示」（狭い画面では「JS」）を切り替えられます。
              表示方法は文書ごとに記憶します。検索、範囲選択、会話の参照先にはページ表示を使います。
            </li>
            <li>
              「パスで取り込み・同期」に絶対パスを入力すると、下位フォルダも取り込めます。手動同期と自動同期では、更新前の文書と元で削除された文書が「同期履歴」に残ります。
            </li>
            <li>
              文書管理の会話では、チェックした文書が対象です。未選択なら下位フォルダを含む一覧が対象です。
              Codex の「検索・質問」は候補を絞って必要な箇所を開きます。全件を読むには「全ページをレビュー」を選びます。
            </li>
            <li>
              Codex には「ここを検算して」「数値シミュレーションしてグラフにして」と頼めます。
              回答の下で Python の実行コードと出力を確認し、コードやグラフを保存できます。
            </li>
            <li>
              PDF、HTML、Markdownを選ぶか画面にドロップします。原本は変更せず、このPCにコピーします。
              HTMLとMarkdownには閲覧用のページ番号が付きます。Markdownの画像は一緒に選ぶか、画像を含むフォルダごと取り込んでください。外部サイトからの読み込みやスクリプトの実行は行いません。
            </li>
            <li>
              複数のファイルは上部の文書タブで切り替えます。別の文書を読んでいる間も回答を続けます。
              文書タブと会話の分岐タブはドラッグ、または Shift + ← / → で並べ替えられます。
              分岐タブの × か中クリックで分岐を削除できます。送信済みの場合は確認後に履歴からも削除されます。
            </li>
            <li>
              タブ数のボタンか Ctrl / ⌘ + K で文書タブを検索し、固定や開き直しができます。
              右クリックでほかのタブをまとめて閉じられます。固定したタブは左側に残ります。
              閉じても文書や会話は一覧に残り、再読み込みまでは直近10件の下書きも戻せます。
            </li>
            <li>
              タブの鉛筆か F2 でファイル名を変更できます。「AIで候補を作成」で先頭の最大2ページから
              タイトルを読み取ります。新しい名前で元の形式のファイルをダウンロードできます。
            </li>
            <li>
              「新しい会話」を押すと、すぐに次の質問を入力できます。最初の質問を送るときに表示しているページが起点です。
              質問欄の「このページ」から文書全体や前の会話の選択箇所に切り替えられます。
            </li>
            <li>
              本文を選択するか「範囲選択」で表や図を囲み、「質問」を押します。「解説」からは図や原文の画像を使った説明を頼めます。回答の図はクリックで拡大できます。
            </li>
            <li>
              「全文読解・範囲指定」で文書全体を読むか、「目次」や「第6章」「p.12–15」で範囲を絞ります。
              続く質問には同じ範囲を使います。対象の × で解除できます。
            </li>
            <li>
              Codex は PDF・HTML・Markdown の原文を調べ、必要な図表を拡大できます。
              最初の質問には閲覧中のページと前後1ページを補足します。「このページのみ」「選択範囲のみ」では範囲を広げません。
            </li>
            <li>
              質問や回答の一部を選び、選択した文字の上で右クリックすると、その発言までを引き継ぐタブが開きます。
              入力欄に入った引用の下に質問を書けます。文書管理チャットでも使えます。
            </li>
            <li>
              空の入力欄で始めるときは「ここから分岐」を押します。別の議論を参照する場合は「発言を引用」を使います。
            </li>
            <li>
              出典を押すと原文に移動します。「元の位置に戻る」または Alt + ← で戻れます。Ctrl + F
              で本文を検索できます。
            </li>
          </ol>
          <p>
            Enter
            または矢印ボタンで送信します。事前に確認したい場合は「送信内容」を押します。回答モードとプロジェクトは歯車で設定します。
          </p>
        </Modal>
      )}
      {documents.tabs.map(({ id, start }) => (
        <DocumentPanel
          key={id}
          id={id}
          initialPosition={start}
          open={documents.open}
          active={documents.active === id}
          keepReader={documents.readers.includes(id)}
          modal={documents.active === id ? modal : undefined}
          setModal={setModal}
          onActivity={documents.activity}
          {...controls}
        />
      ))}
      {files && (
        <QuickOpen
          library={library}
          visible={documents.visible}
          active={documents.active}
          open={documents.open}
          manage={documents.manage}
          rename={setRenaming}
          pick={() => pick()}
          sample={() => importFiles()}
          close={() => setFiles(false)}
        />
      )}
      {modal === "theme" && <ThemePicker {...appearance} close={() => setModal(undefined)} />}
      {renaming && (
        <Rename
          doc={renaming}
          config={codex.config}
          live={live}
          close={() => setRenaming(undefined)}
          saved={() => {
            setRenaming(undefined)
            void reload().catch((e) => report(e.message))
          }}
        />
      )}
      {drag && (
        <div className="drop">
          <Upload />
          PDF、HTML、Markdownをドロップ
        </div>
      )}
      {(notice || loading) && (
        <div id="toast" role="status">
          {notice || loading}
        </div>
      )}
    </div>
  )
}
createRoot(document.getElementById("root")!).render(<App />)
