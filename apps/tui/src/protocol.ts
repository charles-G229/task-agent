export type JsonObject = Record<string, unknown>;
export interface ToolCall {
  id: string;
  name: string;
  args: JsonObject;
}
export interface Approval {
  interrupt_id: string;
  thread_id: string;
  batch_id: string;
  calls: ToolCall[];
}
export interface Message {
  id?: string;
  role: "user" | "assistant" | "tool";
  text: string;
  tool_calls?: ToolCall[];
  tool_call_id?: string;
  name?: string;
  status?: string;
  truncated?: boolean;
}
export interface Session {
  thread_id: string;
  title: string;
  workspace: string;
  model: string;
  pending: boolean;
  approval?: Approval | null;
  messages: Message[];
  truncated?: boolean;
}
export interface SessionEntry {
  thread_id: string;
  title: string;
  updated_at: string;
}
export interface AgentEvent {
  version: 1;
  type: "event";
  event: string;
  thread_id?: string;
  run_id?: string;
  data: JsonObject;
}
export interface Transport {
  request(method: string, params?: JsonObject): Promise<JsonObject>;
  subscribe(listener: (event: AgentEvent) => void): () => void;
  close(): Promise<void>;
}
export function object(value: unknown): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("后端返回的数据结构无效");
  }
  return value as JsonObject;
}
export function string(value: unknown): string {
  if (typeof value !== "string") throw new Error("后端返回的文本字段无效");
  return value;
}
export function message(value: unknown): Message {
  const row = object(value);
  if (!["user", "assistant", "tool"].includes(string(row.role)))
    throw new Error("未知消息角色");
  const result: Message = {
    role: row.role as Message["role"],
    text: string(row.text),
  };
  for (const key of ["id", "tool_call_id", "name", "status"] as const) {
    if (row[key] !== undefined && row[key] !== null)
      result[key] = string(row[key]);
  }
  if (row.tool_calls !== undefined) {
    if (!Array.isArray(row.tool_calls)) throw new Error("工具调用字段无效");
    result.tool_calls = row.tool_calls.map((value) => {
      const call = object(value);
      return {
        id: string(call.id),
        name: string(call.name),
        args: object(call.args),
      };
    });
  }
  result.truncated = row.truncated === true;
  return result;
}
export function approval(value: unknown, threadId: string): Approval | null {
  if (value === undefined || value === null) return null;
  const row = object(value);
  if (row.thread_id !== threadId || !Array.isArray(row.calls) || !row.calls.length)
    throw new Error("审批批次与当前会话不匹配或为空");
  const identifier = (value: unknown): string => {
    const result = string(value);
    if (!result) throw new Error("审批标识不能为空");
    return result;
  };
  const calls = row.calls.map((value) => {
    const call = object(value);
    return { id: identifier(call.id), name: identifier(call.name), args: object(call.args) };
  });
  if (new Set(calls.map((call) => call.id)).size !== calls.length)
    throw new Error("审批调用标识重复");
  return { interrupt_id: identifier(row.interrupt_id), thread_id: threadId,
    batch_id: identifier(row.batch_id), calls };
}
// Authorization content is never truncated; JSON escapes terminal controls.
export function approvalText(value: Approval): string {
  return JSON.stringify(value, null, 2).replace(/[\u007f-\u009f]/g,
    (character) => `\\u${character.charCodeAt(0).toString(16).padStart(4, "0")}`);
}
// Summaries are previews; preserve controls visibly rather than hiding them.
export function approvalSummary(value: Approval): string {
  const quoted = (value: unknown): string => JSON.stringify(value).replace(
    /[\u007f-\u009f]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
  return value.calls.map((call, index) => {
    if (call.name !== "write_file") return `${index + 1}. 工具 ${quoted(call.name)}\n参数请查看完整详情。`;
    const content = typeof call.args.content === "string" ? call.args.content : "";
    return `${index + 1}. 写入文件 ${quoted(call.args.path ?? "（未提供路径）")}\n`
      + `覆盖选项：${call.args.overwrite === true ? "允许覆盖已有文件" : "不允许覆盖已有文件"}\n`
      + `内容预览（共 ${content.length} 字符）：${quoted(content.slice(0, 180))}`
      + (content.length > 180 ? " …（预览已截断）" : "");
  }).join("\n\n") + "\n\n查看完整详情可核对全部内容、参数和调用标识。";
}
export function session(value: unknown): Session {
  const row = object(value);
  if (!Array.isArray(row.messages) || typeof row.pending !== "boolean")
    throw new Error("会话结构无效");
  return {
    thread_id: string(row.thread_id),
    title: string(row.title),
    workspace: string(row.workspace),
    model: string(row.model),
    pending: row.pending,
    approval: approval(row.approval, string(row.thread_id)),
    truncated: row.truncated === true,
    messages: row.messages.map(message),
  };
}
// Terminal control sequences are never forwarded from model or file content.
export function display(value: string): string {
  return value
    .replace(/\x1b(?:\][^\x07]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~])/g, "")
    .replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f]/g, "");
}
export function pretty(value: unknown, limit = 18000): string {
  const text =
    typeof value === "string" ? value : (JSON.stringify(value, null, 2) ?? "");
  return display(
    text.length > limit
      ? `${text.slice(0, limit)}\n… 展示已截断，完整内容见执行记录`
      : text,
  );
}

export type Frame =
  | AgentEvent
  | {
      version: 1;
      type: "response";
      request_id: string;
      ok: boolean;
      result?: JsonObject;
      error?: { code: string; message: string };
    };

export function parseFrame(value: unknown): Frame {
  const frame = object(value);
  if (frame.version !== 1)
    throw new Error("前后端协议版本不一致，请同步更新项目");
  if (frame.type === "event") {
    const result: AgentEvent = {
      version: 1,
      type: "event",
      event: string(frame.event),
      data: object(frame.data),
    };
    if (frame.thread_id != null) result.thread_id = string(frame.thread_id);
    if (frame.run_id != null) result.run_id = string(frame.run_id);
    return result;
  }
  if (frame.type !== "response") throw new Error("未知的后端消息类型");
  const request_id = string(frame.request_id);
  if (frame.ok === true)
    return {
      version: 1,
      type: "response",
      request_id,
      ok: true,
      result: object(frame.result ?? {}),
    };
  if (frame.ok === false) {
    const error = object(frame.error);
    return {
      version: 1,
      type: "response",
      request_id,
      ok: false,
      error: { code: string(error.code), message: string(error.message) },
    };
  }
  throw new Error("后端响应缺少状态");
}
