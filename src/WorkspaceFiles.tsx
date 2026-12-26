import { useLayoutEffect, useRef, useState } from "react"
import { Download, FileText } from "lucide-react"
import { api, type FileEdit, type Work } from "./api"
import { fileClicks, type OpenDocument } from "./DocumentTabs"

export const workspaceNote =
  "Codex は同期元と追加の作業フォルダを読み取り、一時コピーを編集します。原本は回答の変更案で「上書きを許可」を押した場合だけ変更されます。ファイルのパスやコマンドの出力もモデルに送ります。"

type Decision = { id: string; approve: boolean }

function EditCard({ edit, busy, decide }: {
  edit: FileEdit
  busy?: Decision
  decide: (edit: FileEdit, approve: boolean) => void
}) {
  const [diff, setDiff] = useState<string | null>()
  const [error, setError] = useState("")
  const card = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (card.current?.querySelector("details[open]")) {
      card.current.scrollIntoView({ block: "nearest" })
    }
  }, [diff, error])
  const create = edit.before === null
  const pending = edit.status === "pending"
  const base = "edits/" + edit.id
  const status = edit.status === "discarded" ? "変更案を却下しました"
    : create ? "ファイルを作成しました" : "上書きしました"
  return (
    <div className="file-edit" data-status={edit.status} ref={card}>
      <strong>{pending ? (create ? "新しいファイルを作成しますか？" : "原本を上書きしますか？") : status}</strong>
      <div className="edit-path" dir="ltr">{edit.path}</div>
      {pending && (
        <>
          <div className="edit-info">
            <span>{edit.before !== null && edit.before.toLocaleString() + " → "}{edit.after.toLocaleString()} バイト</span>
            <a href={"/api/" + base + "/download"} download><Download />変更案をダウンロード</a>
          </div>
          <details onToggle={(e) => {
            if (e.currentTarget.open && diff === undefined) {
              setError("")
              api<string | null>(base + "/diff").then(setDiff, (err) => setError(err.message))
            }
          }}>
            <summary>{create ? "内容を確認" : "差分を確認"}</summary>
            {error ? <p role="alert">{error}</p> : diff === undefined ? "読み込み中…"
              : diff === null ? "差分を表示できない形式またはサイズです。変更案をダウンロードして確認してください。"
              : <pre>{diff.split("\n").map((line, i) => (
                <span key={i} className={line.startsWith("+") ? "added" : line.startsWith("-") ? "removed" : ""}>
                  {line + "\n"}
                </span>
              ))}</pre>}
          </details>
          <div className="edit-buttons">
            <button type="button" disabled={!!busy} onClick={() => decide(edit, false)}>
              {busy?.id === edit.id && !busy.approve ? "却下中…" : "却下"}
            </button>
            <button type="button" className="primary" disabled={!!busy || !!error} onClick={() => decide(edit, true)}>
              {busy?.id === edit.id && busy.approve ? "保存中…" : create ? "作成を許可" : "上書きを許可"}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

export function WorkspaceFiles({ work, open, changed }: {
  work?: Work
  open: OpenDocument
  changed: (result: Work) => void
}) {
  const [busy, setBusy] = useState<Decision>()
  const [error, setError] = useState("")
  if (!work || (!work.commands && !work.patches)) return null
  async function decide(edit: FileEdit, approve: boolean) {
    if (busy) return
    setBusy({ id: edit.id, approve })
    setError("")
    try {
      const action = !approve ? "discard" : edit.before === null ? "create" : "overwrite"
      changed(await api<Work>("edits/" + edit.id, { action }))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(undefined)
    }
  }
  return (
    <section aria-label="ファイル操作">
      <details>
        <summary>コマンド {work.commands} 回　パッチ {work.patches} 回</summary>
        <small className="coverage">作業フォルダ　{work.roots.join("、") || "一時フォルダのみ"}</small>
      </details>
      {work.edits?.map((edit) => (
        <EditCard key={edit.id} edit={edit} busy={busy} decide={decide} />
      ))}
      {error && <p role="alert" className="chat-error">{error}</p>}
      {work.warnings.map((warning, i) => <p role="alert" key={i}>{warning}</p>)}
      {work.files.map((file) => (
        <div className="created-book" key={file.id}>
          <button {...fileClicks((focus) => open(file, focus))} title={file.name}>
            <FileText />
            <span className="ellipsis">新版を開く　{file.name}</span>
          </button>
          <a href={"/api/docs/" + file.id + "/download"} download title="ダウンロード"
            aria-label={file.name + " をダウンロード"}>
            <Download />
          </a>
        </div>
      ))}
    </section>
  )
}
