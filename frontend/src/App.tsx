import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertCircle, Check, ChevronRight, Download, FileCode2, FileText, FolderOpen, Loader2, RefreshCw, UploadCloud } from 'lucide-react'
import { Button, Checkbox, ConfigProvider, Input, Modal, Select, Tabs, Tag, message } from 'antd'
import Editor from '@monaco-editor/react'
import ReactMarkdown from 'react-markdown'
import WorkspaceFiles from './WorkspaceFiles'
import { api, subscribeEvents } from './services/api'
import type { ArchitectureIR, LocalProject, ProjectFile, Task, TaskEvent } from './types/api'

const { TextArea } = Input

const statusLabels: Record<string, string> = {
  queued: '等待执行', parsing: '解析 PRD', analyzing: '分析需求',
  waiting_scope_approval: '等待范围确认', resuming: '恢复执行',
  designing_architecture: '设计架构', waiting_architecture_approval: '等待架构确认',
  generating: '生成工程', verifying: '构建验证', healing: '修复问题',
  packaging: '打包交付', completed: '已完成', failed: '失败',
}

const stages = ['解析 PRD', '确认范围', '确认架构', '生成代码', '验证交付']

function stageIndex(status: string): number {
  if (status === 'queued' || status === 'parsing' || status === 'analyzing') return 0
  if (status === 'waiting_scope_approval') return 1
  if (status === 'designing_architecture' || status === 'waiting_architecture_approval') return 2
  if (status === 'generating') return 3
  return 4
}

function fileLanguage(path: string): string {
  const extension = path.split('.').pop()?.toLowerCase()
  return ({ts: 'typescript', tsx: 'typescript', js: 'javascript', jsx: 'javascript', py: 'python', json: 'json', md: 'markdown', css: 'css', html: 'html', yml: 'yaml', yaml: 'yaml'} as Record<string, string>)[extension ?? ''] ?? 'plaintext'
}

