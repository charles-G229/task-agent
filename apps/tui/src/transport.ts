import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  parseFrame,
  type AgentEvent,
  type JsonObject,
  type Transport,
} from "./protocol";

const MAX_FRAME = 2 * 1024 * 1024;
interface Pending {
  resolve(value: JsonObject): void;
  reject(error: Error): void;
}

export class BridgeTransport implements Transport {
  private readonly listeners = new Set<(event: AgentEvent) => void>();
  private readonly pending = new Map<string, Pending>();
  private readonly child: Bun.Subprocess<"pipe", "pipe", "pipe">;
  private sequence = 0;
  private failure?: Error;
  private closing?: Promise<void>;

  constructor() {
    const root = fileURLToPath(new URL("../../../", import.meta.url));
    this.child = Bun.spawn(
      [
        process.env.TASK_AGENT_PYTHON ?? join(root, ".venv/bin/python"),
        "-m",
        "task_agent.bridge",
      ],
      {
        cwd: root,
        stdin: "pipe",
        stdout: "pipe",
        stderr: "pipe",
        env: process.env,
      },
    );
    void this.readOutput().catch((error: unknown) => this.fail(error));
    // Diagnostic stderr is drained separately, keeping credential-bearing exceptions out of the UI.
    void this.drainDiagnostics();
    void this.child.exited.then((code) => {
      if (!this.closing)
        this.fail(
          new Error(
            `Python 后端已退出（${code}）。请检查数据库配置后重新启动。`,
          ),
        );
      for (const pending of this.pending.values())
        pending.reject(new Error("后端进程已关闭"));
      this.pending.clear();
    });
  }

  subscribe(listener: (event: AgentEvent) => void): () => void {
    this.listeners.add(listener);
    if (this.failure)
      queueMicrotask(() =>
        listener({
          version: 1,
          type: "event",
          event: "fatal",
          data: { message: this.failure!.message },
        }),
      );
    return () => this.listeners.delete(listener);
  }

  async request(method: string, params: JsonObject = {}): Promise<JsonObject> {
    if (this.failure) throw this.failure;
    if (this.closing && method !== "shutdown")
      throw new Error("正在关闭后端，请等待");
    const request_id = String(++this.sequence);
    const line =
      JSON.stringify({ version: 1, request_id, method, params }) + "\n";
    if (Buffer.byteLength(line) > MAX_FRAME)
      throw new Error("请求过长，请缩短输入");
    return new Promise((resolve, reject) => {
      this.pending.set(request_id, { resolve, reject });
      try {
        this.child.stdin.write(line);
      } catch {
        this.pending.delete(request_id);
        reject(new Error("无法向 Python 后端发送请求"));
      }
    });
  }

  close(): Promise<void> {
    if (!this.closing) {
      this.closing = (async () => {
        if (!this.failure) {
          try {
            await this.request("shutdown");
          } catch {
            /* exit rejection is handled below */
          }
        }
        this.child.stdin.end();
        // EOF also requests cooperative shutdown. Never kill an in-flight write/checkpoint.
        await this.child.exited;
      })();
    }
    return this.closing;
  }

  private fail(value: unknown): void {
    if (this.failure) return;
    this.failure = value instanceof Error ? value : new Error("后端通信失败");
    for (const pending of this.pending.values()) pending.reject(this.failure);
    this.pending.clear();
    for (const listener of this.listeners)
      listener({
        version: 1,
        type: "event",
        event: "fatal",
        data: { message: this.failure.message },
      });
    this.child.stdin.end();
  }

  private async drainDiagnostics(): Promise<void> {
    const reader = this.child.stderr.getReader();
    try {
      while (!(await reader.read()).done) {
        /* drain without accumulating */
      }
    } catch {
      /* process shutdown closes this stream */
    } finally {
      reader.releaseLock();
    }
  }

  private async readOutput(): Promise<void> {
    const reader = this.child.stdout.getReader();
    const decoder = new TextDecoder("utf-8", { fatal: true });
    let buffer = "";
    try {
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, { stream: true });
        let newline: number;
        while ((newline = buffer.indexOf("\n")) >= 0) {
          if (Buffer.byteLength(buffer.slice(0, newline)) > MAX_FRAME)
            throw new Error("后端事件超过显示限制");
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          if (line.trim()) this.receive(JSON.parse(line));
        }
        if (Buffer.byteLength(buffer) > MAX_FRAME)
          throw new Error("后端事件超过显示限制");
      }
      buffer += decoder.decode();
      if (buffer.trim()) throw new Error("后端返回了不完整的协议消息");
    } finally {
      reader.releaseLock();
    }
  }

  private receive(value: unknown): void {
    const frame = parseFrame(value);
    if (frame.type === "response") {
      const pending = this.pending.get(frame.request_id);
      if (!pending) return;
      this.pending.delete(frame.request_id);
      if (frame.ok) pending.resolve(frame.result ?? {});
      else pending.reject(new Error(frame.error!.message));
      return;
    }
    for (const listener of this.listeners) listener(frame);
  }
}
