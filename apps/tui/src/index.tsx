import { parseArgs } from "node:util";
import { resolve } from "node:path";
import { createCliRenderer } from "@opentui/core";
import { render } from "@opentui/solid";
import { App } from "./app";
import { BridgeTransport } from "./transport";
import { DemoTransport } from "./demo";

const { values } = parseArgs({
  args: Bun.argv.slice(2),
  options: {
    workspace: { type: "string", default: process.cwd() },
    "trace-dir": { type: "string", default: "runs" },
    "recursion-limit": { type: "string", default: "16" },
    "thread-id": { type: "string" },
    continue: { type: "boolean", default: false },
    demo: { type: "boolean", default: false },
  },
  strict: true,
});
if (values.continue && values["thread-id"])
  throw new Error("--continue 与 --thread-id 只能选择一项");
const limit = Number(values["recursion-limit"]);
if (!Number.isSafeInteger(limit) || limit < 1)
  throw new Error("recursion-limit 必须为正整数");
const transport = values.demo ? new DemoTransport() : new BridgeTransport();
let renderer: Awaited<ReturnType<typeof createCliRenderer>> | undefined;
let exiting: Promise<void> | undefined;
async function exit(): Promise<void> {
  if (!exiting)
    exiting = (async () => {
      await transport.close();
      renderer?.destroy();
      await renderer?.closed;
    })();
  return exiting;
}
async function fail(error: unknown): Promise<void> {
  process.exitCode = 1;
  await exit();
  process.stderr.write(
    `TUI 已停止 ${error instanceof Error ? error.message : "未知错误"}\n`,
  );
}
process.on("uncaughtException", (error) => {
  void fail(error);
});
process.on("unhandledRejection", (error) => {
  void fail(error);
});
process.on("SIGINT", () => {
  void exit();
});
process.on("SIGTERM", () => {
  void exit();
});
process.on("SIGHUP", () => {
  void exit();
});
try {
  renderer = await createCliRenderer({
    exitOnCtrlC: false,
    exitSignals: [],
    useKittyKeyboard: {},
    useMouse: true,
  });
  await render(
    () => (
      <App
        transport={transport}
        demo={values.demo}
        onExit={exit}
        initialize={{
          workspace: resolve(values.workspace),
          trace_dir: resolve(values["trace-dir"]),
          recursion_limit: limit,
          ...(values["thread-id"] ? { thread_id: values["thread-id"] } : {}),
          continue_session: values.continue,
        }}
      />
    ),
    renderer,
  );
} catch (error) {
  await exit();
  process.stderr.write(
    `TUI 启动失败 ${error instanceof Error ? error.message : "未知错误"}\n`,
  );
  process.exitCode = 1;
}
