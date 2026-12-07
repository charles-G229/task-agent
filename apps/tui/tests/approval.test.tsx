import { expect, test } from "bun:test";
import { testRender } from "@opentui/solid";
import { App } from "../src/app";
import { approval, approvalText, approvalSummary, session, type AgentEvent, type JsonObject, type Transport } from "../src/protocol";

const pending = {
  interrupt_id: "interrupt-1", thread_id: "thread-1", batch_id: "batch-1",
  calls: [{ id: "call-1", name: "write_file", args: { path: "outputs/report.md", content: "example" } }],
};
const state = { thread_id: "thread-1", title: "审批测试", workspace: "/tmp/sample", model: "test", pending: true, messages: [], approval: pending };

class FakeTransport implements Transport {
  requests: { method: string; params?: JsonObject }[] = [];
  listener: (event: AgentEvent) => void = () => {};
  respond: (params?: JsonObject) => Promise<JsonObject> = async () => ({ accepted: true, run_id: "run-2" });
  async request(method: string, params?: JsonObject): Promise<JsonObject> {
    this.requests.push({ method, params });
    if (method === "initialize" || method === "session.resume") return state;
    if (method === "sessions.list") return { sessions: [{ thread_id: "thread-1", title: "审批测试", updated_at: "today" }], has_more: false };
    if (method === "approval.respond") return this.respond(params);
    throw new Error(`Unexpected request ${method}`);
  }
  subscribe(listener: (event: AgentEvent) => void): () => void { this.listener = listener; return () => {}; }
  async close(): Promise<void> {}
  emit(event: string, data: JsonObject): void { this.listener({ version: 1, type: "event", event, thread_id: "thread-1", data }); }
}
async function setup(transport: FakeTransport, width = 60, height = 32) {
  const ui = await testRender(() => <App transport={transport} initialize={{}} demo={false} onExit={async () => {}} />, { width, height });
  await ui.waitForFrame((frame) => frame.includes("需要确认"));
  return ui;
}

test("approval boundary rejects mismatches and preserves full escaped args", () => {
  expect(() => approval({ ...pending, thread_id: "other" }, "thread-1")).toThrow();
  expect(() => approval({ ...pending, calls: [] }, "thread-1")).toThrow();
  expect(() => approval({ ...pending, calls: [pending.calls[0], pending.calls[0]] }, "thread-1")).toThrow();
  const long = { ...pending, calls: [{ ...pending.calls[0], args: { content: "x".repeat(25000) + "END\u001b[31m" } }] };
  expect(approvalText(approval(long, "thread-1")!)).toContain("END\\u001b[31m");
  expect(approvalText(long)).not.toContain("截断");
  expect(session({ ...state, approval: undefined }).approval).toBeNull();
});

test("narrow approval view scrolls to complete arguments and keyboard decision locks duplicate", async () => {
  const transport = new FakeTransport();
  let finish!: (value: JsonObject) => void;
  transport.respond = () => new Promise((resolve) => { finish = resolve; });
  const ui = await setup(transport, 44);
  try {
    expect(ui.captureCharFrame()).toContain("允许本次执行 (A)");
    expect(ui.captureCharFrame()).toContain("拒绝本次执行 (R)");
    ui.mockInput.pressKey("END", { ctrl: true });
    await ui.flush();
    expect(ui.captureCharFrame()).toContain("example");
    ui.mockInput.pressKey("a");
    ui.mockInput.pressKey("a");
    await ui.flush();
    const sent = transport.requests.filter((request) => request.method === "approval.respond");
    expect(sent).toHaveLength(1);
    expect(sent[0].params).toEqual({ thread_id: "thread-1", interrupt_id: "interrupt-1", batch_id: "batch-1", approved: true });
    finish({ accepted: true, run_id: "run-2" });
    await ui.flush();
    expect(ui.captureCharFrame()).toContain("已批准");
  } finally { await ui.dispose(); }
});

test("pending prevents retry and new input; reject uses current batch; finish is not failed", async () => {
  const transport = new FakeTransport();
  const ui = await setup(transport);
  try {
    transport.emit("turn.finished", { status: "waiting_approval", pending: true, approval: pending });
    await ui.flush();
    ui.mockInput.pressEscape();
    await ui.flush();
    await ui.mockInput.typeText("/retry"); ui.mockInput.pressEnter(); await ui.flush();
    await ui.mockInput.typeText("new task"); ui.mockInput.pressEnter(); await ui.flush();
    expect(transport.requests.map((request) => request.method)).not.toContain("turn.retry");
    expect(transport.requests.map((request) => request.method)).not.toContain("turn.start");
    expect(ui.captureCharFrame()).not.toContain("执行失败");
    // Clear retained unsent text before the explicit command.
    ui.mockInput.pressKey("a", { ctrl: true });
    ui.mockInput.pressKey("k", { ctrl: true });
    await ui.mockInput.typeText("/reject"); ui.mockInput.pressEnter(); await ui.flush();
    expect(transport.requests.find((request) => request.method === "approval.respond")?.params?.approved).toBe(false);
  } finally { await ui.dispose(); }
});

