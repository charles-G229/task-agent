import { SyntaxStyle, type CliRenderer } from "@opentui/core";
export const color = {
  background: "#11151d",
  panel: "#191f2b",
  border: "#344052",
  text: "#d8e0ed",
  muted: "#8997ac",
  accent: "#7dd3c0",
  blue: "#91bfff",
  warning: "#e9be75",
  error: "#f39b9b",
};
export function markdownStyle(renderer: CliRenderer): SyntaxStyle {
  return SyntaxStyle.fromStyles(
    {
      default: { fg: color.text },
      "markup.heading": { fg: color.accent, bold: true },
      "markup.strong": { fg: color.text, bold: true },
      "markup.italic": { italic: true },
      "markup.link": { fg: color.blue, underline: true },
      "markup.raw": { fg: color.warning },
      "markup.list": { fg: color.accent },
      "punctuation.special": { fg: color.muted },
      keyword: { fg: "#c4a6ee" },
      string: { fg: color.accent },
      comment: { fg: color.muted },
      number: { fg: color.warning },
      function: { fg: color.blue },
    },
    renderer.nativeScene,
  );
}
