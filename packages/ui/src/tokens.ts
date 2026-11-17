/**
 * Design tokens shared by the admin dashboard and the field app (from the approved prototype).
 * Text colours meet WCAG AA (4.5:1) on white and on their status backgrounds.
 */
export const colors = {
  brand: { navy: "#0A1628", teal: "#00BFA5", tealText: "#0B5B53" },
  surface: { page: "#F6F7F9", card: "#FFFFFF", subtle: "#F9FAFB", hover: "#F2F4F7" },
  border: { default: "#E4E7EC", strong: "#D0D5DD", divider: "#EAECF0" },
  text: { primary: "#101828", body: "#344054", secondary: "#475467", muted: "#667085" },
} as const;

export const font = {
  family: "Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
} as const;

export const radius = { sm: 6, md: 8, lg: 12 } as const;

export type Tone = "success" | "info" | "warning" | "danger" | "neutral";

export const tones: Record<Tone, { bg: string; fg: string; dot: string }> = {
  success: { bg: "#ECFDF3", fg: "#067647", dot: "#17B26A" },
  info: { bg: "#EFF8FF", fg: "#175CD3", dot: "#2E90FA" },
  warning: { bg: "#FFFAEB", fg: "#B54708", dot: "#F79009" },
  danger: { bg: "#FEF3F2", fg: "#B42318", dot: "#D92D20" },
  neutral: { bg: "#F2F4F7", fg: "#344054", dot: "#98A2B3" },
};
