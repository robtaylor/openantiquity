# Decision 0059 — A mention keeps a thumbnail only from YouTube's and Vimeo's image hosts

**Status:** Proposed.

**Current architecture:** [Evidence and discussion, "Previews"](../evidence-and-discussion.md#previews).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of mentions, which fetch a title, author and picture for any address a member gives, facing a page's own image, served from a site the member chose, which would learn who looked at the finding, we chose to keep a thumbnail only on https and only from YouTube's and Vimeo's image hosts, to keep readers' visits from reaching sites members pick, accepting that mentions of articles and papers show no picture.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `services/unfurl.py` keeps a thumbnail only when its host matches `_VIDEO_IMAGE_HOSTS`, and the content security policy's `img-src` lists those hosts (`VIDEO_IMAGE_HOSTS`) beside the map's tile hosts and the site's own.

Mentions were built on 2026-11-10 (commit `25d0f1c`), fetching a page's Open Graph tags. A fix the same day (commit `b008a09`) said: "A page's own image is no longer kept." The security review of 2026-11-12 (commit `5617503`) limited the content security policy's images to the map hosts and "video thumbnails from YouTube's and Vimeo's image hosts". The contract said (line 470 at `d57a830`): "Thumbnails are kept only on https and only from YouTube's and Vimeo's image hosts: a page's own image is never kept, because the member chose its site and it would learn who looked at the finding."

## Decision

1. A mention kept a thumbnail only on https and only from YouTube's and Vimeo's image hosts.
2. A page's own image was never kept.

## Alternatives considered

- **A page's own image kept from its Open Graph tags**, as first built — dropped in `b008a09`. The contract gives the reason: the member chose its site, and it would learn who looked at the finding.

## Consequences

- A reader's browser fetches images only from the map hosts and the two video image hosts, so a site a member chose doesn't learn who read a finding.
- A mention of an article, a paper or a podcast shows its title and site and no picture.

## Walk-back options

- **If pictures for pages are wanted** — fetch and serve them through the API, as photos are, so the site never sees the reader.

## Links

- Decision 0005 — sensitive findings are generalised by viewer.
