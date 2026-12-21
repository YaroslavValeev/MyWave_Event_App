type WaveMarkProps = {
  className?: string;
  title?: string;
};

export function WaveMark({ className, title = "MyWave Event" }: WaveMarkProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 48 48"
      role="img"
      aria-label={title}
      focusable="false"
    >
      <rect width="48" height="48" rx="14" fill="#08343c" />
      <path
        d="M8 30c5.2-8.4 9.4-12.6 14.2-12.6S31.4 21.6 38 30"
        fill="none"
        stroke="#5eead4"
        strokeWidth="3.2"
        strokeLinecap="round"
      />
      <path
        d="M10 36c4.6-5.4 8.4-8 13.4-8s9 2.6 14.6 8"
        fill="none"
        stroke="#99f6e4"
        strokeWidth="2.4"
        strokeLinecap="round"
        opacity="0.85"
      />
      <circle cx="24" cy="16.5" r="3.1" fill="#f0fdfa" />
    </svg>
  );
}
