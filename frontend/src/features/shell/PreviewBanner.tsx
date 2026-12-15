/**
 * The strip across the top of the window on a preview of a pull request
 * (Decision 0045, point 8): what this copy of the site is, and that what is
 * made on it is thrown away. docs/UI.md fixes its place and words.
 */
export function PreviewBanner({ pullRequest, source }: { pullRequest: number; source: string }) {
  return (
    <section className="fc-preview" aria-label="Test copy">
      <p>
        This is a test copy of{" "}
        <a href={`${source}/pull/${pullRequest}`} target="_blank" rel="noopener noreferrer">
          pull request {pullRequest}
          <span className="fc-visually-hidden"> (opens in a new tab)</span>
        </a>
        . Anything you make here is thrown away.
      </p>
    </section>
  );
}
