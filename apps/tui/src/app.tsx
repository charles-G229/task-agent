import {
  For,
  Show,
  createMemo,
  createSignal,
  onCleanup,
  onMount,
} from "solid-js";
import {
  useKeyboard,
  useRenderer,
  useTerminalDimensions,
} from "@opentui/solid";
import type { ScrollBoxRenderable, TextareaRenderable } from "@opentui/core";
import {
  approval,
  approvalText,
  approvalSummary,
  display,
  message,
  object,
  pretty,
  session,
  string,
  type AgentEvent,
  type JsonObject,
  type Message,
  type Session,
  type SessionEntry,
  type Transport,
} from "./protocol";
import { color, markdownStyle } from "./theme";

type ToolEntry = {
  kind: "tool";
  id: string;
  name: string;
  args: JsonObject;
  status: string;
  result?: unknown;
  truncated?: boolean;
};
type Entry = ToolEntry | { kind: "message"; id: string; message: Message };
type Panel = "sessions" | "files" | "preview" | "help" | "approval" | null;
export interface AppProps {
  transport: Transport;
  initialize: JsonObject;
  demo: boolean;
  onExit(): Promise<void>;
}
const commands = [
  { name: "/approval", description: "核对当前完整审批批次" },
  { name: "/approve", description: "批准当前整批工具调用" },
  { name: "/reject", description: "拒绝当前整批工具调用" },
  { name: "/sessions", description: "查找与恢复历史会话" },
  { name: "/new", description: "开始独立的新会话" },
  { name: "/files", description: "查看本会话生成的文件" },
  { name: "/details", description: "查看最近一轮完整执行记录" },
  { name: "/tools", description: "展开或收起全部工具详情" },
  { name: "/retry", description: "接续未完成的执行" },
  { name: "/cancel", description: "取消当前执行" },
  { name: "/help", description: "快捷键与输入说明" },
  { name: "/exit", description: "结束并等待后台清理" },
];
const phases: Record<string, string> = {
  approval_gate: "核对工具授权",
  awaiting_approval: "等待审批",
  model: "模型生成中",
  tools: "工具执行中",
  cancelling: "正在取消，等待当前操作结束",
  starting: "正在启动",
  idle: "就绪",
};

