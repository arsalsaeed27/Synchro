/** The small card that names the road under the pointer. */
export function RoadCard({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <div
      role="status"
      className="pointer-events-none absolute left-2 top-2 z-10 max-w-xs rounded border border-border bg-header px-3 py-2 text-sm"
    >
      {text}
    </div>
  );
}
