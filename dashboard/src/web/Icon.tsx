// The icons of the design. They are decoration: the words next to them say the same.
const PATHS = {
  decide: 'M4 5h16v14H4z M8 12l3 3 5-6',
  library: 'M4 4h6v16H4z M14 4h6v16h-6z',
  back: 'M15 5l-7 7 7 7',
  chat: 'M4 5h16v11H10l-5 4v-4H4z',
  warning: 'M12 4l9 16H3z M12 10v4 M12 16.8v.4',
} as const;

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg
      className="ic"
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinejoin="round"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
