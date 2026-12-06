# Decision 0056 — Every photo is drawn again into a new file, one at a time in a process

**Status:** Proposed.

**Current architecture:** [Evidence and discussion, "Uploading"](../evidence-and-discussion.md#uploading).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of photos uploaded as evidence beside findings whose exact place may be protected, facing metadata such as a GPS position that would give a protected place away, and decompression bombs that could exhaust a small machine, we chose to copy every upload's pixels into a new image and save that, and to decode one upload at a time in each process, to make sure nothing but the picture survives and memory stays bounded, accepting that uploads queue and a busy process refuses one after 30 seconds.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `media.clean_image` is the only way bytes from a person reach storage, `MAX_SIDE` is 4096, and `DECODE_SLOTS` is 1.

Photo uploads were built on 2026-11-10 (commit `8273505`): "`POST /media` cleans every upload into a fresh JPEG or PNG with no metadata". The module's docstring says why metadata matters: "no EXIF, so no GPS position (which would defeat Decision 0005)".

The same day, commit `9a0e41a` measured what cleaning cost: "A 48 KB flat PNG claiming 7000 by 7000 pixels took about 480 MB to clean, and several at once could exhaust a small instance." It decoded a JPEG at a fraction of its size where that left enough pixels, scaled before copying, and decoded one upload at a time in the process, refusing one that waited more than 30 seconds with `uploads_busy`. "A 48 megapixel phone photo now peaks at about 130 MB over the process's own memory instead of 440."

The contract said (line 448 at `d57a830`): "The pixels are copied into a new image, turned the way the EXIF orientation says, scaled to at most 4096 pixels across and saved as a JPEG, or a PNG when it has transparency, so no EXIF, GPS, XMP, ICC profile or text survives."

## Decision

1. Every upload's pixels were copied into a new image, turned the way the EXIF orientation said, scaled to at most 4096 pixels across, and saved as a JPEG, or a PNG when it had transparency. Nothing else of the file was kept.
2. One upload was decoded at a time in each process. One that waited more than 30 seconds was refused with `uploads_busy`.
3. A JPEG was decoded at a half, a quarter or an eighth of its size where that left at least 3072 pixels across, and a picture over 4096 by 4096 pixels needed at least one byte of file for every 200 pixels.

## Alternatives considered

- **Several uploads decoded at once, at full size**, as first built — changed in `9a0e41a`, because a small file claiming a huge picture took about 480 MB and several at once could exhaust a small instance.

The alternatives weighed against drawing the picture again were not written down. The plan that asked for this record names removing the metadata from the uploaded file as the other way, but no record says it was weighed.

## Consequences

- No EXIF, GPS, XMP, ICC profile or text reaches storage, whatever the file held.
- A photo loses its colour profile, and a large one is scaled down.
- Uploads in one process wait for each other. A busy process refuses one after 30 seconds.

## Walk-back options

- **If uploads queue too long** — raise `DECODE_SLOTS` once the machine has the memory for it.

## Links

- Decision 0005 — sensitive findings are generalised by viewer.
