import { tones, type Tone } from "@geo/ui";
import { Tag } from "antd";
import type { ReactNode } from "react";

/** Status pill: colour, plus the word (never colour alone). */
export function ToneTag({ tone, children }: { tone: Tone; children: ReactNode }) {
  const t = tones[tone];
  return (
    <Tag variant="filled" style={{ background: t.bg, color: t.fg, fontWeight: 600, margin: 0 }}>
      {children}
    </Tag>
  );
}
