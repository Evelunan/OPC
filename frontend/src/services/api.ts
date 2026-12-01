import type { ArchitectureIR, Conversation, ConversationMessage, ConversationRun, LocalProject, ProjectFile, RunEvent, Task, TaskEvent, WorkspaceEntry } from '../types/api'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options)
  if (!response.ok) {
    let message = `请求失败 (${response.status})`
    try {
      const body: unknown = await response.json()
      if (typeof body === 'object' && body !== null && 'message' in body && typeof body.message === 'string') {
        message = body.message
      }
    } catch { /* 保留 HTTP 状态提示。 */ }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export const api = {
  conversations: () => request<Conversation[]>('/api/conversations'),
  createConversation: (project_id: string | null) => request<Conversation>(
    '/api/conversations',
    {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({project_id})},
  ),
  deleteConversation: (id: string) => request<{deleted: boolean}>(
    `/api/conversations/${encodeURIComponent(id)}`, {method: 'DELETE'},
  ),
  activeRun: (id: string) => request<ConversationRun | null>(
    `/api/conversations/${encodeURIComponent(id)}/active-run`,
  ),
  conversationMessages: (id: string) => request<ConversationMessage[]>(
    `/api/conversations/${encodeURIComponent(id)}/messages`,
  ),
  latestRun: (id: string) => request<ConversationRun | null>(
    `/api/conversations/${encodeURIComponent(id)}/latest-run`,
  ),
  sendMessage: (id: string, content: string, model: string) => request<{
    message: ConversationMessage; run: ConversationRun
  }>(`/api/conversations/${encodeURIComponent(id)}/messages`, {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({content, model}),
  }),
  run: (id: string) => request<ConversationRun>(`/api/runs/${encodeURIComponent(id)}`),
  runEvents: (id: string) => request<RunEvent[]>(`/api/runs/${encodeURIComponent(id)}/events/history`),
  stopRun: (id: string) => request<ConversationRun>(
    `/api/runs/${encodeURIComponent(id)}/stop`, {method: 'POST'},
  ),
  projects: () => request<LocalProject[]>('/api/projects'),
  selectFolder: (mode: 'open' | 'create') => request<{selection_token: string; path: string} | null>(
    '/api/projects/select-folder',
    { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({mode}) },
  ),
  bindProject: (selection_token: string, name?: string) => request<LocalProject>(
    '/api/projects',
    {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({selection_token, name}),
    },
  ),
  projectFiles: (id: string, path: string) => request<WorkspaceEntry[]>(
    `/api/projects/${encodeURIComponent(id)}/files?path=${encodeURIComponent(path)}`,
  ),
  projectFile: (id: string, path: string) => request<{content: string}>(
    `/api/projects/${encodeURIComponent(id)}/files/content?path=${encodeURIComponent(path)}`,
  ),
  models: (refresh = false) => request<{models: string[]}>(`/api/llm/models?refresh=${refresh}`),
  llmStatus: () => request<{configured: boolean; base_url: string | null; api_key_masked: string | null}>('/api/llm/status'),
  tasks: () => request<Task[]>('/api/tasks'),
  task: (id: string) => request<Task>(`/api/tasks/${encodeURIComponent(id)}`),
  async create(selected_model: string, file: File | null, text: string): Promise<{task_id: string}> {
    const form = new FormData()
    form.append('selected_model', selected_model)
    if (file) form.append('file', file)
    else form.append('text', text)
    return request('/api/tasks', { method: 'POST', body: form })
  },
  approveScope: (id: string, selected_feature_ids: string[], notes: string) => request<{status: string}>(
    `/api/tasks/${encodeURIComponent(id)}/approve-scope`,
    { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({selected_feature_ids, notes}) },
  ),
  approveArchitecture: (id: string, architecture_ir: ArchitectureIR) => request<{status: string}>(
    `/api/tasks/${encodeURIComponent(id)}/approve-architecture`,
    { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({architecture_ir}) },
  ),
  files: (id: string) => request<{files: ProjectFile[]}>(`/api/tasks/${encodeURIComponent(id)}/files`),
  file: (id: string, path: string) => request<{content: string; truncated: boolean}>(
    `/api/tasks/${encodeURIComponent(id)}/files/content?path=${encodeURIComponent(path)}`,
  ),
  downloadUrl: (id: string) => `/api/tasks/${encodeURIComponent(id)}/download`,
}

export function subscribeEvents(id: string, onEvent: (event: TaskEvent) => void): () => void {
  let last = 0
  const source = new EventSource(`/api/tasks/${encodeURIComponent(id)}/events`)
  for (const name of ['stage_changed', 'log', 'gate_waiting', 'completed', 'failed']) {
    source.addEventListener(name, (event) => {
      const parsed = JSON.parse((event as MessageEvent<string>).data) as TaskEvent
      if (parsed.id <= last) return
      last = parsed.id
      onEvent(parsed)
    })
  }
  return () => source.close()
}
