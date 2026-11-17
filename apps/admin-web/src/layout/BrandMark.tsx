/** Product mark: teal tile, navy location pin with NFC waves (same mark as the field app). */
export function BrandMark({ size = 32 }: { size?: number }) {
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
