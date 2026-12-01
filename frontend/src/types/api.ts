export type TaskStatus =
  | 'queued' | 'parsing' | 'analyzing' | 'waiting_scope_approval' | 'resuming'
  | 'designing_architecture' | 'waiting_architecture_approval' | 'generating'
  | 'verifying' | 'healing' | 'packaging' | 'completed' | 'failed'

export interface FeatureSpec {
  id: string
  name: string
  description: string
  priority: 'P0' | 'P1' | 'P2'
  referenced_entities: string[]
  source_excerpt: string
}

export interface ModuleSpec {
  id: string
  name: string
  description: string
  features: FeatureSpec[]
  owned_entities: string[]
  merged_from: string[]
}

export interface AnalyzedPRD {
  title: string
  summary: string
  roles: string[]
  modules: ModuleSpec[]
  explicit_constraints: string[]
}

export interface StubEntitySpec {
  name: string
  source_module_id: string
  required_by_feature_ids: string[]
  fields: string[]
  seed_count: number
}

export interface TechOption {
  id: string
  name: string
  frontend: string
  backend: string
  database: string
  reason: string
  available: boolean
}

export interface ArchitectureIR {
  project_name: string
  application_type: string
  chosen_stack: TechOption
  alternatives: TechOption[]
  roles: string[]
  modules: ModuleSpec[]
  entities: Array<{name: string; fields: string[]; relationships: string[]; is_stub: boolean}>
  apis: Array<{method: string; path: string; purpose: string; roles: string[]}>
  routes: Array<{path: string; title: string; roles: string[]}>
  build_commands: Array<{args: string[]; cwd: string; timeout_seconds: number}>
  start_command: {args: string[]; cwd: string; timeout_seconds: number}
  healthcheck_path: string
  smoke_tests: Array<{method: string; path: string; expected_status: number; json_body: Record<string, string>; token_from: string | null; save_token_as: string | null}>
  seed_accounts: Array<Record<string, string>>
  notes: string
}

export interface TaskSnapshot {
  analyzed?: AnalyzedPRD
  approved_modules?: ModuleSpec[]
  stub_entities?: StubEntitySpec[]
  architecture_ir?: ArchitectureIR
  verification_summary?: {
    passed: boolean
    steps: Array<{name: string; passed: boolean; detail: string}>
    heal_rounds: number
  }
  deliverable_zip_path?: string
}

export interface Task {
  id: string
  title: string
  status: TaskStatus
  prd_filename: string
  selected_model: string
  created_at: string
  updated_at: string
  snapshot: TaskSnapshot
}

export interface TaskEvent {
  id: number
  task_id: string
  event_type: string
  stage: string
  message: string
  payload: Record<string, unknown>
  created_at: string
}

export interface ProjectFile {
  path: string
  size: number
}
export interface LocalProject {
  id: string
  name: string
  root_path: string
  created_at: string
  available: boolean
}

export interface WorkspaceEntry {
  path: string
  name: string
  is_directory: boolean
}

export interface Conversation {
  id: string
  project_id: string | null
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface ConversationRun {
  id: string
  conversation_id: string
  status: 'running' | 'completed' | 'failed' | 'stopped' | 'interrupted'
  model: string
  created_at: string
  finished_at: string | null
}

export interface RunEvent {
  id: number
  run_id: string
  event_type: string
  message: string
  created_at: string
}