export function App(props: AppProps) {
  const renderer = useRenderer();
  const dimensions = useTerminalDimensions();
  const syntax = markdownStyle(renderer);
  const [current, setCurrent] = createSignal<Session>();
  const [entries, setEntries] = createSignal<Entry[]>([]);
  const [stream, setStream] = createSignal("");
  const [draft, setDraft] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [cancelling, setCancelling] = createSignal(false);
  const [operation, setOperation] = createSignal(false);
  const [runId, setRunId] = createSignal("");
  const [phase, setPhase] = createSignal("正在连接 Python 后端");
  const [started, setStarted] = createSignal(0);
  const [elapsed, setElapsed] = createSignal(0);
  const [error, setError] = createSignal("");
  const [notice, setNotice] = createSignal("");
  const [trace, setTrace] = createSignal("");
  const [artifacts, setArtifacts] = createSignal<string[]>([]);
  const [expanded, setExpanded] = createSignal(new Set<string>());
  const [panel, setPanel] = createSignal<Panel>(null);
  const [approvalDetails, setApprovalDetails] = createSignal(false);
  const [approvalAction, setApprovalAction] = createSignal(0);
  let approvalKey = "";
  function openApproval(force = true): void {
    const pending = current()?.approval;
    if (!pending) return;
    const key = `${pending.interrupt_id}:${pending.batch_id}`;
    if (key === approvalKey && !force) return;
    if (key !== approvalKey) {
      approvalKey = key;
      setApprovalDetails(false);
      setApprovalAction(0);
    }
    setPanel("approval");
  }
  function closePanel(): void {
    if (panel() === "approval" && approvalDetails()) setApprovalDetails(false);
    else setPanel(null);
  }
  function chooseApproval(index: number): void {
    if (operation() || busy()) return;
    setApprovalAction(index);
    if (index === 0) setApprovalDetails((value) => !value);
    else void respondApproval(index === 1);
  }
  const [sessions, setSessions] = createSignal<SessionEntry[]>([]);
  const [query, setQuery] = createSignal("");
  const [offset, setOffset] = createSignal(0);
  const [hasMore, setHasMore] = createSignal(false);
  const [sessionIndex, setSessionIndex] = createSignal(0);
  const [preview, setPreview] = createSignal({
    path: "",
    content: "",
    truncated: false,
    markdown: false,
  });
  const [quitting, setQuitting] = createSignal(false);
  const [atBottom, setAtBottom] = createSignal(true);
  const history: string[] = [];
  let historyIndex = 0;
  let savedDraft = "";
  let input!: TextareaRenderable;
  let scroll!: ScrollBoxRenderable;
  let previewScroll!: ScrollBoxRenderable;
  let approvalScroll!: ScrollBoxRenderable;
  let sessionsScroll!: ScrollBoxRenderable;
  let entrySequence = 0;
  let settlementRevision = 0;
  const matchingCommands = createMemo(() =>
    draft().startsWith("/") && !draft().includes(" ")
      ? commands.filter((item) => item.name.startsWith(draft())).slice(0, 4)
      : [],
  );
  const visibleSessions = createMemo(() =>
    sessions().filter((item) =>
      `${item.title} ${item.thread_id}`
        .toLowerCase()
        .includes(query().toLowerCase()),
    ),
  );

  function showError(value: unknown): void {
    setError(display(value instanceof Error ? value.message : "操作失败"));
  }
  async function perform(work: () => Promise<void>): Promise<void> {
    if (operation() || quitting()) return;
    setOperation(true);
    setError("");
    try {
      await work();
    } catch (error) {
      showError(error);
    } finally {
      setOperation(false);
    }
  }
  function append(entry: Entry): void {
    setEntries((items) => [...items, entry].slice(-300));
  }
  function parseToolResult(value: unknown): unknown {
    if (typeof value !== "string") return value;
    try {
      return JSON.parse(value);
    } catch {
      return value;
    }
  }
  function addArtifact(path: string): void {
    setArtifacts((items) =>
      items.includes(path) ? items : [...items, path].slice(-100),
    );
  }
  function applySession(value: unknown): void {
    const restored = session(value);
    setCurrent(restored);
    setEntries([]);
    setStream("");
    setArtifacts([]);
    setExpanded(new Set<string>());
    setTrace("");
    setRunId("");
    setElapsed(0);
    setBusy(false);
    setPhase(restored.approval ? "等待审批" : "就绪");
    for (const item of restored.messages.slice(-300)) addMessage(item);
    setPanel(null);
    if (restored.approval) openApproval();
    setNotice(
      restored.approval ? "有操作等待确认，请在确认面板选择允许或拒绝。" : restored.pending
        ? "此会话有未完成执行。使用 /retry 接续，或 /new 开始新会话。"
        : restored.truncated
          ? "已恢复最近部分历史，完整消息保存在 PostgreSQL。"
          : "",
    );
    queueMicrotask(() => scroll?.scrollTo(Infinity));
  }
  function toolChange(id: string, update: Partial<ToolEntry>): void {
    setEntries((items) => {
      const index = items.findIndex(
        (item) => item.kind === "tool" && item.id === id,
      );
      if (index < 0)
        return [
          ...items,
          {
            kind: "tool" as const,
            id,
            name: "tool",
            args: {},
            status: "running",
            ...update,
          },
        ].slice(-300);
      return items.map((item, position) =>
        position === index ? ({ ...item, ...update } as ToolEntry) : item,
      );
    });
  }
  function addMessage(item: Message): void {
    if (item.role === "tool") {
      let result: unknown = item.text;
      try {
        result = JSON.parse(item.text);
      } catch {
        /* text tool results remain readable */
      }
      const id = item.tool_call_id ?? `tool-${++entrySequence}`;
      toolChange(id, {
        name: item.name ?? "tool",
        status: item.status ?? "success",
        result,
        truncated: item.truncated,
      });
      const matching = entries().find(
        (entry) => entry.kind === "tool" && entry.id === id,
      );
      if (
        matching?.kind === "tool" &&
        matching.name === "write_file" &&
        item.status !== "error"
      ) {
        if (
          typeof result === "object" &&
          result !== null &&
          "path" in result &&
          typeof result.path === "string"
        )
          addArtifact(result.path);
      }
      if (item.status === "error") setExpanded((items) => new Set([...items, id]));
      return;
    }
    if (item.text)
      append({
        kind: "message",
        id: item.id ?? `message-${++entrySequence}`,
        message: {
          ...item,
          text:
            item.text.slice(0, 200000) +
            (item.truncated
              ? "\n\n_显示内容已截断，完整内容见执行记录。_"
              : ""),
        },
      });
    for (const call of item.tool_calls ?? [])
      toolChange(call.id, { name: call.name, args: call.args, status: "proposed" });
  }
  function handleEvent(event: AgentEvent): void {
    try {
      if (
        event.thread_id &&
        current() &&
        event.thread_id !== current()!.thread_id
      )
        return;
      const data = event.data;
      if (event.event === "fatal") {
        settlementRevision++;
        setBusy(false);
        setPhase("连接已断开");
        throw new Error(string(data.message));
      }
      if (event.event === "turn.started") {
        setBusy(true);
        setStarted(Date.now());
        setElapsed(0);
        setRunId(event.run_id ?? runId());
        if (typeof data.trace_path === "string") setTrace(data.trace_path);
      } else if (event.event === "text.delta") {
        if (!cancelling()) setPhase("模型生成中");
        setStream((text) => (text + string(data.text)).slice(0, 200000));
      } else if (event.event === "message") {
        const item = message(data.message);
        if (item.role === "assistant") setStream("");
        if (item.role === "user" && entries().length === 0) {
          setCurrent((old) =>
            old
              ? { ...old, title: item.text.replace(/\s+/g, " ").slice(0, 60) }
              : old,
          );
        }
        addMessage(item);
      } else if (event.event === "turn.interrupted") {
        settlementRevision++;
        const pending = approval(data.approval, current()!.thread_id);
        setCurrent((old) => old ? { ...old, approval: pending, pending: true } : old);
        setBusy(false);
        setPhase("等待审批");
        openApproval(false);
      } else if (event.event === "tool.proposed") {
        toolChange(string(data.tool_call_id), { name: string(data.name), args: object(data.args), status: "proposed" });
      } else if (event.event === "tool.started") {
        toolChange(string(data.tool_call_id), {
          name: string(data.name),
          args: object(data.args),
          status: "running",
        });
        if (!cancelling()) setPhase(`正在执行 ${string(data.name)}`);
      } else if (event.event === "tool.finished") {
        toolChange(string(data.tool_call_id), {
          name: data.name == null ? "tool" : string(data.name),
          status: string(data.status),
          result: parseToolResult(data.result),
        });
        if (data.status === "error") setExpanded((items) => new Set([...items, string(data.tool_call_id)]));
      } else if (event.event === "artifact") addArtifact(string(data.path));
      else if (event.event === "phase") {
        if (data.name === "cancelling") setCancelling(true);
        if (!cancelling() || data.name === "cancelling")
          setPhase(phases[string(data.name)] ?? display(string(data.name)));
      } else if (event.event === "turn.finished") {
        settlementRevision++;
        setBusy(false);
        setCancelling(false);
        setRunId("");
        setEntries((items) =>
          items.map((entry) =>
            entry.kind === "tool" && entry.status === "running"
              ? { ...entry, status: "unconfirmed" }
              : entry,
          ),
        );
        if (typeof data.elapsed_ms === "number") setElapsed(data.elapsed_ms);
        if (typeof data.trace_path === "string") setTrace(data.trace_path);
        setCurrent((old) =>
          old ? { ...old, pending: data.pending !== false,
            approval: approval(data.approval, old.thread_id) } : old,
        );
        if (!current()?.approval && panel() === "approval") setPanel(null);
        const status = string(data.status);
        setPhase(
          status === "waiting_approval" ? "等待审批" : status === "completed" || status === "success"
            ? "已完成"
            : status === "cancelled"
              ? "已取消"
              : "执行失败",
        );
        if (stream()) {
          append({
            kind: "message",
            id: `partial-${++entrySequence}`,
            message: {
              role: "assistant",
              text: `${stream()}\n\n_本段为执行结束前收到的文本，请结合结束状态核对。_`,
            },
          });
          setStream("");
        }
        if (current()?.approval) {
          openApproval(false);
          setNotice("待审批：请核对整批参数后明确批准或拒绝。");
        } else if (data.pending !== false)
          setNotice("执行尚未完成。/retry 接续，/new 开始新会话。");
        if (typeof data.message === "string") setError(display(data.message));
        if (data.error) setError(display(string(object(data.error).message)));
      }
    } catch (error) {
      showError(error);
    }
  }
  async function loadSessions(page = 0): Promise<void> {
    if (busy()) {
      setNotice("等待当前执行结束后切换会话。");
      return;
    }
    await perform(async () => {
      const result = await props.transport.request("sessions.list", {
        offset: page,
        limit: 20,
      });
      if (!Array.isArray(result.sessions)) throw new Error("会话列表格式无效");
      setSessions(
        result.sessions.map((value) => {
          const row = object(value);
          return {
            thread_id: string(row.thread_id),
            title: string(row.title),
            updated_at: string(row.updated_at),
          };
        }),
      );
      setOffset(page);
      setHasMore(result.has_more === true);
      setQuery("");
      setSessionIndex(0);
      setPanel("sessions");
    });
  }
  async function resume(id: string): Promise<void> {
    await perform(async () =>
      applySession(
        await props.transport.request("session.resume", { thread_id: id }),
      ),
    );
  }
  async function readFile(path: string): Promise<void> {
    await perform(async () => {
      const result = await props.transport.request("file.read", {
        path,
        offset: 0,
        limit: 16000,
      });
      setPreview({
        path: string(result.path),
        content: string(result.content),
        truncated: result.truncated === true,
        markdown: /\.md$/i.test(path),
      });
      setPanel("preview");
    });
  }
  async function details(): Promise<void> {
    if (!trace()) {
      setNotice("当前会话还没有本次启动后的执行记录。");
      return;
    }
    await perform(async () => {
      const result = await props.transport.request("trace.read", {
        path: trace(),
      });
      const content = string(result.content)
        .split("\n")
        .filter(Boolean)
        .map((line) => {
          try {
            return JSON.stringify(JSON.parse(line), null, 2);
          } catch {
            return line;
          }
        })
        .join("\n\n");
      setPreview({
        path: string(result.path),
        content,
        truncated: result.truncated === true,
        markdown: false,
      });
      setPanel("preview");
    });
  }
  async function cancel(): Promise<void> {
    if (!busy() || !runId()) return;
    setCancelling(true);
    setPhase("正在取消，等待当前操作结束");
    try {
      await props.transport.request("turn.cancel", { run_id: runId() });
    } catch (error) {
      showError(error);
    }
  }
  async function quit(): Promise<void> {
    if (quitting()) return;
    setQuitting(true);
    setPhase("正在退出，等待当前操作与持久化结束");
    await props.onExit();
  }
  async function start(text?: string): Promise<void> {
    if (busy() || operation() || !current() || quitting()) return;
    if (current()?.approval) {
      setNotice("等待审批，不能用新消息或 /retry 替代决定。请 /approval 核对后 /approve 或 /reject。");
      return;
    }
    if (text && current()?.pending) {
      setNotice("此会话有未完成执行，请先 /retry 或 /new。");
      return;
    }
    await perform(async () => {
      setRunId("");
      setCancelling(false);
      setBusy(true);
      setPhase("正在启动");
      setStream("");
      setNotice("");
      setStarted(Date.now());
      setElapsed(0);
      try {
        const result = await props.transport.request(
          text === undefined ? "turn.retry" : "turn.start",
          text === undefined ? {} : { text },
        );
        if (busy()) setRunId(string(result.run_id));
        if (text) {
          history.push(text);
          historyIndex = history.length;
          setDraft("");
          input.setText("");
        }
      } catch (error) {
        setBusy(false);
        setPhase("启动失败");
        throw error;
      }
    });
  }
  async function respondApproval(approved: boolean): Promise<void> {
    if (busy() || operation() || quitting()) return;
    const pending = current()?.approval;
    if (!pending) { setNotice("当前没有待审批批次。"); return; }
    await perform(async () => {
      const revisionBeforeRequest = settlementRevision;
      const result = await props.transport.request("approval.respond", {
        thread_id: pending.thread_id, interrupt_id: pending.interrupt_id,
        batch_id: pending.batch_id, approved,
      });
      if (result.accepted !== true) throw new Error("后端未接受审批决定");
      // A chunk can resolve accepted and consume a terminal event before this
      // continuation runs. Preserve that event even if the same batch is pending.
      if (settlementRevision !== revisionBeforeRequest) return;
      // Also protect a different batch from a late response.
      if (current()?.approval?.interrupt_id === pending.interrupt_id &&
          current()?.approval?.batch_id === pending.batch_id) {
        setCurrent((old) => old ? { ...old, approval: null } : old);
        setBusy(true);
        setStarted(Date.now());
        setPhase(approved ? "已批准，恢复执行" : "已拒绝，恢复执行");
        setRunId(string(result.run_id));
      }
      if (!current()?.approval) setPanel(null);
      setNotice("");
    });
  }
  async function command(name: string): Promise<void> {
    setError("");
    if (name === "/approve") await respondApproval(true);
    else if (name === "/reject") await respondApproval(false);
    else if (name === "/approval") {
      if (current()?.approval) openApproval();
      else setNotice("当前没有待审批批次。");
    }
    else if (name === "/sessions") await loadSessions();
    else if (name === "/new") {
      if (busy()) {
        setNotice("等待当前执行结束后新建会话。");
        return;
      }
      await perform(async () =>
        applySession(await props.transport.request("session.new")),
      );
    } else if (name === "/files") setPanel("files");
    else if (name === "/details") await details();
    else if (name === "/tools")
      setExpanded((items) =>
        items.size
          ? new Set<string>()
          : new Set(
              entries()
                .filter((item) => item.kind === "tool")
                .map((item) => item.id),
            ),
      );
    else if (name === "/retry") await start();
    else if (name === "/cancel") await cancel();
    else if (name === "/help") setPanel("help");
    else if (name === "/exit") await quit();
    else setError(`未知命令 ${display(name)}。输入 /help 查看操作。`);
  }
  function submit(): void {
    if (panel()) return;
    const text = input.plainText.trim();
    if (!text) return;
    if (text.startsWith("/")) {
      input.setText("");
      setDraft("");
      void command(text);
    } else void start(text);
  }
  function toggleTool(id: string): void {
    setExpanded((items) => {
      const next = new Set(items);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
  const unsubscribe = props.transport.subscribe(handleEvent);
  const ticker = setInterval(() => {
    if (busy()) setElapsed(Date.now() - started());
    if (scroll)
      setAtBottom(
        scroll.scrollTop + scroll.viewport.height >= scroll.scrollHeight - 2,
      );
  }, 250);
  onMount(() => {
    void perform(async () => {
      applySession(
        await props.transport.request("initialize", props.initialize),
      );
    });
  });
  onCleanup(() => {
    unsubscribe();
    clearInterval(ticker);
    syntax.destroy();
  });

  useKeyboard((key) => {
    if (key.eventType === "release") return;
    const consume = () => {
      key.preventDefault();
      key.stopPropagation();
    };
    if (key.ctrl && key.name === "q") {
      consume();
      void quit();
      return;
    }
    if (key.ctrl && key.name === "c") {
      consume();
      const selected = renderer.getSelection()?.getSelectedText();
      if (selected) {
        renderer.copyToClipboardOSC52(selected);
        setNotice("已请求复制选中文本，需终端支持 OSC52。");
      } else if (busy()) void cancel();
      else void quit();
      return;
    }
    if (key.name === "escape") {
      consume();
      if (panel()) closePanel();
      else if (busy()) void cancel();
      else setNotice("");
      return;
    }
    if (key.ctrl && key.name === "p") {
      consume();
      void loadSessions();
      return;
    }
    if (key.ctrl && key.name === "n") {
      consume();
      void command("/new");
      return;
    }
    if (key.ctrl && key.name === "t") {
      consume();
      void command("/tools");
      return;
    }
    if (key.ctrl && key.name === "l") {
      consume();
      void details();
      return;
    }
    if (panel() === "approval" && !key.ctrl && !key.meta) {
      if (["left", "right", "up", "down", "tab"].includes(key.name)) {
        consume();
        if (!operation()) setApprovalAction((index) =>
          (index + (["left", "up"].includes(key.name) || key.shift ? 2 : 1)) % 3);
        return;
      }
      if (key.name === "return") {
        consume();
        chooseApproval(approvalAction());
        return;
      }
      if (key.name === "a" || key.name === "r") {
        consume();
        void respondApproval(key.name === "a");
        return;
      }
    }
    if (!panel() && current()?.approval && key.name === "f2") {
      consume(); openApproval(); return;
    }
    if (panel() === "sessions") {
      if (key.name === "down" || key.name === "up") {
        consume();
        setSessionIndex((index) =>
          Math.max(
            0,
            Math.min(
              visibleSessions().length - 1,
              index + (key.name === "down" ? 1 : -1),
            ),
          ),
        );
        const selected = visibleSessions()[sessionIndex()];
        if (selected)
          sessionsScroll?.scrollChildIntoView(`session-${selected.thread_id}`);
      } else if (key.name === "return") {
        consume();
        const selected = visibleSessions()[sessionIndex()];
        if (selected) void resume(selected.thread_id);
      } else if (key.name === "pagedown" && hasMore()) {
        consume();
        void loadSessions(offset() + 20);
      } else if (key.name === "pageup" && offset() > 0) {
        consume();
        void loadSessions(Math.max(0, offset() - 20));
      }
      return;
    }
    if (panel() === "preview" && key.ctrl && key.name === "y") {
      consume();
      const path = preview().path.startsWith("/")
        ? preview().path
        : `${current()?.workspace}/${preview().path}`;
      const copied = renderer.copyToClipboardOSC52(path);
      setNotice(
        copied
          ? "已请求复制文件路径。"
          : "当前终端不支持剪贴板协议，请选择路径复制。",
      );
      return;
    }
    if (key.name === "pageup" || key.name === "pagedown") {
      consume();
      (panel() === "approval" ? approvalScroll : panel() === "preview" ? previewScroll : scroll)?.scrollBy(
        key.name === "pageup" ? -1 : 1,
        "viewport",
      );
      return;
    }
    if (key.ctrl && key.name === "end") {
      consume();
      (panel() === "approval" ? approvalScroll : panel() === "preview" ? previewScroll : scroll)?.scrollTo(Infinity);
      return;
    }
    if (panel()) return;
    if (key.name === "tab" && matchingCommands().length) {
      consume();
      const value = matchingCommands()[0].name;
      input.setText(value);
      setDraft(value);
      input.cursorOffset = value.length;
      return;
    }
    if (key.meta && (key.name === "up" || key.name === "down")) {
      consume();
      if (historyIndex === history.length) savedDraft = input.plainText;
      historyIndex = Math.max(
        0,
        Math.min(history.length, historyIndex + (key.name === "up" ? -1 : 1)),
      );
      const text =
        historyIndex < history.length ? history[historyIndex] : savedDraft;
      input.setText(text);
      setDraft(text);
      input.editBuffer.setCursorByOffset(Number.MAX_SAFE_INTEGER);
    }
  });

  function EntryView(props: { entry: Entry }) {
    const entry = props.entry;
    if (entry.kind === "message") {
      return (
        <box flexDirection="column" flexShrink={0} paddingBottom={1}>
          <text fg={entry.message.role === "user" ? color.blue : color.accent}>
            <b>{entry.message.role === "user" ? "你" : "助手"}</b>
          </text>
          <markdown
            content={display(entry.message.text)}
            syntaxStyle={syntax}
            conceal
            fg={color.text}
            tableOptions={{
              wrapMode: "word",
              widthMode: "content",
              cellPaddingX: 1,
              borderColor: color.border,
            }}
          />
        </box>
      );
    }
    const marker =
      entry.status === "running"
        ? "◌"
        : entry.status === "error"
          ? "×"
          : entry.status === "success"
            ? "✓"
            : "?";
    return (
      <box
        border={["left"]}
        borderColor={color.border}
        paddingLeft={1}
        paddingRight={1}
        flexDirection="column"
        flexShrink={0}
      >
        <text
          fg={entry.status === "error" ? color.error : color.muted}
          onMouseDown={() => toggleTool(entry.id)}
        >
          {expanded().has(entry.id) ? "▾" : "▸"} {marker} {entry.name}{" "}
          {display(String(entry.args.path ?? entry.args.pattern ?? ""))}
          {entry.status === "unconfirmed" ? "  结果未确认" : entry.status === "proposed" ? "  已提出，尚未执行" : ""}
        </text>
        <Show when={expanded().has(entry.id)}>
          <text fg={color.muted}>{pretty(entry.args)}</text>
          <Show when={entry.truncated}>
            <text fg={color.warning}>显示已截断，完整内容见执行记录。</text>
          </Show>
          <Show when={entry.result !== undefined}>
            <text fg={color.text}>{pretty(entry.result)}</text>
          </Show>
        </Show>
      </box>
    );
  }

  return (
    <box
      flexDirection="column"
      width="100%"
      height="100%"
      backgroundColor={color.background}
      paddingX={2}
    >
      <box flexDirection="row" paddingTop={1} flexShrink={0}>
        <text fg={color.accent} flexShrink={0}>
          <b>Task Agent</b>
        </text>
        <text
          fg={color.text}
          flexGrow={1}
          minWidth={0}
          height={1}
          wrapMode="none"
        >
          {" "}
          {display(current()?.title ?? "连接中")}
        </text>
        <Show when={dimensions().width >= 90}>
          <text fg={color.muted} flexShrink={0}>
            {current()?.model ??
              (props.demo ? "交互原型" : "Python · LangGraph")}
          </text>
        </Show>
      </box>
      <text fg={color.muted} marginBottom={1} flexShrink={0}>
        {display(
          current()?.workspace ?? String(props.initialize.workspace ?? ""),
        )}
      </text>
      <scrollbox
        ref={scroll}
        flexGrow={1}
        minHeight={1}
        stickyScroll
        stickyStart="bottom"
        scrollX={false}
        contentOptions={{ flexDirection: "column", gap: 1 }}
      >
        <Show when={entries().length === 0 && !busy()}>
          <box paddingY={2} gap={1}>
            <text fg={color.text}>
              描述你的任务，Agent 会读取 Workspace 中的资料并保存产物。
            </text>
            <text fg={color.muted}>
              Ctrl+P 恢复会话 · /help 查看操作
              {props.demo ? " · 原型模式使用模拟数据" : ""}
            </text>
          </box>
        </Show>
        <For each={entries()}>{(entry) => <EntryView entry={entry} />}</For>
        <Show when={stream()}>
          <box flexDirection="column" flexShrink={0} paddingBottom={1}>
            <text fg={color.accent}>
              <b>助手</b>
            </text>
            <markdown
              content={display(stream())}
              streaming
              syntaxStyle={syntax}
              conceal
              fg={color.text}
              tableOptions={{
                wrapMode: "word",
                cellPaddingX: 1,
                borderColor: color.border,
              }}
            />
          </box>
        </Show>
      </scrollbox>
      <Show when={!atBottom()}>
        <text fg={color.blue} onMouseDown={() => scroll.scrollTo(Infinity)}>
          ↓ 新内容在下方 · Ctrl+End 返回底部
        </text>
      </Show>
      <Show when={current()?.approval && panel() !== "approval"}>
        <text fg={color.warning} flexShrink={0} onMouseDown={() => openApproval()}>
          需要确认：操作尚未执行 · F2 / 点击查看
        </text>
      </Show>
      <Show when={error()}>
        <text fg={color.error} flexShrink={0}>
          {error()}
        </text>
      </Show>
      <Show when={notice()}>
        <text fg={color.warning} flexShrink={0}>
          {notice()}
        </text>
      </Show>
      <box flexDirection="row" flexShrink={0} marginTop={1}>
        <text fg={busy() ? color.accent : color.muted} flexGrow={1}>
          {busy() ? "◌ " : "· "}
          {phase()}
          {elapsed() > 0 ? `  ${(elapsed() / 1000).toFixed(1)}s` : ""}
        </text>
        <Show when={artifacts().length > 0}>
          <text fg={color.blue} onMouseDown={() => setPanel("files")}>
            {artifacts().length} 个文件 /files
          </text>
        </Show>
      </box>
      <Show when={matchingCommands().length && !panel()}>
        <box
          flexDirection="column"
          paddingX={1}
          backgroundColor={color.panel}
          flexShrink={0}
        >
          <For each={matchingCommands()}>
            {(item) => (
              <text
                fg={color.muted}
                onMouseDown={() => {
                  input.setText(item.name);
                  setDraft(item.name);
                }}
              >
                {item.name.padEnd(12)} {item.description}
              </text>
            )}
          </For>
        </box>
      </Show>
      <box
        border
        borderColor={busy() ? color.border : color.accent}
        paddingX={1}
        marginTop={1}
        flexShrink={0}
      >
        <textarea
          ref={input}
          focused={!panel() && !quitting()}
          height={Math.min(6, Math.max(2, draft().split("\n").length + 1))}
          maxHeight={6}
          placeholder={
            current()?.approval ? "/approval 核对 · /approve 批准 · /reject 拒绝" : busy()
              ? "可先编辑下一条消息，等待当前执行结束"
              : "输入任务或 / 命令…"
          }
          textColor={color.text}
          backgroundColor={color.background}
          focusedBackgroundColor={color.background}
          keyBindings={[
            { name: "return", action: "submit" },
            { name: "return", shift: true, action: "newline" },
            { name: "return", meta: true, action: "newline" },
            { name: "j", ctrl: true, action: "newline" },
          ]}
          onContentChange={() => setDraft(input.plainText)}
          onSubmit={submit}
        />
      </box>
      <text fg={color.muted} flexShrink={0} paddingBottom={1}>
        {dimensions().width < 85
          ? "Enter 发送 · Ctrl+J 换行 · /help"
          : "Enter 发送 · Ctrl+J 换行 · Ctrl+P 会话 · Ctrl+T 工具 · Esc 取消 · Ctrl+Q 退出"}
      </text>
      <Show when={panel()}>
        <box
          position="absolute"
          left={dimensions().width < 70 ? 1 : 5}
          right={dimensions().width < 70 ? 1 : 5}
          top={2}
          bottom={2}
          border
          borderColor={color.accent}
          backgroundColor={color.panel}
          paddingX={2}
          paddingY={dimensions().height < 24 ? 0 : 1}
          flexDirection="column"
          gap={panel() === "approval" ? 0 : 1}
        >
          <box flexDirection="row" flexShrink={0}>
            <text fg={color.accent} flexGrow={1}>
              <b>
                {panel() === "approval" ? "需要确认" : panel() === "sessions"
                  ? "历史会话"
                  : panel() === "files"
                    ? "生成文件"
                    : panel() === "help"
                      ? "操作说明"
                      : display(preview().path)}
              </b>
            </text>
            <text fg={color.muted} onMouseDown={closePanel}>
              {panel() === "approval" && approvalDetails() ? "Esc 返回" : "Esc 收起"}
            </text>
          </box>
          <Show when={panel() === "approval"}>
            <text fg={color.warning} flexShrink={0}>操作尚未执行。此决定适用于下列全部调用。</text>
            <scrollbox ref={approvalScroll} flexGrow={1} minHeight={1} scrollX={false}>
              <text fg={color.text} wrapMode="char">{current()?.approval
                ? (approvalDetails() ? approvalText(current()!.approval!) : approvalSummary(current()!.approval!))
                : "当前没有待审批操作"}</text>
            </scrollbox>
            <For each={[approvalDetails() ? "返回摘要" : "查看完整详情", "允许本次执行 (A)", "拒绝本次执行 (R)"]}>
              {(label, index) => <text
                id={`approval-action-${index()}`}
                fg={operation() ? color.muted : approvalAction() === index() ? color.accent : color.text}
                bg={approvalAction() === index() ? "#293b49" : color.panel}
                flexShrink={0}
                onMouseDown={(event) => { if (event.button === 0) chooseApproval(index()); }}
              >{approvalAction() === index() ? "▶ " : "  "}[{label}]</text>}
            </For>
            <text fg={color.muted} flexShrink={0}>方向键选择 · Enter 确认 · PgUp/PgDn 滚动</text>
            <Show when={operation()}><text fg={color.accent} flexShrink={0}>正在提交决定，请稍候…</text></Show>
            <Show when={error()}><text fg={color.error} flexShrink={0}>{error()}</text></Show>
          </Show>
          <Show when={panel() === "sessions"}>
            <input
              focused
              value={query()}
              placeholder="筛选本页会话标题或 ID…"
              onInput={(text) => {
                setQuery(text);
                setSessionIndex(0);
              }}
              backgroundColor={color.background}
              textColor={color.text}
            />
            <scrollbox ref={sessionsScroll} flexGrow={1} scrollX={false}>
              <For each={visibleSessions()}>
                {(item, index) => (
                  <box
                    id={`session-${item.thread_id}`}
                    backgroundColor={
                      index() === sessionIndex() ? "#293b49" : color.panel
                    }
                    paddingX={1}
                    paddingY={1}
                    onMouseDown={() => {
                      void resume(item.thread_id);
                    }}
                  >
                    <text fg={color.text}>{display(item.title)}</text>
                    <text fg={color.muted}>
                      {display(item.updated_at)} {item.thread_id.slice(0, 12)}
                    </text>
                  </box>
                )}
              </For>
              <Show when={visibleSessions().length === 0}>
                <text fg={color.muted}>本页没有匹配的会话。</text>
              </Show>
            </scrollbox>
            <text fg={color.muted}>
              ↑↓ 选择 · Enter 恢复 · PgUp/PgDn 翻页 · 第{" "}
              {Math.floor(offset() / 20) + 1} 页
              {hasMore() ? "，还有下一页" : ""}
            </text>
          </Show>
          <Show when={panel() === "files"}>
            <Show
              when={artifacts().length}
              fallback={
                <text fg={color.muted}>当前会话暂未发现生成文件。</text>
              }
            >
              <select
                focused
                flexGrow={1}
                options={artifacts().map((path) => ({
                  name: display(path),
                  description: "Enter 预览文件",
                  value: path,
                }))}
                backgroundColor={color.panel}
                textColor={color.text}
                selectedBackgroundColor="#293b49"
                onSelect={(_, option) => {
                  if (typeof option?.value === "string")
                    void readFile(option.value);
                }}
              />
            </Show>
          </Show>
          <Show when={panel() === "preview"}>
            <scrollbox ref={previewScroll} flexGrow={1} scrollX={false}>
              <Show
                when={preview().markdown}
                fallback={
                  <text fg={color.text}>{display(preview().content)}</text>
                }
              >
                <markdown
                  content={display(preview().content)}
                  syntaxStyle={syntax}
                  conceal
                  fg={color.text}
                  tableOptions={{
                    wrapMode: "word",
                    cellPaddingX: 1,
                    borderColor: color.border,
                  }}
                />
              </Show>
            </scrollbox>
            <text fg={preview().truncated ? color.warning : color.muted}>
              {preview().truncated
                ? "内容已截断，完整内容请打开对应文件。 "
                : ""}
              PgUp/PgDn 滚动 · Ctrl+Y 复制路径
            </text>
          </Show>
          <Show when={panel() === "help"}>
            <scrollbox flexGrow={1}>
              <For each={commands}>
                {(item) => (
                  <text fg={color.text}>
                    {item.name.padEnd(12)} {item.description}
                  </text>
                )}
              </For>
              <text fg={color.muted}>
                {
                  "\nEnter 发送，Ctrl+J 始终换行。\nShift+Enter / Alt+Enter 在支持扩展键盘协议的终端中换行。\nAlt+↑↓ 浏览本次启动中的输入历史。Tab 补全 / 命令。\n鼠标滚轮或 PgUp/PgDn 阅读，Ctrl+End 回到底部。\n点击工具行或 Ctrl+T 展开参数与结果。\n选中文字后 Ctrl+C 请求复制，需要终端支持 OSC52。\n执行时 Esc 或 Ctrl+C 请求取消，等待在途操作结束。\nCtrl+Q 退出，等待后台完成取消与持久化。\n会话搜索仅筛选当前页，可翻页查看更早会话。"
                }
              </text>
            </scrollbox>
          </Show>
          <Show when={operation() && panel() !== "approval"}>
            <text fg={color.accent}>正在加载…</text>
          </Show>
        </box>
      </Show>
    </box>
  );
}
