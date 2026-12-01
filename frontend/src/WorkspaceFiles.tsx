import { useEffect, useState } from 'react'
import { ArrowUp, FileText, Folder, RefreshCw } from 'lucide-react'
import Editor from '@monaco-editor/react'
import { api } from './services/api'
import type { LocalProject, WorkspaceEntry } from './types/api'

type LoadResult<T> = {value: T} | {error: string}

export default function WorkspaceFiles({project}: {project: LocalProject}) {
  const [directory, setDirectory] = useState('')
  const [selectedFile, setSelectedFile] = useState('')
  const [listing, setListing] = useState<LoadResult<WorkspaceEntry[]> | null>(null)
  const [preview, setPreview] = useState<LoadResult<string> | null>(null)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    let current = true
    void api.projectFiles(project.id, directory).then(
      (value) => { if (current) setListing({value}) },
      (error: Error) => { if (current) setListing({error: error.message}) },
    )
    return () => { current = false }
  }, [project.id, directory, revision])

  useEffect(() => {
    if (!selectedFile) return
    let current = true
    void api.projectFile(project.id, selectedFile).then(
      (result) => { if (current) setPreview({value: result.content}) },
      (error: Error) => { if (current) setPreview({error: error.message}) },
    )
    return () => { current = false }
  }, [project.id, selectedFile, revision])

  function openDirectory(path: string) {
    if (path === directory) return
    setDirectory(path)
    setListing(null)
    setSelectedFile('')
    setPreview(null)
  }

  function openEntry(entry: WorkspaceEntry) {
    if (entry.is_directory) {
      openDirectory(entry.path)
    } else if (entry.path !== selectedFile) {
      setSelectedFile(entry.path)
      setPreview(null)
    }
  }

  return <div className="file-browser">
    <div className="workspace-heading"><span>当前目录</span><button aria-label="刷新项目文件" title="刷新项目文件" onClick={() => { setListing(null); setRevision((value) => value + 1) }}><RefreshCw size={15}/></button></div>
    <div className="workspace-path" title={project.root_path}>{[project.root_path, directory.replaceAll('/', '\\')].filter(Boolean).join('\\')}</div>
    <div className="file-list">
      {directory && <button onClick={() => openDirectory(directory.split('/').slice(0, -1).join('/'))}>
        <ArrowUp size={14}/><span>返回上一级</span>
      </button>}
      {!listing ? <p role="status">正在读取目录…</p> : 'error' in listing
        ? <p className="file-error" role="alert">{listing.error}</p>
        : listing.value.length === 0 ? <p>此目录为空。</p>
          : listing.value.map((entry) => <button key={entry.path} title={entry.name}
            className={selectedFile === entry.path ? 'selected' : ''}
            onClick={() => openEntry(entry)}
          >
            {entry.is_directory ? <Folder size={14}/> : <FileText size={14}/>}
            <span>{entry.name}</span>
          </button>)}
    </div>
    {selectedFile && <div className="file-preview">
      <div className="preview-title" title={selectedFile}>{selectedFile}</div>
      {!preview ? <p role="status">正在读取文件…</p> : 'error' in preview
        ? <p className="file-error" role="alert">{preview.error}</p>
        : <Editor height="min(42vh, 430px)" path={selectedFile} value={preview.value} theme="vs-light" options={{readOnly: true, minimap: {enabled: false}, fontSize: 12, wordWrap: 'on', scrollBeyondLastLine: false}}/>}
    </div>}
  </div>
}
