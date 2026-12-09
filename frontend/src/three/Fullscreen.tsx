/** The full-screen button of the 3D view: an icon only, named by its tooltip. */

// four corners: pointing out to enlarge, pointing in to shrink back
const OUTWARD = 'M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5';
const INWARD = 'M8 3v5H3 M16 3v5h5 M21 16h-5v5 M3 16h5v5';

export function FullscreenButton({ full, toggle }: { full: boolean; toggle: () => void }) {
  const label = full ? 'Exit full screen' : 'Full screen';
  return (
    <button
      type="button"
      className="btn-secondary absolute right-2 top-2 z-10 flex items-center justify-center px-2"
      aria-label={label}
      title={label}
      onClick={toggle}
    >
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        aria-hidden="true"
        data-icon={full ? 'inward' : 'outward'}
      >
        <path d={full ? INWARD : OUTWARD} />
      </svg>
    </button>
  );
}
