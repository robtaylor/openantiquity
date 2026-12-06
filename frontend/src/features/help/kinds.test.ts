// @vitest-environment node
import { describe, expect, it } from "vitest";
import { metaFixture as meta } from "../../test/fixtures/meta.js";
import type { TaskGroup, TaskItem } from "./api.js";
import { countWords, findKind, helpKinds, kindCount, kindFromAddress, kindTasks, taskPath } from "./kinds.js";

function task(publicId: string, code: TaskItem["code"], missing: string[] = []): TaskItem {
  const blind = ["need_observers", "need_class_agreement", "need_check", "need_trusted_review"].includes(code);
  return {
    public_id: publicId,
    code,
    place: { lon: -1.85, lat: 51.42, obscured: false, grid_ref: "SU 1 2", square: null, outline: null },
    view_state: {},
    step: blind ? null : { code, prompt: "Wanted.", missing_strands: missing, pending_evidence: [] },
    finding: blind ? null : { title: `Finding ${publicId}`, feature_class: "enclosure", tier: "seen", state: "open" },
  };
}

function group(
  code: TaskItem["code"],
  items: TaskItem[],
  total = items.length,
  next: string | null = null,
  strands: TaskGroup["strands"] = [],
): TaskGroup {
  return { code, total, items, next_cursor: next, strands };
}

const GROUPS: TaskGroup[] = [
  group("need_observers", [task("a", "need_observers"), task("b", "need_observers")], 4),
  group("need_class_agreement", [task("a", "need_class_agreement")], 1),
  // The server counts every finding in the step by strand, past the page it sends.
  group(
    "need_strand",
    [task("c", "need_strand", ["historic_map", "aerial"]), task("d", "need_strand", ["aerial"])],
    120,
    "next",
    [
      { strand: "aerial", total: 97 },
      { strand: "historic_map", total: 64 },
    ],
  ),
  group("need_ground", []),
];

/** The meta fixture with one more step code, as a later server sends it. */
const LATER_META = {
  ...meta,
  vocab: {
    ...meta.vocab,
    next_steps: [
      ...meta.vocab.next_steps,
      {
        id: "need_photo",
        label: "Take a photo",
        description: "Photograph it from the ground, from a public path.",
        met_by: "evidence" as const,
        evidence_kinds: ["photo"],
        record_relations: [],
        outcome: null,
        stance: "supports",
        endorsement: "not_needed",
        needs_verification: false,
      },
    ],
  },
};

describe("helpKinds", () => {
  const kinds = helpKinds(meta, GROUPS);

  it("puts second looks first, then one kind per strand of desk evidence, then the field and official work", () => {
    expect(kinds.map((kind) => kind.id)).toEqual([
      "second-look",
      "lidar",
      "aerial",
      "historic_map",
      "records",
      "literature",
      "need_ground",
      "need_official",
    ]);
  });

  it("names each kind plainly and says what the work is", () => {
    const maps = findKind(kinds, "historic_map");
    expect(maps).toMatchObject({ name: "Map detectives", code: "need_strand", strand: "historic_map", blind: false });
    expect(maps?.line).toMatch(/^Map detectives check old maps/);
    expect(findKind(kinds, "second-look")).toMatchObject({ blind: true });
  });

  it("gives a kind for a code this build has no entry for, in the server's words, so no work is hidden", () => {
    const more = helpKinds(LATER_META, [
      ...GROUPS,
      group("need_photo" as TaskItem["code"], [task("e", "need_ground")]),
    ]);
    expect(findKind(more, "need_photo")).toMatchObject({
      name: "Take a photo",
      line: "Photograph it from the ground, from a public path.",
      code: "need_photo",
      blind: false,
    });
  });

  it("names a code even /meta lacks from the code, with the task's prompt, as a page left open across a deploy may meet", () => {
    const more = helpKinds(meta, [...GROUPS, group("need_photo" as TaskItem["code"], [task("e", "need_ground")])]);
    expect(findKind(more, "need_photo")).toMatchObject({ name: "Need photo", line: "Wanted.", blind: false });
  });

  it("never lists a code /meta says a second look meets, such as a look at a line's new part", () => {
    const more = helpKinds(meta, [...GROUPS, group("look_at_new_part", [task("f", "look_at_new_part")], 2)]);
    expect(findKind(more, "look_at_new_part")).toBeUndefined();
  });
});