test("response cannot clear a new batch that arrived first", async () => {
  const transport = new FakeTransport();
  transport.respond = async () => {
    transport.emit("turn.finished", { status: "waiting_approval", pending: true, approval: { ...pending, interrupt_id: "interrupt-2", batch_id: "batch-2" } });
    return { accepted: true, run_id: "run-2" };
  };
  const ui = await setup(transport);
  try {
    ui.mockInput.pressKey("r"); await ui.flush();
    expect(ui.captureCharFrame()).not.toContain("interrupt-2");
    expect(ui.captureCharFrame()).toContain("需要确认");
    ui.mockInput.pressKey("r"); await ui.flush();
    expect(transport.requests.filter((request) => request.method === "approval.respond")[1].params?.batch_id).toBe("batch-2");
  } finally { await ui.dispose(); }
});

test("restoring pending session opens approval and rejected tool result stays visible", async () => {
  const transport = new FakeTransport();
  const ui = await setup(transport);
  try {
    ui.mockInput.pressKey("p", { ctrl: true });
    await ui.flush();
    ui.mockInput.pressEnter(); await ui.flush();
    expect(transport.requests.map((request) => request.method)).toContain("session.resume");
    expect(ui.captureCharFrame()).toContain("需要确认");
    transport.emit("tool.proposed", { tool_call_id: "call-1", name: "write_file", args: pending.calls[0].args });
    ui.mockInput.pressKey("r"); await ui.flush();
    transport.emit("message", { message: { role: "tool", text: "用户拒绝本批操作；工具未执行。", tool_call_id: "call-1", name: "write_file", status: "error" } });
    transport.emit("turn.finished", { status: "completed", pending: false, approval: null });
    await ui.flush();
    expect(ui.captureCharFrame()).toContain("用户拒绝本批操作");
    expect(ui.captureCharFrame()).toContain("工具未执行");
    expect(ui.captureCharFrame()).not.toContain("已提出，尚未执行");
  } finally { await ui.dispose(); }
});

test("long approval content remains reachable at phone-sized width", async () => {
  const transport = new FakeTransport();
  const originalRequest = transport.request.bind(transport);
  transport.request = async (method, params) => method === "initialize"
    ? { ...state, approval: { ...pending, calls: [{ ...pending.calls[0], args: { content: "x".repeat(25000), finalField: "UNTRUNCATED-END" } }] } }
    : originalRequest(method, params);
  const ui = await setup(transport, 40);
  try {
    ui.mockInput.pressEnter(); await ui.flush();
    ui.mockInput.pressKey("END", { ctrl: true }); await ui.flush();
    expect(ui.captureCharFrame()).toContain("UNTRUNCA");
    expect(ui.captureCharFrame()).toContain("TED-END");
    expect(ui.captureCharFrame()).toContain("允许本次执行 (A)");
    expect(ui.captureCharFrame()).toContain("拒绝本次执行 (R)");
  } finally { await ui.dispose(); }
});

test("failed approval remains reviewable; later completed event is not overwritten by response", async () => {
  const transport = new FakeTransport();
  transport.respond = async () => { throw new Error("审批批次已失效"); };
  const ui = await setup(transport);
  try {
    ui.mockInput.pressKey("a"); await ui.flush();
    expect(ui.captureCharFrame()).toContain("审批批次已失效");
    expect(ui.captureCharFrame()).toContain("需要确认");
    transport.respond = async () => {
      transport.emit("turn.finished", { status: "completed", pending: false, approval: null });
      return { accepted: true, run_id: "run-2" };
    };
    ui.mockInput.pressKey("r"); await ui.flush();
    expect(ui.captureCharFrame()).toContain("已完成");
    expect(ui.captureCharFrame()).not.toContain("已拒绝，恢复执行");
  } finally { await ui.dispose(); }
});