function App() {
  const [models, setModels] = useState<string[]>([])
  const [selectedModel, setSelectedModel] = useState('')
  const [configured, setConfigured] = useState(false)
  const [tasks, setTasks] = useState<Task[]>([])
  const [projects, setProjects] = useState<LocalProject[]>([])
  const [selectedProject, setSelectedProject] = useState<LocalProject | null>(null)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [task, setTask] = useState<Task | null>(null)
  const [events, setEvents] = useState<TaskEvent[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [folderPickerMode, setFolderPickerMode] = useState<'open' | 'create' | null>(null)
  const [folderSelection, setFolderSelection] = useState<{
    selection_token: string
    path: string
    mode: 'open' | 'create'
  } | null>(null)
  const [folderName, setFolderName] = useState('')
  const [folderError, setFolderError] = useState('')
  const [error, setError] = useState('')
  const [selectedFeatures, setSelectedFeatures] = useState<string[]>([])
  const [scopeNotes, setScopeNotes] = useState('')
  const [architectureText, setArchitectureText] = useState('')
  const [files, setFiles] = useState<ProjectFile[]>([])
  const [selectedFile, setSelectedFile] = useState('')
  const [fileContent, setFileContent] = useState('')
  const [fileError, setFileError] = useState('')
  const [rightTab, setRightTab] = useState('activity')

  const refreshTasks = useCallback(async () => {
    try { setTasks(await api.tasks()) } catch (e) { setError(e instanceof Error ? e.message : '无法加载任务') }
  }, [])

  const refreshProjects = useCallback(async () => {
    try { setProjects(await api.projects()) } catch (e) { setError(e instanceof Error ? e.message : '无法加载项目') }
  }, [])

  const refreshTask = useCallback(async (id: string) => {
    try { setTask(await api.task(id)) } catch (e) { setError(e instanceof Error ? e.message : '无法加载任务') }
  }, [])

  const refreshModels = useCallback(async (refresh = false) => {
    try {
      setError('')
      const result = await api.models(refresh)
      setModels(result.models)
      setSelectedModel((current) => current && result.models.includes(current) ? current : (result.models[0] ?? ''))
    } catch (e) { setError(e instanceof Error ? e.message : '无法加载模型') }
  }, [])

  useEffect(() => {
    void refreshTasks()
    void refreshProjects()
    void refreshModels()
    void api.llmStatus().then((result) => setConfigured(result.configured)).catch(() => setConfigured(false))
  }, [refreshTasks, refreshProjects, refreshModels])

  async function chooseProjectFolder(mode: 'open' | 'create') {
    setFolderPickerMode(mode); setError('')
    try {
      const selection = await api.selectFolder(mode)
      if (!selection) return
      setFolderSelection({...selection, mode})
      setFolderName('')
      setFolderError('')
    } catch (e) {
      setError(e instanceof Error ? e.message : '选择项目文件夹失败')
    } finally {
      setFolderPickerMode(null)
    }
  }

  async function confirmProjectFolder() {
    if (!folderSelection || busy) return
    setBusy(true); setFolderError('')
    try {
      const name = folderSelection.mode === 'create' ? folderName.trim() : undefined
      const project = await api.bindProject(folderSelection.selection_token, name)
      selectProject(project)
      setFolderSelection(null)
      await refreshProjects()
    } catch (e) {
      setFolderError(e instanceof Error ? e.message : '保存项目文件夹失败')
    } finally {
      setBusy(false)
    }
  }

  function selectProject(project: LocalProject) {
    setSelectedProject(project)
    setRightTab('workspace')
  }

  useEffect(() => {
    if (!activeId) { setTask(null); setEvents([]); return }
    setEvents([])
    setSelectedFile('')
    void refreshTask(activeId)
    const close = subscribeEvents(activeId, (event) => {
      setEvents((previous) => previous.some((item) => item.id === event.id) ? previous : [...previous, event].slice(-500))
      if (event.event_type !== 'log') {
        void refreshTask(activeId)
        void refreshTasks()
      }
    })
    return close
  }, [activeId, refreshTask, refreshTasks])

  useEffect(() => {
    if (!task) return
    const allIds = task.snapshot.analyzed?.modules.flatMap((module) => module.features.map((feature) => feature.id)) ?? []
    if (task.status === 'waiting_scope_approval') setSelectedFeatures(allIds)
    if (task.status === 'waiting_architecture_approval' && task.snapshot.architecture_ir) {
      setArchitectureText(JSON.stringify(task.snapshot.architecture_ir, null, 2))
    }
  }, [task?.id, task?.status])

  useEffect(() => {
    if (!activeId || !task || !['generating', 'verifying', 'healing', 'packaging', 'completed'].includes(task.status)) return
    const refresh = () => { void api.files(activeId).then((result) => setFiles(result.files)).catch(() => setFiles([])) }
    refresh()
    const timer = window.setInterval(refresh, 3000)
    return () => window.clearInterval(timer)
  }, [activeId, task?.status])

  const featureCount = useMemo(() => task?.snapshot.analyzed?.modules.reduce((sum, module) => sum + module.features.length, 0) ?? 0, [task])

  async function createTask() {
    if (!selectedModel || (!file && !text.trim())) { setError('请选择模型并上传 PRD 或输入需求'); return }
    setBusy(true); setError('')
    try {
      const result = await api.create(selectedModel, file, text)
      setActiveId(result.task_id)
      setFile(null); setText('')
      await refreshTasks()
      message.success('任务已创建')
    } catch (e) { setError(e instanceof Error ? e.message : '创建任务失败') }
    finally { setBusy(false) }
  }

  async function approveScope() {
    if (!activeId || !selectedFeatures.length) { setError('至少保留一项功能'); return }
    setBusy(true); setError('')
    try {
      await api.approveScope(activeId, selectedFeatures, scopeNotes)
      await refreshTask(activeId)
      message.success('范围已确认')
    } catch (e) { setError(e instanceof Error ? e.message : '确认失败') }
    finally { setBusy(false) }
  }

  async function approveArchitecture() {
    if (!activeId) return
    setBusy(true); setError('')
    try {
      const parsed: unknown = JSON.parse(architectureText)
      if (typeof parsed !== 'object' || parsed === null || !('chosen_stack' in parsed)) throw new Error('架构 JSON 缺少技术栈')
      await api.approveArchitecture(activeId, parsed as ArchitectureIR)
      await refreshTask(activeId)
      message.success('架构已确认，开始生成')
    } catch (e) { setError(e instanceof Error ? e.message : '架构格式无效') }
    finally { setBusy(false) }
  }

  async function openFile(path: string) {
    if (!activeId) return
    setSelectedFile(path); setFileError(''); setRightTab('files')
    try { setFileContent((await api.file(activeId, path)).content) }
    catch (e) { setFileContent(''); setFileError(e instanceof Error ? e.message : '无法预览文件') }
  }

  const modules = task?.snapshot.analyzed?.modules ?? []
  const current = task ? stageIndex(task.status) : 0

  return <ConfigProvider theme={{token: {colorPrimary: '#117c82', borderRadius: 8, fontFamily: '"Noto Sans SC", "Microsoft YaHei", sans-serif'}}}>
    <Modal
      open={folderSelection !== null}
      title={folderSelection?.mode === 'create' ? '创建项目文件夹' : '确认工作目录'}
      okText={folderSelection?.mode === 'create' ? '创建项目' : '打开项目'}
      cancelText="取消"
      confirmLoading={busy}
      okButtonProps={{disabled: folderSelection?.mode === 'create' && !folderName.trim()}}
      onOk={() => void confirmProjectFolder()}
      onCancel={() => { if (!busy) setFolderSelection(null) }}
    >
      {folderSelection && <>
        <p>{folderSelection.mode === 'create' ? '保存位置' : '所选工作目录'}</p>
        <p style={{overflowWrap: 'anywhere'}}><code>{folderSelection.path}</code></p>
        {folderSelection.mode === 'create' && <Input
          aria-label="项目文件夹名称"
          placeholder="输入项目文件夹名称"
          value={folderName}
          maxLength={120}
          onChange={(event) => setFolderName(event.target.value)}
          onPressEnter={() => { if (folderName.trim()) void confirmProjectFolder() }}
        />}
        {folderError && <p role="alert">{folderError}</p>}
      </>}
    </Modal>
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark">P</div><div><strong>PRD Agent</strong><small>软件生成工作台</small></div></div>
        <div className="sidebar-section-title">工作区</div>
        <div className="project-picker">
          <Button block icon={<FolderOpen size={16}/>} loading={folderPickerMode === 'open'} disabled={busy || folderPickerMode !== null} onClick={() => void chooseProjectFolder('open')}>打开已有项目文件夹</Button>
          <Button block loading={folderPickerMode === 'create'} disabled={busy || folderPickerMode !== null} onClick={() => void chooseProjectFolder('create')}>选择位置并创建项目</Button>
          {folderPickerMode && <small role="status">请在 Windows 文件夹选择窗口中{folderPickerMode === 'create' ? '选择保存位置' : '选择项目目录'}，或取消选择。</small>}
          {selectedProject && <small title={selectedProject.root_path}>{selectedProject.name} · {selectedProject.root_path}</small>}
          {projects.map((project) => <button key={project.id} className="project-link" aria-pressed={selectedProject?.id === project.id} title={project.root_path} onClick={() => selectProject(project)}>{project.available ? '📁' : '⚠'} {project.name}</button>)}
        </div>
        <button className={`nav-create ${activeId === null ? 'active' : ''}`} onClick={() => setActiveId(null)}><UploadCloud size={17}/> 新建任务</button>
        <div className="sidebar-section-title history-title">历史任务 <span>{tasks.length}</span></div>
        <div className="task-list">{tasks.map((item) => <button key={item.id} className={`task-link ${activeId === item.id ? 'active' : ''}`} onClick={() => setActiveId(item.id)}><FileText size={17}/><span><strong>{item.title}</strong><small>{statusLabels[item.status] ?? item.status} · {new Date(item.created_at).toLocaleDateString('zh-CN')}</small></span><ChevronRight size={14}/></button>)}</div>
        <div className="sidebar-footer"><span className={`connection-dot ${configured ? 'on' : ''}`}/>{configured ? '模型代理已配置' : '模型代理未配置'}</div>
      </aside>

      <main className="main-column">
        <header className="topbar"><div className="breadcrumb">工作台 <ChevronRight size={14}/> {task?.title ?? '新建任务'}</div><div className="model-picker"><span>本次模型</span><Select showSearch value={selectedModel || undefined} onChange={setSelectedModel} options={models.map((model) => ({value: model, label: model}))} placeholder="选择模型" style={{width: 230}} disabled={Boolean(task)}/><Button type="text" icon={<RefreshCw size={15}/>} onClick={() => void refreshModels(true)} aria-label="刷新模型列表"/></div></header>

        <div className="main-content">
          {error && <div className="error-banner"><AlertCircle size={17}/><span>{error}</span><button onClick={() => setError('')}>关闭</button></div>}

          {!task ? <section className="create-view"><div className="intro"><p className="section-kicker">从需求开始</p><h1>把一份 PRD<br/>变成可运行工程</h1><p>上传文档，确认实现范围与架构，随后查看生成和验证过程。</p></div><div className="create-panel"><div className="panel-heading"><span className="panel-number">01</span><div><h2>添加需求</h2><p>支持 DOCX、PDF、Markdown 和 TXT，也可以直接粘贴文本。</p></div></div><label className="upload-zone"><input type="file" accept=".docx,.pdf,.md,.txt" onChange={(event) => {setFile(event.target.files?.[0] ?? null); setText('')}}/><UploadCloud size={28}/><strong>{file ? file.name : '点击选择 PRD 文件'}</strong><span>单个文件不超过 10 MB</span></label><div className="input-divider">或直接输入</div><TextArea rows={6} placeholder="在这里粘贴需求文本…" value={text} onChange={(event) => {setText(event.target.value); if (event.target.value) setFile(null)}}/><div className="create-actions"><span>任务创建后会先进入需求分析。</span><Button type="primary" size="large" loading={busy} onClick={() => void createTask()}>开始解析</Button></div></div></section> : <>
            <div className="task-heading"><div><p className="section-kicker">任务 {task.id.slice(0, 8)}</p><h1>{task.snapshot.analyzed?.title ?? task.title}</h1><p>{task.snapshot.analyzed?.summary ?? task.prd_filename}</p></div><Tag color={task.status === 'completed' ? 'success' : task.status === 'failed' ? 'error' : 'processing'}>{statusLabels[task.status] ?? task.status}</Tag></div>
            <div className="stage-track">{stages.map((stage, index) => <div className={`stage ${index < current ? 'done' : index === current ? 'current' : ''}`} key={stage}><span>{index < current ? <Check size={14}/> : index + 1}</span><strong>{stage}</strong></div>)}</div>

            {task.status === 'waiting_scope_approval' && <section className="review-panel"><div className="review-head"><div><p className="section-kicker">确认点 A</p><h2>选择本次实现范围</h2><p>从 {modules.length} 个模块、{featureCount} 项功能中选择。未选模块被引用的数据会在下一阶段推导占位实体。</p></div><span className="selection-count">已选 {selectedFeatures.length} / {featureCount}</span></div><div className="module-list">{modules.map((module) => {const ids = module.features.map((feature) => feature.id); const count = ids.filter((id) => selectedFeatures.includes(id)).length; return <div className="module-card" key={module.id}><div className="module-title"><Checkbox checked={count === ids.length && ids.length > 0} indeterminate={count > 0 && count < ids.length} onChange={(event) => setSelectedFeatures((previous) => event.target.checked ? [...new Set([...previous, ...ids])] : previous.filter((id) => !ids.includes(id)))}/><div><strong>{module.name}</strong><small>{module.description || module.merged_from.join(' / ')}</small></div><Tag>{count}/{ids.length}</Tag></div><div className="feature-list">{module.features.map((feature) => <label className="feature-item" key={feature.id}><Checkbox checked={selectedFeatures.includes(feature.id)} onChange={(event) => setSelectedFeatures((previous) => event.target.checked ? [...previous, feature.id] : previous.filter((id) => id !== feature.id))}/><span><strong>{feature.name}</strong><small>{feature.description}</small></span><em>{feature.priority}</em></label>)}</div></div>})}</div><div className="review-footer"><TextArea rows={2} value={scopeNotes} onChange={(event) => setScopeNotes(event.target.value)} placeholder="补充本次实现约束（可选）"/><Button type="primary" size="large" loading={busy} onClick={() => void approveScope()}>确认范围并设计架构</Button></div></section>}

            {task.status === 'waiting_architecture_approval' && task.snapshot.architecture_ir && <section className="review-panel"><div className="review-head"><div><p className="section-kicker">确认点 B</p><h2>审阅技术栈与架构</h2><p>确认后将启动 Coding Agent 生成工程。可在下方 JSON 中调整完整架构契约。</p></div></div><div className="stack-grid"><div className="stack-card chosen"><span>推荐方案</span><h3>{task.snapshot.architecture_ir.chosen_stack.name}</h3><p>{task.snapshot.architecture_ir.chosen_stack.reason}</p><div>{task.snapshot.architecture_ir.chosen_stack.frontend} / {task.snapshot.architecture_ir.chosen_stack.backend} / {task.snapshot.architecture_ir.chosen_stack.database}</div></div>{task.snapshot.architecture_ir.alternatives.map((option) => <div className="stack-card" key={option.id}><span>备选方案</span><h3>{option.name}</h3><p>{option.reason}</p><div>{option.available ? '环境可运行' : '当前环境不可用'}</div></div>)}</div><div className="architecture-summary"><div><strong>数据实体</strong><span>{task.snapshot.architecture_ir.entities.length}</span></div><div><strong>接口</strong><span>{task.snapshot.architecture_ir.apis.length}</span></div><div><strong>页面路由</strong><span>{task.snapshot.architecture_ir.routes.length}</span></div><div><strong>占位实体</strong><span>{task.snapshot.stub_entities?.length ?? 0}</span></div></div>{Boolean(task.snapshot.stub_entities?.length) && <div className="stub-note"><strong>跨模块占位</strong><p>{task.snapshot.stub_entities?.map((stub) => stub.name).join('、')}</p></div>}<div className="editor-heading"><strong>架构契约</strong><span>architecture_ir.json · 可编辑</span></div><div className="architecture-editor"><Editor height="430px" language="json" value={architectureText} onChange={(value) => setArchitectureText(value ?? '')} theme="vs-light" options={{minimap: {enabled: false}, fontSize: 13, wordWrap: 'on'}}/></div><div className="review-footer"><span>提交后将进入代码生成与验证。</span><Button type="primary" size="large" loading={busy} onClick={() => void approveArchitecture()}>确认架构并生成</Button></div></section>}

            {!['waiting_scope_approval', 'waiting_architecture_approval'].includes(task.status) && <section className="progress-panel"><div className="progress-icon">{task.status === 'completed' ? <Check size={32}/> : task.status === 'failed' ? <AlertCircle size={32}/> : <Loader2 className="spin" size={32}/>}</div><div><h2>{task.status === 'completed' ? '工程已交付' : task.status === 'failed' ? '任务执行失败' : statusLabels[task.status]}</h2><p>{task.status === 'completed' ? '源码包、追溯矩阵、架构说明与验证报告已就绪。' : task.status === 'failed' ? '请查看右侧执行记录定位失败原因。' : '当前阶段正在执行，进度和日志会持续更新。'}</p>{task.snapshot.deliverable_zip_path && <a className="download-link" href={api.downloadUrl(task.id)}><Download size={17}/> 下载工程与报告</a>}</div></section>}

            {task.snapshot.verification_summary && <section className="verification-panel"><h2>验证结果 <Tag color={task.snapshot.verification_summary.passed ? 'success' : 'error'}>{task.snapshot.verification_summary.passed ? '通过' : '未通过'}</Tag></h2>{task.snapshot.verification_summary.steps.map((step, index) => <div className="verification-step" key={`${step.name}-${index}`}><span className={step.passed ? 'pass' : 'fail'}>{step.passed ? <Check size={14}/> : <AlertCircle size={14}/>}</span><strong>{step.name}</strong><small>{step.detail}</small></div>)}</section>}
          </>}
        </div>
      </main>

      <aside className="inspector"><Tabs activeKey={rightTab} onChange={setRightTab} items={[{key: 'activity', label: '执行记录', children: <div className="activity-list">{events.length ? events.map((event) => <div key={event.id} className="activity-item"><span className={`activity-marker ${event.event_type}`}/><div><small>{new Date(event.created_at).toLocaleTimeString('zh-CN')} · {event.stage}</small><p>{event.message}</p></div></div>) : <div className="empty-inspector"><FileCode2 size={25}/><p>任务启动后，执行记录会显示在这里。</p></div>}</div>}, {key: 'files', label: `工程文件 ${files.length ? `(${files.length})` : ''}`, children: <div className="file-browser">{files.length ? <><div className="file-list">{files.map((item) => <button key={item.path} className={selectedFile === item.path ? 'selected' : ''} onClick={() => void openFile(item.path)}><FileCode2 size={14}/><span>{item.path}</span></button>)}</div>{selectedFile && <div className="file-preview"><div className="preview-title">{selectedFile}</div>{fileError ? <p className="file-error">{fileError}</p> : selectedFile.endsWith('.md') ? <div className="markdown-preview"><ReactMarkdown>{fileContent}</ReactMarkdown></div> : <Editor height="calc(100vh - 390px)" language={fileLanguage(selectedFile)} value={fileContent} theme="vs-light" options={{readOnly: true, minimap: {enabled: false}, fontSize: 12, wordWrap: 'on'}}/>}</div>}</> : <div className="empty-inspector"><FolderOpen size={25}/><p>生成文件后可在这里浏览源码。</p></div>}</div>}, ...(selectedProject ? [{
        key: 'workspace',
        label: '工作区文件',
        children: <WorkspaceFiles key={selectedProject.id} project={selectedProject}/>,
      }] : [])]}/></aside>
    </div>
  </ConfigProvider>
}

export default App
