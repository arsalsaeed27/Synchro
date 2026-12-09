/** "Scenario: Morning peak (synchro_town)", showing only what the run actually has. */
export function ScenarioLine({
  scenario,
  map,
  hours,
}: {
  scenario: string | null | undefined;
  map: string | null | undefined;
  hours?: string;
}) {
  const text = scenario
    ? `Scenario: ${scenario}${map ? ` (${map})` : ''}`
    : map
      ? `Map: ${map}`
      : null;
  if (text === null) return null;
  return <p className="mb-1 text-sm font-medium">{hours ? `${text} · ${hours}` : text}</p>;
}
