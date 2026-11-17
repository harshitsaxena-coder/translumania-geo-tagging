/** Inline stroke icons (no icon font, no network). Decorative: hidden from screen readers. */
import type { ReactNode } from "react";

function Svg({ size = 20, children }: { size?: number; children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

type IconProps = { size?: number };

export const CheckIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M5 12l5 5 9-10" />
  </Svg>
);
export const AlertIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M12 7v6" />
    <path d="M12 17h.01" />
  </Svg>
);
export const CrossIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);
export const InfoIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 8h.01M11 12h1v4h1" />
  </Svg>
);
export const WarnIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M12 3l9.5 17H2.5z" />
    <path d="M12 10v4M12 17h.01" />
  </Svg>
);
export const ChevronIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M9 6l6 6-6 6" />
  </Svg>
);
export const CameraIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M4 8h3l2-3h6l2 3h3v11H4z" />
    <circle cx="12" cy="13" r="3.5" />
  </Svg>
);
export const PhoneTapIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <rect x="7" y="2.5" width="10" height="19" rx="2.2" />
    <path d="M11 18.5h2M19.5 8.5a5 5 0 0 1 0 7M4.5 8.5a5 5 0 0 0 0 7" />
  </Svg>
);
export const ShieldIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6z" />
    <path d="M9 12l2 2 4-4" />
  </Svg>
);
export const WifiOffIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M3 3l18 18M8.5 16.5a5 5 0 0 1 7 0M5 13a10 10 0 0 1 5-2.7M14 10.3A10 10 0 0 1 19 13M12 20h.01" />
  </Svg>
);
export const NfcIcon = ({ size }: IconProps) => (
  <Svg size={size}>
    <path d="M6 8.5a8 8 0 0 1 0 7M9.5 6a12 12 0 0 1 0 12M13 3.5a16 16 0 0 1 0 17" />
  </Svg>
);

/** Product mark: teal tile, navy location pin with NFC waves. Same mark in both apps. */
export function BrandMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 36 36" aria-hidden="true" focusable="false">
      <rect width="36" height="36" rx="10" fill="#00BFA5" />
      <g
        fill="none"
        stroke="#0A1628"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M18 29s-8-7-8-13a8 8 0 0 1 16 0c0 6-8 13-8 13z" />
        <path d="M15 15.5a4 4 0 0 1 6 0" />
        <path d="M16.8 17.6a1.6 1.6 0 0 1 2.4 0" />
      </g>
    </svg>
  );
}
