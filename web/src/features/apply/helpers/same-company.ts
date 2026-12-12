/** The code of the api's warning that names another application to the same company (A28). */
export const SAME_COMPANY = "same_company";
/** The code of the api's warning that the same job has another application (A44). */
export const SAME_JOB = "same_job";

/**
 * The sentences of a start's warnings that name the person's other applications there: the
 * same job first (A44), then the same company (A28).
 */
export function sameCompanyOf(
  warnings: readonly { code: string; sentence: string }[],
): string[] {
  const of = (code: string) =>
    warnings
      .filter((warning) => warning.code === code)
      .map((warning) => warning.sentence);
  return [...of(SAME_JOB), ...of(SAME_COMPANY)];
}
