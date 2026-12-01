import { useEffect, useState } from 'react'
import { ArrowUp, FileText, Folder } from 'lucide-react'
import { api } from './services/api'
import type { LocalProject, WorkspaceEntry } from './types/api'

type LoadResult<T> = {value: T} | {error: string}

export default function WorkspaceFiles({project}: {project: LocalProject}) {
  const [directory, setDirectory] = useState('')
  const [selectedFile, setSelectedFile] = useState('')
  const [listing, setListing] = useState<LoadResult<WorkspaceEntry[]> | null>(null)
  const [preview, setPreview] = useState<LoadResult<string> | null>(null)

  useEffect(() => {
    let current = true
    void api.projectFiles(project.id, directory).then(
      (value) => { if (current) setListing({value}) },
      (error: Error) => { if (current) setListing({error: error.message}) },
    )
    return () => { current = false }
  }, [project.id, directory])

  useEffect(() => {
    if (!selectedFile) return
    let current = true
    void api.projectFile(project.id, selectedFile).then(
      (result) => { if (current) setPreview({value: result.content}) },
      (error: Error) => { if (current) setPreview({error: error.message}) },
    )
    return () => { current = false }
  }, [project.id, selectedFile])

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
    <div className="workspace-path">{[project.root_path, directory.replaceAll('/', '\\')].filter(Boolean).join('\\')}</div>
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
        : <pre className="workspace-preview">{preview.value}</pre>}
    </div>}
  </div>
}
