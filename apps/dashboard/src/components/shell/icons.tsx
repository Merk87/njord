// Line icons for the tab bar and the top bar. 20px, current colour, hidden from assistive technology
// (the label next to them names the destination).
const base = { 'aria-hidden': true, viewBox: '0 0 20 20', fill: 'none', stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round' } as const

export const HomeIcon = () => (
  <svg {...base}>
    <path d="M3.5 9 10 3.5 16.5 9v7a1 1 0 0 1-1 1h-3.5v-5h-4v5H4.5a1 1 0 0 1-1-1z" />
  </svg>
)
export const InboxIcon = () => (
  <svg {...base}>
    <path d="M3 11.5 5 4.5h10l2 7v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z" />
    <path d="M3 11.5h4l1 2h4l1-2h4" />
  </svg>
)
export const AccountsIcon = () => (
  <svg {...base}>
    <rect x="2.5" y="4.5" width="15" height="11" rx="2" />
    <path d="M2.5 8.5h15" />
  </svg>
)
export const TransactionsIcon = () => (
  <svg {...base}>
    <path d="M4 5.5h12M4 10h12M4 14.5h8" />
  </svg>
)
export const MoreIcon = () => (
  <svg {...base}>
    <circle cx="4.5" cy="10" r="1" fill="currentColor" />
    <circle cx="10" cy="10" r="1" fill="currentColor" />
    <circle cx="15.5" cy="10" r="1" fill="currentColor" />
  </svg>
)
export const GearIcon = () => (
  <svg {...base}>
    <path d="M8.6 2.5h2.8l.4 2.1 1.5.9 2-.8 1.4 2.4-1.6 1.4v1.8l1.6 1.4-1.4 2.4-2-.8-1.5.9-.4 2.1H8.6l-.4-2.1-1.5-.9-2 .8-1.4-2.4 1.6-1.4V9.1L3.3 7.7l1.4-2.4 2 .8 1.5-.9z" />
    <circle cx="10" cy="10" r="2.4" />
  </svg>
)
export const SearchIcon = () => (
  <svg {...base}>
    <circle cx="9" cy="9" r="5.5" />
    <path d="m13 13 4 4" />
  </svg>
)
export const BackIcon = () => (
  <svg {...base}>
    <path d="M12 4.5 6.5 10l5.5 5.5" />
  </svg>
)
