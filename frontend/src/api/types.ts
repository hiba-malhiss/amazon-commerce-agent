export type Role = "user" | "assistant";

export interface MessageContext {
  message_id: string;
  interaction_id: string;
  thread_id: string;
  role: Role;
}

// One result shown under an assistant reply; "the second one" means number 2
export interface Card {
  number: number;
  reference: string;
  entity_code: string; // e.g. "product"
  label: string; // its name
  attributes: Record<string, unknown>;
}

export interface MessageBody {
  text: string;
  entities: Card[]; // the reply's cards, number 1 first
}

export interface MessageResponse {
  context: MessageContext;
  body: MessageBody;
}

export interface KnowledgeBaseSummary {
  code: string;
  name: string;
  writable: boolean; // false: uploading and deleting are turned off (a public demo)
}

export type DocumentStatus = "indexing" | "ready" | "failed";

export interface KnowledgeDocument {
  id: string;
  knowledge_base_code: string;
  filename: string;
  status: DocumentStatus;
  error: string | null; // why indexing failed (or is being retried)
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeChunk {
  id: string;
  chunk_index: number;
  section_path: string | null; // e.g. "Returns > Electronics"
  page_start: number | null; // PDFs only
  page_end: number | null;
  token_count: number;
  content: string;
}

export interface KnowledgeChunkListResponse {
  chunks: KnowledgeChunk[];
}

// What the worker is doing to an "indexing" document (null: it's queued)
export type IndexingStep = "chunking" | "embedding" | "retrying";

// A document change pushed over the knowledge base WebSocket
export interface DocumentEvent {
  type: "updated" | "deleted";
  document: KnowledgeDocument;
  step: IndexingStep | null;
}

export interface KnowledgeDocumentListResponse {
  documents: KnowledgeDocument[];
}

export interface ThreadResponse {
  thread_id: string;
}

export interface ThreadSummary {
  thread_id: string;
  title: string | null;
}

export interface ThreadListResponse {
  threads: ThreadSummary[];
  has_more: boolean;
}

export interface ThreadMessagesResponse {
  thread_id: string;
  messages: MessageResponse[];
}

export interface InteractionResponse {
  thread_id: string;
  interaction_id: string;
  user_message: MessageResponse;
  assistant_message: MessageResponse | null;
}

export interface ChatRequest {
  type: "message";
  thread_id: string | null;
  message: string;
}

export interface TraceEvent {
  interaction_id: string;
  node: string; // e.g. "understand", "api_call"
  status: "started" | "completed" | "failed";
  data: Record<string, unknown>;
}

export interface PromptEvent {
  interaction_id: string;
  node: string; // "understand" or "respond"
  prompt: string; // every message sent to the LLM, each labelled by role
}

export type ChatEvent =
  | { type: "trace"; data: TraceEvent }
  | { type: "prompt"; data: PromptEvent }
  | { type: "interaction_completed"; data: InteractionResponse }
  | { type: "error"; message: string; details?: unknown };
