import { Download, FileText } from "lucide-react"
import type { Work } from "./api"
import { fileClicks, type OpenDocument } from "./DocumentTabs"

export const workspaceNote =
  "Codex はシェルで同期元と追加の作業フォルダ内を直接編集できます。ファイルのパスやコマンドの出力もモデルに送ります。回答を中止しても書き込み済みの変更は残ります。"

export function WorkspaceFiles({ work, open }: { work?: Work; open: OpenDocument }) {
  if (!work || (!work.commands && !work.patches)) return null
  return (
    <section aria-label="ファイル操作">
      <details>
        <summary>コマンド {work.commands} 回　パッチ {work.patches} 回</summary>
        <small className="coverage">書き込み範囲　{work.roots.join("、") || "一時フォルダのみ"}</small>
      </details>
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
