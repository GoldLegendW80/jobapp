/**
 * A group's name with its count in a small pill, read by a screen reader as "Waiting for you (2)",
 * the name the group's region keeps.
 */
export function GroupTitle({ label, count }: { label: string; count: number }) {
  return (
    <span className="inline-flex items-center gap-2">
      {label}{" "}
      <span
        aria-hidden="true"
        className="inline-flex min-w-6 items-center justify-center rounded-full bg-secondary px-2 py-0.5 text-sm font-semibold tabular-nums"
      >
        {count}
      </span>
      <span className="sr-only">({count})</span>
    </span>
  );
}
