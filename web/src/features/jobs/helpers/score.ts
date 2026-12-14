/**
 * The score a posting shows first (jobs J49): the blend of the keyword fit with the assistant's
 * career and culture reading when the posting has one, else the keyword fit. The Jobs list's
 * "Best match" order is by the same score (the api's `shown_score`).
 */
export function shownScore(job: { fit: number | null; blend: number | null }): {
  label: "Blend" | "Fit";
  value: number | null;
} {
  return job.blend !== null
    ? { label: "Blend", value: job.blend }
    : { label: "Fit", value: job.fit };
}
