/** The code of the api's warning that names another application to the same company (A28). */
export const SAME_COMPANY = "same_company";

/** The sentences of a start's warnings that name the person's other applications there. */
export function sameCompanyOf(
  warnings: readonly { code: string; sentence: string }[],
): string[] {
  return warnings
    .filter((warning) => warning.code === SAME_COMPANY)
    .map((warning) => warning.sentence);
}
