/** Places, back, zoom and (for 3D) the auto-focus switch, above the live view. */
import { PlacesMenu } from './PlacesMenu';
import type { Place } from './places';
import { useNavigation } from './store';

export const ZOOM_IN = 0.75; // camera distance factor

export function NavigationToolbar({
  places,
  showAutoFocus = false,
}: {
  places: readonly Place[] | undefined;
  showAutoFocus?: boolean;
}) {
  const { go, canGoBack, autoFocus, setAutoFocus } = useNavigation();
  const zoom = (factor: number) => {
    go({ kind: 'zoom', factor });
  };
  return (
    <div role="toolbar" aria-label="Navigation" className="flex flex-wrap items-center gap-2">
      <PlacesMenu
        places={places}
        onSelect={(place) => {
          go({ kind: 'place', place });
        }}
      />
      <button
        type="button"
        className="btn-secondary"
        disabled={!canGoBack}
        onClick={() => {
          go({ kind: 'back' });
        }}
      >
        Back to previous view
      </button>
      <button
        type="button"
        className="btn-secondary w-11"
        aria-label="Zoom in"
        disabled={!places}
        onClick={() => {
          zoom(ZOOM_IN);
        }}
      >
        +
      </button>
      <button
        type="button"
        className="btn-secondary w-11"
        aria-label="Zoom out"
        disabled={!places}
        onClick={() => {
          zoom(1 / ZOOM_IN);
        }}
      >
        −
      </button>
      {showAutoFocus && (
        <label className="flex min-h-touch items-center gap-2 text-sm text-muted">
          <input
            type="checkbox"
            checked={autoFocus}
            onChange={(e) => {
              setAutoFocus(e.target.checked);
            }}
          />
          Auto-focus new incidents
        </label>
      )}
    </div>
  );
}
