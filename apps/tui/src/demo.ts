import type {
  AgentEvent,
  JsonObject,
  Message,
  Session,
  Transport,
} from "./protocol";

const report = `# 数据质量检查\n\n已检查两份 CSV，共 **12 条销售记录**、**3 个产品**。\n\n| 记录 | 字段 | 发现 |\n| --- | --- | --- |\n| P003 | sales_amount | 金额缺失 |\n| P003 | category | 类别缺失 |\n| P002 | quantity | 数量为零，需结合业务核对 |\n\n\`quantity=1\` 已有值。缺失的是金额与类别。\n\n报告已保存到 **outputs/report.md**。\n\n建议保留原始记录，在补齐来源后更新报告。\n\n\`\`\`python\nmissing = rows[rows["sales_amount"].isna()]\n\`\`\``;

export class DemoTransport implements Transport {
  private listeners = new Set<(event: AgentEvent) => void>();
  private current: Session = {
    thread_id: "demo-session",
    title: "销售数据检查",
    workspace: "/tmp/agent-file-task",
    model: "交互原型 · 模拟事件",
    pending: false,
    messages: [],
  };
  private active = false;
  private run = 0;
  private timer?: ReturnType<typeof setInterval>;
  subscribe(listener: (event: AgentEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
  private emit(event: string, data: JsonObject): void {
    for (const listener of this.listeners)
      listener({
        version: 1,
        type: "event",
        event,
        data,
        run_id: `demo-run-${this.run}`,
        thread_id: this.current.thread_id,
      });
  }
  async request(method: string, params: JsonObject = {}): Promise<JsonObject> {
    if (method === "initialize") {
      this.current.workspace =
        typeof params.workspace === "string"
          ? params.workspace
          : this.current.workspace;
      return { ...this.current };
    }
    if (method === "session.state") return { ...this.current };
    if (method === "session.new") {
      this.current = {
        ...this.current,
        thread_id: `demo-${Date.now()}`,
        title: "新会话",
        pending: false,
        messages: [],
      };
      return { ...this.current };
    }
    if (method === "session.resume") {
      this.current = {
        ...this.current,
        thread_id: String(params.thread_id),
        title: "销售数据检查",
        messages: [
          { role: "user", text: "检查销售数据" },
          { role: "assistant", text: report },
        ],
      };
      return { ...this.current };
    }
    if (method === "sessions.list")
      return {
        sessions: [
          {
            thread_id: "demo-session",
            title: "销售数据检查",
            updated_at: new Date().toISOString(),
          },
        ],
        has_more: false,
        offset: 0,
      };
    if (method === "file.read")
      return { path: params.path, content: report, truncated: false };
    if (method === "trace.read")
      return {
        path: params.path,
        content: JSON.stringify({
          type: "demo",
          message: "原型事件来自本地模拟，无模型与数据库连接",
        }),
        truncated: false,
      };
    if (method === "turn.cancel") {
      this.emit("phase", { name: "cancelling" });
      if (this.timer) clearInterval(this.timer);
      this.active = false;
      this.current.pending = true;
      this.emit("turn.finished", {
        status: "cancelled",
        pending: true,
        elapsed_ms: 500,
        trace_path: "demo.jsonl",
      });
      return {};
    }
    if (method === "turn.start" || method === "turn.retry") {
      if (this.active) throw new Error("演示正在运行");
      this.active = true;
      this.run += 1;
      const user: Message = {
        role: "user",
        text: typeof params.text === "string" ? params.text : "继续未完成任务",
      };
      this.current.messages.push(user);
      const id = this.run;
      setTimeout(() => {
        if (!this.active || id !== this.run) return;
        this.emit("turn.started", { trace_path: "demo.jsonl" });
        this.emit("message", { message: user });
        this.emit("tool.started", {
          tool_call_id: "demo-read",
          name: "read_file",
          args: { path: "inputs/sales.csv" },
        });
        this.emit("tool.finished", {
          tool_call_id: "demo-read",
          name: "read_file",
          status: "success",
          result: { rows: 12, path: "inputs/sales.csv" },
        });
        this.emit("phase", { name: "model" });
        let index = 0;
        this.timer = setInterval(() => {
          this.emit("text.delta", { text: report.slice(index, index + 6) });
          index += 6;
          if (index < report.length) return;
          clearInterval(this.timer);
          this.current.messages.push({ role: "assistant", text: report });
          this.current.pending = false;
          this.emit("message", {
            message: { role: "assistant", text: report },
          });
          this.emit("artifact", { path: "outputs/report.md" });
          this.emit("turn.finished", {
            status: "completed",
            pending: false,
            elapsed_ms: 3200,
            trace_path: "demo.jsonl",
          });
          this.active = false;
        }, 35);
      }, 50);
      return { accepted: true, run_id: `demo-run-${this.run}` };
    }
    if (method === "shutdown") return {};
    throw new Error(`原型未实现 ${method}`);
  }
  async close(): Promise<void> {
    if (this.timer) clearInterval(this.timer);
    this.active = false;
  }
}
