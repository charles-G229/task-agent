import { describe, expect, test } from "bun:test";
import { display, message, parseFrame, session } from "../src/protocol";

describe("JSONL protocol boundary", () => {
  test("optional null identifiers from LangChain are omitted", () => {
    expect(
      message({
        role: "assistant",
        text: "你好",
        id: null,
        name: null,
        tool_call_id: null,
      }),
    ).toEqual({ role: "assistant", text: "你好", truncated: false });
  });
  test("truncated history and messages retain their marker", () => {
    const state = session({
      thread_id: "t",
      title: "标题",
      workspace: "/tmp",
      model: "test",
      pending: true,
      truncated: true,
      messages: [{ role: "tool", text: "{}", truncated: true }],
    });
    expect(state.truncated).toBe(true);
    expect(state.messages[0].truncated).toBe(true);
  });
  test("malformed response and event envelopes are rejected", () => {
    expect(() =>
      parseFrame({ version: 2, type: "event", event: "ready", data: {} }),
    ).toThrow();
    expect(() =>
      parseFrame({
        version: 1,
        type: "response",
        request_id: "1",
        ok: true,
        result: [],
      }),
    ).toThrow();
    expect(() =>
      parseFrame({
        version: 1,
        type: "response",
        request_id: "1",
        ok: false,
        error: {},
      }),
    ).toThrow();
    expect(() =>
      parseFrame({ version: 1, type: "event", event: "ready", data: null }),
    ).toThrow();
  });
  test("error response keeps the recoverable message", () => {
    expect(
      parseFrame({
        version: 1,
        type: "response",
        request_id: "2",
        ok: false,
        error: { code: "busy", message: "会话正在执行" },
      }),
    ).toEqual({
      version: 1,
      type: "response",
      request_id: "2",
      ok: false,
      error: { code: "busy", message: "会话正在执行" },
    });
  });
  test("terminal escape content is stripped while Chinese and newlines survive", () => {
    expect(display("\u001b[31m中文\u001b[0m\n第二行\u0007")).toBe(
      "中文\n第二行",
    );
    expect(display("\u001b]52;c;ZXh0ZXJuYWw=\u0007报告")).toBe("报告");
  });
});
