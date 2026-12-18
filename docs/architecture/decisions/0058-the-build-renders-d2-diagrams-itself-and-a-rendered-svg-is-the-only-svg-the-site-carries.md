# Decision 0058 — The build renders D2 diagrams itself, and a rendered SVG is the only SVG the site carries

**Status:** Proposed.

**Current architecture:** [Layout and conventions](../layout-and-conventions.md#the-docs-as-a-site).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of showing diagrams in the docs site, facing a builder that left every SVG out because a browser runs the script one may hold, we chose to have the builder render D2 sources itself into the source it assembles and to carry only those SVGs, each checked for script, to achieve diagrams kept as text with nothing rendered in the repository, accepting that a full build needs d2 and that an icon is a file among the docs.

## Context

Today the docs site shows no diagrams, the repository holds no D2 file, and the builder leaves every SVG out of the site.

[Decision 0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) said in its point 10 that diagrams were to come in a later change, which would bring into this repository's builder the step of the owner's tortok repository that rendered D2 diagrams. The owner had asked for it on 2026-12-15: "lets also use the doc build step from tortok, as it has D2 diagram generation in, which we could make use of!"

What tortok did, read on 2026-12-16:

- `docs/scripts/render-diagrams.sh` rendered every `docs/architecture/diagrams/<name>.d2` to `<name>.svg` beside it, with three flags for the ELK layout. A file whose name started with `_` was a shared piece that diagrams imported. Git ignored the SVGs, and the script failed on an SVG whose source was gone.
- Its `build-book.py` ran that script before it assembled the site.
- Its `doctool.py` let a link to `<name>.svg` stand when `<name>.d2` was beside it (`is_rendered_diagram`).
- Its workflow installed d2 0.9.0 from the release on GitHub and checked the archive against a pinned SHA-256.

What stood in this repository on 2026-12-16:

- `build-book.py` copied the pages and raster images under `docs/` into `.book/src` and wrote nothing outside `.book/`. It left out every SVG, "because a browser runs the script one may hold". With `--source` it built another tree's documents as data. No workflow passed `--source`, and its tests did.
- Its `rewrite_links` pointed a link at GitHub when the target was in the source tree and not among the files the site carried. `--check` never asked whether a link's target existed. `doctool.py lint` did, and failed a link to a file that wasn't there.
- `doctool.py` was the same, byte for byte, as the starter copy in the owner's claude-project-discipline repository. A comment in `build-book.py` said it was kept as upstream had it. tortok's copy differed from that one by `is_rendered_diagram` and its one use.
- CI's Docs job and the `publish` job of `docs-site.yml` installed mdBook in a step both files held word for word, which a test ran against a stand-in for `curl`.

What d2 0.9.0 did, tried that day on scratch files on a laptop:

- An `icon:` that named a file outside the diagram's folder had that file embedded whole in the SVG, in an `<image>` element, with `--bundle=false` as well as without.
- A `link:` came out as an `<a>` element with the address given, a `javascript:` one included.
- On 2026-12-17, with `--bundle=false` and run from another folder: an `icon:` that named a file by a path relative to the diagram was found from the diagram's folder and embedded as a `data:` address, and so was the picture of a `shape: image`. An `icon:` with an `https:` address stayed that address, in an `<image>` element. A `link:` with a relative address was written as given.
- No output held a `<script>` or a `<foreignObject>` element.
- Two renders of one source were the same byte for byte.
- Without `--layout=elk`, d2 took the ELK flags without complaint and they changed nothing.
- In the design's review, with the network denied, d2 tried to fetch an `icon:` with an `https:` address at render time under the default bundling, and an import reached a `.d2` file outside the folder. mdBook 0.5.2 copied the files in its source that weren't Markdown, an SVG and a D2 file, into the site.

What stood between a diagram and the site, under [Decision 0057](0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md), which was proposed:

- A pull request's preview was built by the pull request's own builder, which a pull request could change, and `main`'s job checked the kinds, number and sizes of the files it published and not what they held (points 1 and 5).
- A preview was published only for a pull request whose author, and whoever started CI's run and that attempt, were maintainers, or once a maintainer's go-ahead named its head (point 3). `main`'s own site was built from `main`, which only the owner could push.
- `gh-pages` was left out of the ruleset ([Decision 0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md), point 2), so anything with write access could change the site with no build at all.
- A page showed a diagram as an image: mdBook 0.5.2 wrote an `img` element for one, seen in the design's review. The SVG Integration specification has a browser run no script in an SVG shown that way, follow no link in it and load nothing from outside it. That wasn't tried here. Opened at its own address, from a link in a page or in a new tab, an SVG was a document, and a browser ran what it held.
- In the review of 2026-12-17, d2 embedded an SVG file used as an icon whole, as a `data:` address, with the script it held. It embedded an icon once for each shape that used it: twelve uses of one picture of 120 KB gave an SVG of 1.9 MB. For an icon whose file was missing it wrote part of an SVG and exited 1. It wrote no `script` element and no attribute beginning `on` for anything tried, and wrote a `link:` of `JaVaScRiPt:` as given.
- In the review of the code, on 2026-12-18: for a diagram with `layers`, `scenarios` or `steps`, d2 wrote a folder of SVGs, one for each board, in place of the one file it was asked for, and exited 0.

The first draft of this record refused every icon, image and link. On 2026-12-17 the owner said: "that seems like an odd restriction, any SVGs could only come from our codebase, no?" and "I believe previews can only happen after a maintainer has approved".

On 2026-12-16 GitHub's record of the release gave `d2-v0.9.0-linux-amd64.tar.gz` as 18,020,287 bytes with the SHA-256 `5669ddc46b99e942cc96078f4a4e36d5e62103348f4c05179ede27802fdd87a9`, the one tortok pinned.

## Decision

1. **A diagram was a `.d2` file under `docs/` whose name didn't start with `_`.** By convention it was kept in `docs/architecture/diagrams/`, as tortok's were, and a file there whose name started with `_` was a shared piece. A page showed a diagram as an image whose target was `<name>.svg` beside the source, with the path the page needed from where it was. No SVG was committed. A `.d2` file outside `docs/` wasn't rendered, so a link to its SVG passed the linter and failed a full build as a link to nothing.
2. **`doctool.py lint` was to let a link to `<name>.svg` stand** when `<name>.d2` was beside it and the name didn't start with `_`, with tortok's `is_rendered_diagram`. This copy of `doctool.py` would then differ from upstream's by that function, as tortok's did, until upstream took it. `build-book.py --check` needed no change. Neither needed d2.
3. **The builder was to render.** When the source's `docs/` held a diagram, it was to copy into a temporary folder outside `.book/src`, laid out as under `docs/`, every `.d2` file there, shared pieces included, and every image file there: one of the raster kinds the site carried, or an `.svg`. Each was read with the guards a page was read with, and one over the size a carried file might be failed the build whether or not a diagram used it. The copied images went nowhere else, so the site still carried no SVG from the repository. The builder was to run `d2` on the copies once for each diagram, with `--layout=elk`, tortok's three ELK flags and `--bundle=false`, an environment of `PATH` and `HOME` alone, and 60 seconds for each diagram. d2 wrote each SVG into a second temporary folder, apart from the copies, so a render never met an SVG copied from the source. The builder wrote the SVGs into `.book/src`, each as `<name>.svg` where the pages expected it, only once every diagram had rendered and passed the check in point 5, so nothing of a render that failed was kept. A diagram was one board: one with `layers`, `scenarios` or `steps`, for which d2 wrote a folder of SVGs, failed the build, as did any render that ended well and left no SVG. It rendered once the folders a build cleared had been cleared, and before the pages were written. d2 was found on the `PATH` and run by its full path. A diagram that didn't compile failed the build and named the diagram by its path in the source, and so did a missing d2 when there was a diagram to render. An icon whose file wasn't among the copies failed the same way: one that was missing, or one named by a relative path that left `docs/`. d2 still embedded a file named by an absolute path from wherever it was on the machine. A tree with no diagram needed no d2, and nothing was copied for one.
4. **Each diagram's `<name>.svg` was added to the paths the site held before the pages' links were rewritten**, so a link to one stayed a relative link whatever lay beside the source. It wasn't added to the files copied from the source, where there was none. The kinds of file the site carried still left out `.svg`, so an SVG an author committed was never copied into the site.
5. **The builder was to check each SVG d2 wrote, before writing it into `.book/src`.** It read each one with Python's `html.parser`, as it read the built pages, and compared the names of elements and attributes in lower case, as that parser gave them. It failed the build for an SVG:
   - over the size a carried file might be, or not UTF-8;
   - with a `script` element, whatever prefix its name carried;
   - with an attribute whose name began `on`;
   - with an `href` or `xlink:href` that began `javascript:` once its entities were decoded, its white space and control characters removed and its letters lowercased;
   - with an `image` element whose `href` or `xlink:href` wasn't a `data:` address.

   A diagram therefore took an icon or an image from a file under `docs/`, which d2 embedded, and any link but a `javascript:` one. An icon named by a web address failed the build, with a message that said to keep it as a file: d2 was told to fetch nothing and left the address as it was, and a browser would never have loaded it into a page's image.
6. **d2 0.9.0 was to be installed in CI's Docs job and in `publish`**, in a step of its own beside mdBook's and of the same shape, held word for word in both files and run in a test against a stand-in for `curl`, with the SHA-256 above. The tests that rendered a diagram were to run in the Docs job, which failed them when d2 was missing, and to skip on a machine without it.
7. **A pull request's diagrams were rendered by its own builder in CI's Docs job**, as its pages were under [Decision 0057](0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md), so d2 read a pull request's files only in a job that couldn't write. `publish` rendered `main`'s.

## Alternatives considered

- **tortok's `render-diagrams.sh` unchanged** — rejected because here it needed a rule for git to ignore the SVGs, `.svg` among the kinds of file the site carried with an exception for one beside a `.d2`, and a second language under test. It rendered its own checkout's folder whatever `--source` named, and ran d2 on the source files past the guards the builder read a page with.
- **An image whose target was the `.d2` source, which the builder turned into the rendered SVG** — rejected because it left tortok's convention for a page, and the builder would have had to tell an image from a link. It would have needed no change to `doctool.py`, and the link would have held on GitHub.
- **Committing the rendered SVGs** — rejected because a committed SVG went stale when its source changed, and the builder's rule against carrying an SVG from the repository would have had to go.
- **Carrying what d2 wrote unchecked** — rejected because d2 wrote a `javascript:` address when a source asked, the SVG was served at its own address on the origin the docs site and every preview shared, and a check for script cost an author nothing.
- **Refusing every icon, image and link**, as this record's first draft did — rejected on the owner's word of 2026-12-17. A diagram reached the site from `main`, from a pull request whose author, and whoever started CI's run and that attempt, were maintainers, or on a maintainer's go-ahead that named its head, and anything with write access could change `gh-pages` without one. The ban guarded nothing those left open.
- **Letting d2 fetch an icon from a web address and embed it** — rejected because every build would then have asked another site for it, and two builds of one source could have differed.
- **Running d2 on the source tree in place** — rejected because the builder's contract was that nothing was followed out of the source, and a `.d2` there could have been a link to somewhere else.
- **Diagrams written in a page as fenced code, rendered by a preprocessor** — rejected because mdBook's preprocessors were off on purpose, and this needed one of the builder's own.
- **Leaving diagrams out** — rejected because the owner asked for them.

## Consequences

- A diagram was text in the repository, reviewed as a diff, and the site showed it rendered. A pull request's preview showed its diagrams.
- Once the docs held a diagram, a full build needed d2 on the machine. The linter and `--check` didn't.
- On GitHub, a page showed a broken image where a diagram was, as tortok's pages did. The image's text had to say what the diagram showed, and the prose had to stand without it.
- `doctool.py` here differed from upstream's by one function.
- A diagram took icons and images from files among the docs, and links. A link in a diagram wasn't followed from a page, which showed the diagram as an image, and was followed only when the SVG was opened by itself. The builder left a link's address as the author wrote it, so a link to a page of the site had to name the page as the site held it.
- A diagram was one board. One with `layers`, `scenarios` or `steps` failed the build.
- d2 embedded an icon whole, once for each shape that used it, so a diagram with many icons or large ones passed the size a carried file might be and failed the build.
- An SVG among the docs that a diagram used as an icon was carried inside the rendered one as a `data:` image, any script in it included. A browser showed such an image and ran nothing in it, under the same specification, which wasn't tried here either.
- An icon had to be a file under `docs/`, named by a path relative to its diagram. The project's own mark, kept with the frontend, had to be copied there before a diagram could show it.
- The Docs job and `publish` each downloaded 18 MB more.
- Rendering gave the same bytes each time, so a push that left the docs as they were still published nothing.
- The checks in point 5 read the SVG with Python's parser of HTML, which wasn't a parser of SVG. They were a guard on what d2 0.9.0 was seen to write, and what else d2 could be made to write wasn't known. They were no barrier for a preview, which a pull request's own builder built: what kept a harmful diagram off the site was that a maintainer had pushed it or had given a go-ahead to the head that held it. In the review's trials three ordinary diagrams, with containers, a Markdown label, a table, a sequence and a class from a shared piece, passed them.
- d2 opened any `.d2` file an import named, and embedded any file an icon named, by an absolute path or one with `..`, wherever it was on the machine, so the copies bounded what the builder read and not what d2 did. In `publish` it ran on `main`'s diagrams in a job whose checkout kept a token that could push `gh-pages`, which rested on `main`'s diagrams being `main`'s.

## Walk-back options

- **If upstream's `doctool.py` took `is_rendered_diagram`** — take upstream's copy again, and the comment in `build-book.py` can say again that it is upstream's copy.
- **If a link in a diagram had to work from a page** — have the builder show a diagram in an element that lets a browser follow its links, in a new decision that said what else that element let a diagram do.
- **If icons from a web address were wanted** — fetch each once into the repository, by hand or by a script, so a build still fetched nothing.
- **If the checks refused what d2 wrote for an ordinary diagram** — read what it wrote, and narrow the check to it.
- **If d2's release or its archive's layout changed** — move the pin and the step's member path together, checking the SHA-256 against GitHub's record of the release.
- **If rendering in the builder proved the wrong place** — tortok's script was the other way, with the changes the first alternative lists.

## Links

- [Decision 0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) — point 10, which this decision carried out, and the rule that the site carried no SVG from the repository.
- [Decision 0057](0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md) — a pull request's docs were built by its own builder in CI's Docs job.
- [Publish the docs site](../../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md) — WS5.
