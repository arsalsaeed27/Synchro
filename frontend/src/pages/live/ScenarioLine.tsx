/** "Scenario: Morning peak (synchro_town)", showing only what the run actually has. */
export function ScenarioLine({
  scenario,
  map,
}: {
  scenario: string | null | undefined;
  map: string | null | undefined;
}) {
  const text = scenario
    ? `Scenario: ${scenario}${map ? ` (${map})` : ''}`
    : map
      ? `Map: ${map}`
      : null;
  return text === null ? null : <p className="mb-1 text-sm font-medium">{text}</p>;
}
