import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, Bot, ChevronRight, CircleStop, FileClock, Folder, FolderOpen, FolderPlus, Loader2, MessageSquare, Plus, RefreshCw, Send, Trash2, UserRound } from 'lucide-react'
import { Button, ConfigProvider, Input, Modal, Select } from 'antd'
import ReactMarkdown from 'react-markdown'
import LegacyTasks from './LegacyTasks'
import WorkspaceFiles from './WorkspaceFiles'
import { api } from './services/api'
import type { Conversation, ConversationMessage, ConversationRun, LocalProject, RunEvent } from './types/api'

const { TextArea } = Input
type FolderMode = 'open' | 'create'
type FolderSelection = {selection_token: string; path: string; mode: FolderMode}

function errorText(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback
}

function App() {
  const [projects, setProjects] = useState<LocalProject[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [projectId, setProjectId] = useState<string | null>(null)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [run, setRun] = useState<ConversationRun | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [draft, setDraft] = useState('')
  const [models, setModels] = useState<string[]>([])
  const [model, setModel] = useState('')
  const [configured, setConfigured] = useState(false)
  const [busy, setBusy] = useState(false)
  const [folderPickerMode, setFolderPickerMode] = useState<FolderMode | null>(null)
  const [folderSelection, setFolderSelection] = useState<FolderSelection | null>(null)
  const [folderName, setFolderName] = useState('')
  const [folderError, setFolderError] = useState('')
  const [error, setError] = useState('')
  const [inspectorTab, setInspectorTab] = useState<'files' | 'activity'>('files')
  const [legacy, setLegacy] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null)
  const [deleting, setDeleting] = useState(false)
  const selectionRef = useRef<string | null>(null)
  const runRequestRef = useRef(0)

  const selectedProject = useMemo(() => projects.find((item) => item.id === projectId) ?? null, [projects, projectId])
  const selectedConversation = useMemo(() => conversations.find((item) => item.id === conversationId) ?? null, [conversations, conversationId])
  const independentConversations = conversations.filter((item) => item.project_id === null)
  const projectConversations = conversations.filter((item) => item.project_id === projectId)
  const running = run?.status === 'running' && run.conversation_id === conversationId

  const refreshProjects = useCallback(async () => setProjects(await api.projects()), [])
  const refreshConversations = useCallback(async () => setConversations(await api.conversations()), [])
  const refreshModels = useCallback(async (refresh = false) => {
    try {
      const result = await api.models(refresh)
      setModels(result.models)
      setModel((current) => current && result.models.includes(current) ? current : (result.models[0] ?? ''))
    } catch (cause) { setError(errorText(cause, '无法加载模型列表')) }
  }, [])

  useEffect(() => {
    void Promise.all([refreshProjects(), refreshConversations()]).catch((cause) => setError(errorText(cause, '无法加载工作台')))
    void refreshModels()
    void api.llmStatus().then((result) => setConfigured(result.configured)).catch(() => setConfigured(false))
  }, [refreshProjects, refreshConversations, refreshModels])

  useEffect(() => {
    const requestId = ++runRequestRef.current
    setMessages([]); setRun(null); setEvents([])
    if (!conversationId) return
    let current = true
    void Promise.all([api.conversationMessages(conversationId), api.latestRun(conversationId)]).then(
      ([history, latest]) => {
        if (!current || requestId !== runRequestRef.current) return
        setMessages(history)
        setRun(latest)
        if (latest) void api.runEvents(latest.id).then((items) => {
          if (current && requestId === runRequestRef.current) setEvents(items)
        })
      },
      (cause) => { if (current) setError(errorText(cause, '无法读取对话')) },
    )
    return () => { current = false }
  }, [conversationId])

  useEffect(() => {
    if (!run || run.status !== 'running' || run.conversation_id !== conversationId) return
    const source = new EventSource(`/api/runs/${encodeURIComponent(run.id)}/events`)
    let closed = false
    const onEvent = (event: Event) => {
      const item = JSON.parse((event as MessageEvent<string>).data) as RunEvent
      setEvents((previous) => previous.some((entry) => entry.id === item.id) ? previous : [...previous, item])
      if (['completed', 'failed', 'stopped'].includes(item.event_type)) {
        closed = true
        source.close()
        void Promise.all([api.run(run.id), api.conversationMessages(run.conversation_id), refreshConversations()]).then(
          ([latest, history]) => {
            if (selectionRef.current === run.conversation_id) {
              setRun(latest); setMessages(history)
            }
          },
          (cause) => setError(errorText(cause, '无法更新运行结果')),
        )
      }
    }
    for (const type of ['agent', 'tool', 'log', 'error', 'completed', 'failed', 'stopped']) source.addEventListener(type, onEvent)
    source.onerror = () => {
      if (!closed) void api.run(run.id).then((latest) => {
        if (latest.status !== 'running') {
          source.close()
          if (selectionRef.current === run.conversation_id) {
            setRun(latest)
            void api.conversationMessages(run.conversation_id).then((history) => {
              if (selectionRef.current === run.conversation_id) setMessages(history)
            })
          }
        }
      }).catch(() => undefined)
    }
    return () => source.close()
  }, [run?.id, run?.status, conversationId, refreshConversations])

  function openProject(project: LocalProject) {
    selectionRef.current = null
    setProjectId(project.id)
    setConversationId(null)
    setInspectorTab('files')
    setError('')
  }

  function openConversation(item: Conversation) {
    selectionRef.current = item.id
    setProjectId(item.project_id)
    setConversationId(item.id)
    setInspectorTab(item.project_id ? 'files' : 'activity')
    setError('')
  }

  async function newConversation(targetProjectId: string | null) {
    if (busy) return
    setBusy(true); setError('')
    try {
      const item = await api.createConversation(targetProjectId)
      await refreshConversations()
      openConversation(item)
    } catch (cause) { setError(errorText(cause, '无法创建对话')) }
    finally { setBusy(false) }
  }

  async function chooseFolder(mode: FolderMode) {
    setFolderPickerMode(mode); setError('')
    try {
      const selection = await api.selectFolder(mode)
      if (selection) {
        setFolderSelection({...selection, mode})
        setFolderName('')
        setFolderError('')
      }
    } catch (cause) { setError(errorText(cause, '无法选择文件夹')) }
    finally { setFolderPickerMode(null) }
  }

  async function confirmFolder() {
    if (!folderSelection || busy) return
    setBusy(true); setFolderError('')
    try {
      const project = await api.bindProject(
        folderSelection.selection_token,
        folderSelection.mode === 'create' ? folderName.trim() : undefined,
      )
      await refreshProjects()
      openProject(project)
      setFolderSelection(null)
    } catch (cause) { setFolderError(errorText(cause, '无法保存项目')) }
    finally { setBusy(false) }
  }

  async function sendMessage() {
    if (!conversationId || !draft.trim() || running || busy) return
    if (!model) { setError('请先选择模型'); return }
    setBusy(true); setError('')
    const targetId = conversationId
    try {
      const result = await api.sendMessage(targetId, draft.trim(), model)
      if (selectionRef.current === targetId) {
        ++runRequestRef.current
        setMessages((previous) => [...previous, result.message])
        setRun(result.run)
        setEvents([])
        setDraft('')
        setInspectorTab('activity')
      }
      await refreshConversations()
    } catch (cause) { setError(errorText(cause, '消息发送失败')) }
    finally { setBusy(false) }
  }

  async function stopRun() {
    if (!run || run.status !== 'running') return
    try { setRun(await api.stopRun(run.id)) }
    catch (cause) { setError(errorText(cause, '无法停止执行')) }
  }

  async function confirmDelete() {
    if (!deleteTarget || deleting) return
    setDeleting(true); setError('')
    try {
      const active = await api.activeRun(deleteTarget.id)
      if (active) await api.stopRun(active.id)
      await api.deleteConversation(deleteTarget.id)
      setConversations((previous) => previous.filter((item) => item.id !== deleteTarget.id))
      if (selectionRef.current === deleteTarget.id) {
        selectionRef.current = null
        ++runRequestRef.current
        setConversationId(null)
        setProjectId(deleteTarget.project_id)
        setMessages([]); setRun(null); setEvents([]); setDraft('')
        setInspectorTab('files')
      }
      setDeleteTarget(null)
    } catch (cause) { setError(errorText(cause, '无法删除对话')); setDeleteTarget(null) }
    finally { setDeleting(false) }
  }

  function conversationNavItem(item: Conversation, standalone = false) {
    return <div key={item.id} className={`workbench-conversation-row ${standalone ? 'standalone' : ''}`}>
      <button className={`workbench-conversation ${item.id === conversationId ? 'active' : ''}`} aria-current={item.id === conversationId ? 'page' : undefined} onClick={() => openConversation(item)}><MessageSquare size={15}/><span>{item.title}</span></button>
      <button className="workbench-delete-chat" aria-label={`删除对话：${item.title}`} title="删除对话" onClick={() => setDeleteTarget(item)}><Trash2 size={15}/></button>
    </div>
  }

  if (legacy) return <LegacyTasks onBack={() => setLegacy(false)}/>

  return <ConfigProvider theme={{token: {colorPrimary: '#117c82', borderRadius: 9, fontFamily: '"DM Sans", "Noto Sans SC", "Microsoft YaHei", sans-serif'}}}>
    <Modal
      open={folderSelection !== null}
      title={folderSelection?.mode === 'create' ? '确认创建项目' : '确认打开项目'}
      okText={folderSelection?.mode === 'create' ? '创建项目' : '打开项目'}
      cancelText="取消"
      confirmLoading={busy}
      okButtonProps={{disabled: folderSelection?.mode === 'create' && !folderName.trim()}}
      onOk={() => void confirmFolder()}
      onCancel={() => { if (!busy) setFolderSelection(null) }}
    >
      {folderSelection && <div className="folder-confirm">
        {folderSelection.mode === 'create' && <label>项目文件夹名称
          <Input value={folderName} maxLength={120} placeholder="例如：我的应用"
            onChange={(event) => setFolderName(event.target.value)}
            onPressEnter={() => { if (folderName.trim()) void confirmFolder() }}/>
        </label>}
        <span>实际工作目录</span>
        <code>{folderSelection.path}{folderSelection.mode === 'create' && folderName.trim() ? `\\${folderName.trim()}` : ''}</code>
        <p>确认后，项目对话可以读取和修改此目录中的文件。已有文件和 Git 改动会保留。</p>
        {folderError && <p className="inline-error" role="alert">{folderError}</p>}
      </div>}
    </Modal>
    <Modal
      open={deleteTarget !== null}
      title="删除对话"
      okText="删除对话"
      okButtonProps={{danger: true}}
      cancelText="取消"
      confirmLoading={deleting}
      onOk={() => void confirmDelete()}
      onCancel={() => { if (!deleting) setDeleteTarget(null) }}
    >
      <p>确定删除“{deleteTarget?.title}”吗？消息和运行记录将永久删除。若正在运行，会先停止运行。项目文件夹及其中的文件不会被删除。</p>
    </Modal>

    <div className="workbench-shell">
      <aside className="workbench-sidebar">
        <button className="workbench-brand" onClick={() => { selectionRef.current = null; setProjectId(null); setConversationId(null) }} aria-label="返回工作台首页">
          <span className="brand-mark">O</span><span><strong>OPC</strong><small>软件开发工作台</small></span>
        </button>
        <button className="workbench-new" onClick={() => void newConversation(null)} disabled={busy}><Plus size={18}/> 新建独立对话</button>
        <div className="workbench-section-title"><span>项目</span><span>{projects.length}</span></div>
        <div className="workbench-project-actions">
          <button onClick={() => void chooseFolder('open')} disabled={busy || folderPickerMode !== null}><FolderOpen size={16}/> 打开文件夹</button>
          <button onClick={() => void chooseFolder('create')} disabled={busy || folderPickerMode !== null}><FolderPlus size={16}/> 创建项目</button>
        </div>
        {folderPickerMode && <p className="picker-status" role="status">请在 Windows 文件夹选择窗口中选择{folderPickerMode === 'create' ? '保存位置' : '项目目录'}…</p>}
        <nav className="workbench-nav" aria-label="项目与对话">
          {projects.map((project) => <div key={project.id}>
            <button className={`workbench-project ${project.id === projectId ? 'active' : ''}`} aria-current={project.id === projectId && !conversationId ? 'page' : undefined} onClick={() => openProject(project)} title={project.root_path}>
              {project.available ? <Folder size={17}/> : <AlertCircle size={17}/>}
              <span><strong>{project.name}</strong><small>{project.available ? project.root_path : '目录不可访问'}</small></span>
            </button>
            {project.id === projectId && <div className="workbench-conversations">
              <button className="workbench-add-chat" onClick={() => void newConversation(project.id)} disabled={!project.available || busy}><Plus size={15}/> 新建项目对话</button>
              {projectConversations.map((item) => conversationNavItem(item))}
            </div>}
          </div>)}
          <div className="workbench-section-title"><span>独立对话</span><span>{independentConversations.length}</span></div>
          {independentConversations.map((item) => conversationNavItem(item, true))}
        </nav>
        <div className="workbench-sidebar-footer"><span className={`connection-dot ${configured ? 'on' : ''}`}/>{configured ? '模型代理已连接' : '模型代理未配置'}<button onClick={() => setLegacy(true)}>历史 PRD 任务 <ChevronRight size={14}/></button></div>
      </aside>

      <main className="workbench-main">
        <header className="workbench-topbar">
          <div className="workbench-breadcrumb"><span>工作台</span><ChevronRight size={14}/><strong>{selectedConversation?.title ?? selectedProject?.name ?? '开始'}</strong></div>
          <div className="workbench-model"><span>模型</span><Select showSearch value={model || undefined} onChange={setModel} options={models.map((item) => ({value: item, label: item}))} placeholder="选择模型" disabled={running}/><Button type="text" icon={<RefreshCw size={16}/>} aria-label="刷新模型列表" onClick={() => void refreshModels(true)}/></div>
        </header>
        {error && <div className="workbench-error" role="alert"><AlertCircle size={17}/><span>{error}</span><button onClick={() => setError('')}>关闭</button></div>}

        {selectedConversation ? <div className="conversation-layout">
          <div className="conversation-header"><p className="section-kicker">{selectedProject ? '项目对话' : '独立对话'}</p><h1>{selectedConversation.title}</h1>{selectedProject && <p className="conversation-path" title={selectedProject.root_path}>{selectedProject.root_path}</p>}</div>
          <div className="message-list" aria-live="polite">
            {messages.length === 0 && <div className="conversation-empty"><Bot size={30}/><h2>{selectedProject ? '在这个项目中开始开发' : '从一个想法开始'}</h2><p>{selectedProject ? '描述想实现或修改的内容。Agent 会先查看当前工程，再在该目录中工作。' : '可以直接讨论需求、方案或问题；之后也可以打开项目继续开发。'}</p></div>}
            {messages.map((item) => <article className={`message ${item.role}`} key={item.id}><div className="message-avatar">{item.role === 'user' ? <UserRound size={17}/> : <Bot size={17}/>}</div><div><div className="message-meta">{item.role === 'user' ? '你' : 'Agent'} <time>{new Date(item.created_at).toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit'})}</time></div><div className="message-body"><ReactMarkdown>{item.content}</ReactMarkdown></div></div></article>)}
            {running && <div className="running-indicator" role="status"><Loader2 size={16} className="spin"/> Agent 正在处理…</div>}
          </div>
          <div className="composer"><TextArea value={draft} onChange={(event) => setDraft(event.target.value)} autoSize={{minRows: 2, maxRows: 7}} placeholder={selectedProject ? '描述要在当前项目中完成的工作…' : '输入需求或问题…'} disabled={running || Boolean(selectedProject && !selectedProject.available)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void sendMessage() } }}/><div className="composer-footer"><span>Enter 发送 · Shift + Enter 换行</span>{running ? <Button icon={<CircleStop size={16}/>} onClick={() => void stopRun()}>停止</Button> : <Button type="primary" icon={<Send size={16}/>} loading={busy} disabled={!draft.trim() || !model} onClick={() => void sendMessage()}>发送</Button>}</div></div>
        </div> : selectedProject ? <div className="workbench-home"><p className="section-kicker">当前项目</p><h1>{selectedProject.name}</h1><p className="home-description">项目对话共享此文件夹的当前工程。每个对话保留自己的消息和运行记录。</p><div className="home-path"><Folder size={18}/><code>{selectedProject.root_path}</code></div>{!selectedProject.available && <p className="inline-error">项目文件夹已移动或无法访问，请重新选择目录。</p>}<div className="home-actions"><Button type="primary" size="large" icon={<Plus size={18}/>} disabled={!selectedProject.available} onClick={() => void newConversation(selectedProject.id)}>新建项目对话</Button><span>可在右侧浏览当前文件</span></div>{projectConversations.length > 0 && <div className="home-recent"><h2>项目对话</h2>{projectConversations.map((item) => <div className="home-recent-row" key={item.id}><button onClick={() => openConversation(item)}><MessageSquare size={17}/><span>{item.title}</span><ChevronRight size={16}/></button><button className="home-delete-chat" aria-label={`删除对话：${item.title}`} title="删除对话" onClick={() => setDeleteTarget(item)}><Trash2 size={16}/></button></div>)}</div>}</div> : <div className="workbench-home"><p className="section-kicker">对话式软件开发</p><h1>从想法开始，<br/>在项目中持续开发。</h1><p className="home-description">先发起独立对话，或打开一个已有文件夹。项目对话会在你选择的目录中读取、修改并验证工程。</p><div className="start-options"><button onClick={() => void newConversation(null)}><MessageSquare size={23}/><strong>新建独立对话</strong><span>讨论想法、需求或技术方案</span><ChevronRight size={17}/></button><button onClick={() => void chooseFolder('open')}><FolderOpen size={23}/><strong>打开已有项目</strong><span>选择本机文件夹，继续开发</span><ChevronRight size={17}/></button><button onClick={() => void chooseFolder('create')}><FolderPlus size={23}/><strong>创建项目</strong><span>选择保存位置并创建文件夹</span><ChevronRight size={17}/></button></div></div>}
      </main>

      <aside className="workbench-inspector"><div className="inspector-tabs"><button className={inspectorTab === 'files' ? 'active' : ''} onClick={() => setInspectorTab('files')}>项目文件</button><button className={inspectorTab === 'activity' ? 'active' : ''} onClick={() => setInspectorTab('activity')}>运行记录</button></div>{inspectorTab === 'files' ? selectedProject ? <WorkspaceFiles key={selectedProject.id} project={selectedProject}/> : <div className="inspector-empty"><Folder size={26}/><p>选择项目后可浏览其文件。</p></div> : <div className="run-events">{run && <div className="run-summary"><FileClock size={17}/><span>{run.status === 'running' ? '正在运行' : run.status === 'completed' ? '已完成' : run.status === 'stopped' ? '已停止' : run.status === 'interrupted' ? '已中断' : '运行失败'}</span><small>{run.model}</small></div>}{events.length ? events.map((item) => <div className={`run-event ${item.event_type}`} key={item.id}><span className="run-event-dot"/><div><small>{new Date(item.created_at).toLocaleTimeString('zh-CN')} · {item.event_type === 'tool' ? '工具' : item.event_type === 'agent' ? 'Agent' : '状态'}</small><p>{item.message}</p></div></div>) : <div className="inspector-empty"><FileClock size={26}/><p>发送消息后，执行记录会显示在这里。</p></div>}</div>}</aside>
    </div>
  </ConfigProvider>
}

export default App