for (const status of ["error", "waiting_approval"]) {
  test(`late accepted response preserves same-batch ${status} settlement and usable decision`, async () => {
    const transport = new FakeTransport();
    transport.respond = () => new Promise((resolve) => {
      // A transport chunk resolves the response, then consumes the terminal event
      // before the awaiting UI continuation can run as a microtask.
      resolve({ accepted: true, run_id: "run-2" });
      transport.emit("turn.finished", {
        status, pending: true, approval: pending,
        error: { message: "恢复失败，审批仍待处理" },
      });
    });
    const ui = await setup(transport);
    try {
      ui.mockInput.pressKey("a"); await ui.flush();
      expect(ui.captureCharFrame()).toContain("需要确认");
      expect(ui.captureCharFrame()).toContain("恢复失败，审批仍待处理");
      expect(ui.captureCharFrame()).not.toContain("已批准，恢复执行");
      // A preserved panel alone is insufficient: busy must also stay false.
      ui.mockInput.pressKey("r"); await ui.flush();
      const decisions = transport.requests.filter((request) => request.method === "approval.respond");
      expect(decisions).toHaveLength(2);
      expect(decisions[1].params).toEqual({
        thread_id: "thread-1", interrupt_id: "interrupt-1", batch_id: "batch-1", approved: false,
      });
    } finally { await ui.dispose(); }
  });
}


test("Enter initially opens details; arrows decide in place and duplicate events preserve focus", async () => {
  const transport = new FakeTransport();
  const ui = await setup(transport);
  try {
    expect(ui.captureCharFrame()).toContain("写入文件");
    expect(ui.captureCharFrame()).not.toContain("interrupt-1");
    ui.mockInput.pressEnter(); await ui.flush();
    expect(ui.captureCharFrame()).toContain("interrupt-1");
    expect(transport.requests.filter((r) => r.method === "approval.respond")).toHaveLength(0);
    ui.mockInput.pressEscape(); await Bun.sleep(40); await ui.flush();
    expect(ui.captureCharFrame()).toContain("写入文件");
    ui.mockInput.pressArrow("right"); await ui.flush();
    transport.emit("turn.finished", { status: "waiting_approval", pending: true, approval: pending });
    await ui.flush();
    expect(ui.captureCharFrame()).toContain("▶ [允许本次执行");
    ui.mockInput.pressEnter(); await ui.flush();
    expect(transport.requests.find((r) => r.method === "approval.respond")?.params?.approved).toBe(true);
    expect(ui.captureCharFrame()).toContain("已批准");
  } finally { await ui.dispose(); }
});

test("collapsed pending banner reopens with F2; arrows select reject and failures retry", async () => {
  const transport = new FakeTransport();
  transport.respond = async () => { throw new Error("请重试确认"); };
  const ui = await setup(transport);
  try {
    ui.mockInput.pressEscape(); await Bun.sleep(40); await ui.flush();
    transport.emit("turn.finished", { status: "waiting_approval", pending: true, approval: pending });
    await ui.flush();
    expect(ui.captureCharFrame()).toContain("F2 / 点击查看");
    ui.mockInput.pressKey("F2"); await ui.flush();
    ui.mockInput.pressArrow("left"); ui.mockInput.pressEnter(); await ui.flush();
    expect(ui.captureCharFrame()).toContain("请重试确认");
    transport.respond = async () => ({ accepted: true, run_id: "run-3" });
    ui.mockInput.pressEnter(); await ui.flush();
    const decisions = transport.requests.filter((r) => r.method === "approval.respond");
    expect(decisions).toHaveLength(2);
    expect(decisions.every((r) => r.params?.approved === false)).toBe(true);
  } finally { await ui.dispose(); }
});

test("mouse can inspect then approve without leaving panel", async () => {
  const transport = new FakeTransport();
  const ui = await setup(transport, 44);
  const click = async (id: string) => {
    const button = ui.renderer.root.findDescendantById(id)!;
    await ui.mockMouse.click(button.x + 2, button.y);
    await ui.flush();
  };
  try {
    await click("approval-action-0");
    expect(ui.captureCharFrame()).toContain("interrupt-1");
    await click("approval-action-1");
    expect(transport.requests.find((r) => r.method === "approval.respond")?.params?.approved).toBe(true);
  } finally { await ui.dispose(); }
});

test("summary escapes controls, labels preview and never guesses file existence", () => {
  const text = approvalSummary({ ...pending, calls: [{ ...pending.calls[0], args: {
    path: "outputs/a\u001b[31m.md", content: "\u009b" + "x".repeat(200), overwrite: true,
  } }] });
  expect(text).toContain("\\u001b");
  expect(text).toContain("\\u009b");
  expect(text).toContain("预览已截断");
  expect(text).toContain("允许覆盖已有文件");
  expect(text).not.toContain("新增");
});

for (const [width, height] of [[80, 24], [40, 20]]) {
  test(`approval controls remain visible at ${width}x${height}`, async () => {
    const ui = await setup(new FakeTransport(), width, height);
    try {
      expect(ui.captureCharFrame()).toContain("允许本次执行 (A)");
      expect(ui.captureCharFrame()).toContain("拒绝本次执行 (R)");
      expect(ui.captureCharFrame()).toContain("写入文件");
    } finally { await ui.dispose(); }
  });
}
