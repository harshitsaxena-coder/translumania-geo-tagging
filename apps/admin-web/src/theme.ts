import { colors, font, radius } from "@geo/ui";
import type { ThemeConfig } from "antd";

export const theme: ThemeConfig = {
  token: {
    colorPrimary: colors.brand.navy,
    colorLink: colors.brand.tealText,
    colorText: colors.text.primary,
    colorTextSecondary: colors.text.secondary,
    colorBorder: colors.border.strong,
    colorBorderSecondary: colors.border.default,
    colorBgLayout: colors.surface.page,
    fontFamily: `"Inter Variable", ${font.family}`,
    fontSize: 14,
    borderRadius: radius.md,
    borderRadiusLG: radius.lg,
    controlHeight: 40,
    controlOutline: "rgba(0, 191, 165, 0.25)",
  },
  components: {
    // Navy sidebar, teal-tinted selection: the same brand as the field app.
    Layout: { siderBg: colors.brand.navy, bodyBg: colors.surface.page },
    Menu: {
      darkItemBg: colors.brand.navy,
      darkSubMenuItemBg: colors.brand.navy,
      darkItemColor: "#C5CEDB",
      darkItemHoverColor: "#FFFFFF",
      darkItemHoverBg: "rgba(255, 255, 255, 0.06)",
      darkItemSelectedBg: "rgba(0, 191, 165, 0.16)",
      darkItemSelectedColor: "#FFFFFF",
      itemBorderRadius: 10,
      itemHeight: 44,
      iconSize: 16,
    },
    Table: {
      headerBg: colors.surface.subtle,
      headerColor: colors.text.secondary,
      cellPaddingBlock: 10,
      rowHoverBg: "#F9FAFB",
    },
    Card: { headerFontSize: 16 },
    Typography: { fontFamilyCode: "ui-monospace, SFMono-Regular, Menlo, monospace" },
    Button: { primaryShadow: "none", fontWeight: 600 },
    Modal: { titleFontSize: 18 },
    Statistic: { titleFontSize: 13, contentFontSize: 30 },
  },
};
