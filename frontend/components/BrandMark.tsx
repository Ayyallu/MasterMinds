/** The MasterMinds mark: four answer bubbles, one filled. Flat, one colour. */
export function BrandMark({ size = 34 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 34 34" aria-hidden="true">
      <rect width="34" height="34" rx="9" fill="#4f46e5" />
      <rect x="0.5" y="0.5" width="33" height="33" rx="8.5" fill="none" stroke="#fff" strokeOpacity="0.22" />
      <g fill="none" stroke="#fff" strokeWidth="2">
        <circle cx="12" cy="12" r="3.5" />
        <circle cx="12" cy="22" r="3.5" />
        <circle cx="22" cy="22" r="3.5" />
      </g>
      <circle cx="22" cy="12" r="4.5" fill="#fff" />
    </svg>
  );
}
