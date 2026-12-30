/** GitHub's forms for problems and new features, which are in .github/ISSUE_TEMPLATE. */
const FORMS = "https://github.com/TeodorSameisky/PartStudio/issues/new/choose";

/**
 * Where somebody reports an issue, with the technical facts filled in. Everybody on the internet
 * can read it there, so nothing goes along about the person, the page or the parts.
 */
export function issueAddress(commit: string): string {
  // Each name is the id of a field in the forms.
  const facts = new URLSearchParams({ version: commit, browser: navigator.userAgent });
  return `${FORMS}?${facts}`;
}