describe("the words for each kind of helper", () => {
  const zzz = {
    ...meta,
    vocab: {
      ...meta.vocab,
      help_kinds: [
        { id: "second_look", name: "Zzz looks", line: "Zzz looks look." },
        { id: "historic_map", name: "Zzz maps", line: "Zzz maps check maps." },
        { id: "need_ground", name: "Zzz walkers", line: "Zzz walkers walk." },
      ],
    },
  };
  const { help_kinds: _helpers, ...bare } = meta.vocab;
  const older = { ...meta, vocab: bare };

  it("are the server's, each found by the strand or step code it is for", () => {
    const kinds = helpKinds(zzz, GROUPS);
    expect(findKind(kinds, "second-look")).toMatchObject({ name: "Zzz looks", line: "Zzz looks look.", blind: true });
    expect(findKind(kinds, "historic_map")).toMatchObject({ name: "Zzz maps", line: "Zzz maps check maps." });
    expect(findKind(kinds, "need_ground")).toMatchObject({ name: "Zzz walkers", line: "Zzz walkers walk." });
    expect(kindFromAddress(zzz, "historic_map")?.name).toBe("Zzz maps");
  });

  it("are /meta's other words for the work when the server gives none for a kind, so every kind is still offered", () => {
    const kinds = helpKinds(zzz, GROUPS);
    // The server names no helper for aerial photos: the first kind of evidence in the strand does.
    expect(findKind(kinds, "aerial")).toMatchObject({ name: "Aerial photo", line: expect.any(String) });
    // Nor for the official work: the step's own label and description do.
    expect(findKind(kinds, "need_official")).toMatchObject({
      name: "Find it on record",
      line: "Find a heritage record, designation or publication that includes it, for an archaeologist to check.",
    });
  });

  it("are /meta's words for the step when an older server gives none, and every kind is still offered", () => {
    const kinds = helpKinds(older, GROUPS);
    expect(kinds.map((kind) => kind.id)).toEqual(helpKinds(meta, GROUPS).map((kind) => kind.id));
    expect(findKind(kinds, "need_ground")).toMatchObject({
      name: "Look on the ground",
      line: "Visit it with the landowner's permission, or survey it, and say what you found.",
    });
    expect(findKind(kinds, "second-look")).toMatchObject({
      name: "Second looks",
      line: "Look at it as the finder did and say whether you can see it too.",
      blind: true,
    });
  });
});

describe("kindTasks and kindCount", () => {
  const kinds = helpKinds(meta, GROUPS);
  const aerial = findKind(kinds, "aerial");
  const maps = findKind(kinds, "historic_map");
  const looks = findKind(kinds, "second-look");
  if (!aerial || !maps || !looks) throw new Error("kinds missing");

  it("lists the findings the server sent for that strand", () => {
    // The server filters by strand: the list is what it sent, not a split of a page on the client.
    expect(kindTasks(maps, GROUPS).map((item) => item.public_id)).toEqual(["c", "d"]);
    expect(kindTasks(aerial, GROUPS).map((item) => item.public_id)).toEqual(["c", "d"]);
  });

  it("never lists a second look by its finding", () => {
    expect(kindTasks(looks, GROUPS)).toEqual([]);
  });

  it("counts second looks by the busiest of their groups, and a strand by the server's count for it", () => {
    expect(kindCount(meta, looks, GROUPS)).toBe(4);
    expect(kindCount(meta, maps, GROUPS)).toBe(64);
    expect(kindCount(meta, aerial, GROUPS)).toBe(97);
    const records = findKind(kinds, "records");
    if (!records) throw new Error("kinds missing");
    // A strand the server doesn't count has nothing waiting.
    expect(kindCount(meta, records, GROUPS)).toBe(0);
  });

  it("says the count in words", () => {
    expect(countWords(1)).toBe("1 finding");
    expect(countWords(3)).toBe("3 findings");
    expect(countWords(0)).toBe("Nothing waiting");
  });
});

describe("taskPath", () => {
  it("opens the finding with the right form named", () => {
    const kinds = helpKinds(meta, GROUPS);
    const maps = findKind(kinds, "historic_map");
    const ground = findKind(kinds, "need_ground");
    if (!maps || !ground) throw new Error("kinds missing");
    expect(taskPath(maps, task("c", "need_strand"))).toBe("/f/c?step=need_strand&strand=historic_map");
    expect(taskPath(ground, task("e", "need_ground"))).toBe("/f/e?step=need_ground");
  });
});

describe("kindFromAddress", () => {
  it("finds our kinds, takes an unknown step code, and refuses anything else", () => {
    expect(kindFromAddress(meta, "historic_map")?.name).toBe("Map detectives");
    expect(kindFromAddress(meta, "second-look")?.blind).toBe(true);
    expect(kindFromAddress(meta, "need_photo")?.name).toBe("Need photo");
    expect(kindFromAddress(LATER_META, "need_photo")?.name).toBe("Take a photo");
    const renamed = {
      ...LATER_META,
      vocab: {
        ...LATER_META.vocab,
        next_steps: LATER_META.vocab.next_steps.map((rule) =>
          rule.id === "need_photo" ? { ...rule, id: "photograph_it" } : rule,
        ),
      },
    };
    // A code /meta lists is taken whatever its shape.
    expect(kindFromAddress(renamed, "photograph_it")?.name).toBe("Take a photo");
    expect(kindFromAddress(meta, "look_at_new_part")).toBeNull();
    expect(kindFromAddress(meta, "need_observers")).toBeNull();
    expect(kindFromAddress(meta, "../etc")).toBeNull();
  });
});
