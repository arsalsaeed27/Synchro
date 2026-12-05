/** Camera presets and the quality toggle, as ordinary buttons over the canvas. */
import { PRESETS, availablePresets, type PresetId } from './cameraPresets';
import type { Quality } from './quality';

interface Props {
  /** Null after a jump to a place or an incident. */
  readonly preset: PresetId | null;
  readonly junctionName: string | undefined;
  readonly hasAmbulance: boolean;
  readonly quality: Quality;
  readonly onPreset: (preset: PresetId) => void;
  readonly onQuality: (quality: Quality) => void;
}

export function Controls(props: Props) {
  const available = availablePresets(props.hasAmbulance);
  return (
    <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
      <div role="group" aria-label="Camera" className="flex flex-wrap gap-1">
        {PRESETS.map((p) => (
          <button
            key={p.id}
            type="button"
            className={props.preset === p.id ? 'btn-primary' : 'btn-secondary'}
            aria-pressed={props.preset === p.id}
            disabled={!available.includes(p.id)}
            title={p.id === 'junction' ? 'Press again for the next junction' : undefined}
            onClick={() => {
              props.onPreset(p.id);
            }}
          >
            {p.id === 'junction' && props.preset === 'junction' && props.junctionName
              ? props.junctionName
              : p.label}
          </button>
        ))}
      </div>
      <label className="ml-auto flex items-center gap-2 text-muted">
        Quality
        <select
          className="input w-auto"
          value={props.quality}
          onChange={(e) => {
            props.onQuality(e.target.value === 'low' ? 'low' : 'high');
          }}
        >
          <option value="high">High</option>
          <option value="low">Low</option>
        </select>
      </label>
      <span className="text-muted">Drag to orbit, right-drag to move, scroll to zoom.</span>
    </div>
  );
}
