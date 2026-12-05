import { mixIsValid, mixTotal, type ScenarioDraft } from '@/lib/scenarioForm';
import { VEHICLE_TYPES } from '@/lib/validation';

interface Props {
  readonly mix: ScenarioDraft['mix'];
  readonly onChange: (mix: ScenarioDraft['mix']) => void;
}

export function VehicleMix({ mix, onChange }: Props) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">Vehicle mix (must add up to 100 %)</legend>
      {VEHICLE_TYPES.map((type) => (
        <label key={type} className="flex items-center gap-3 text-sm">
          <span className="w-24 capitalize">{type}</span>
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            className="min-h-touch flex-1 accent-accent"
            value={mix[type] ?? 0}
            onChange={(e) => {
              onChange({ ...mix, [type]: Number(e.target.value) });
            }}
          />
          <span className="w-14 text-right">{mix[type] ?? 0} %</span>
        </label>
      ))}
      <p role="status" className={mixIsValid(mix) ? 'text-good-light' : 'text-bad-light'}>
        Total: {mixTotal(mix)} %
      </p>
    </fieldset>
  );
}
