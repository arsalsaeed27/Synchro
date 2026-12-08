/** The "Full screen" button of the 3D view. */
export function FullscreenButton({ full, toggle }: { full: boolean; toggle: () => void }) {
  return (
    <button type="button" className="btn-secondary absolute right-2 top-2 z-10" onClick={toggle}>
      {full ? 'Exit full screen' : 'Full screen'}
    </button>
  );
}
