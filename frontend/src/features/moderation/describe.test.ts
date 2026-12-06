import { beforeEach, describe, expect, it } from "vitest";
import { useMapStore } from "../../map/store.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import {
  actionFixture,
  bannedPersonFixture,
  deletedPersonFixture,
  modPersonFixture,
  OUT_OF_REACH_ACTIONS,
  reportFixture,
  targetFixture,
} from "../../test/fixtures/people.js";
import { mayApprovePhotos } from "./access.js";
import {
  actionSentence,
  deadlineReasons,
  dueWords,
  pointSourceWords,
  queueOrder,
  targetPhrase,
  targetState,
} from "./describe.js";
import { personOffer } from "./personActions.js";

describe("the order of the report queue", () => {
  it("puts reports with a deadline first, soonest due first, and lists each report once", () => {
    const old = reportFixture({ id: 1 });
    const later = reportFixture({ id: 3, reason: "defamation", due_at: "2026-11-12T12:00:00Z" });
    const sooner = reportFixture({ id: 4, reason: "intimate_image", due_at: "2026-11-11T12:00:00Z" });
    const newer = reportFixture({ id: 5 });
    const order = queueOrder([later, sooner], [old, later, newer, sooner]);
    expect(order.map((report) => report.id)).toEqual([4, 3, 1, 5]);
  });

  it("takes the reasons with a deadline from /meta", () => {
    expect(deadlineReasons(metaFixture)).toEqual(["intimate_image", "defamation"]);
  });

  it("says when a report is due, and when it is overdue", () => {
    const now = Date.parse("2026-11-11T09:00:00Z");
    expect(dueWords(reportFixture(), now)).toBeNull();
    expect(dueWords(reportFixture({ due_at: "2026-11-12T09:00:00Z" }), now)).toMatch(/^Due by Thu 12 Nov/);
    expect(dueWords(reportFixture({ due_at: "2026-11-10T09:00:00Z" }), now)).toMatch(/^Overdue since Tue 10 Nov/);
  });
});

// Role names are read from /meta, as the shell has loaded it.
beforeEach(() => {
  useMapStore.setState({ meta: metaFixture });
});

describe("moderation in words", () => {
  it("names a target and where it is", () => {
    expect(targetPhrase(targetFixture())).toBe("a comment on “Ring ditch by the long barrow”");
    expect(targetPhrase(targetFixture({ kind: "user", title: "Mary Anning", finding: null }))).toBe("Mary Anning");
    expect(targetState(targetFixture({ removed: true }))).toBe("Its author removed it.");
    expect(targetState(targetFixture({ exists: false }))).toBe("It no longer exists.");
    expect(targetState(targetFixture({ hidden: true }))).toBe("Hidden by a moderator.");
  });

  it("writes the log as sentences, with what changed", () => {
    expect(actionSentence(metaFixture, actionFixture())).toBe(
      "Morag Kerr hid a comment on “Ring ditch by the long barrow”.",
    );
    expect(
      actionSentence(
        metaFixture,
        actionFixture({
          action: "change_role",
          target: targetFixture({ kind: "user", title: "Mary Anning", finding: null }),
          data: { from: "member", to: "trusted" },
        }),
      ),
    ).toBe("Morag Kerr changed the role of Mary Anning from Member to Trusted member.");
    expect(
      actionSentence(
        metaFixture,
        actionFixture({
          action: "change_sensitivity",
          target: targetFixture({ kind: "finding", title: "Barrow", finding: null }),
          data: { from: "protected", to: "open" },
        }),
      ),
    ).toBe("Morag Kerr changed the level of the finding “Barrow” from protected to open.");
    // Levels are named as /meta names them.
    const renamed = structuredClone(metaFixture);
    renamed.vocab.sensitivity_levels = renamed.vocab.sensitivity_levels.map((level) =>
      level.id === "protected" ? { ...level, label: "Guarded" } : level,
    );
    expect(
      actionSentence(
        renamed,
        actionFixture({
          action: "change_sensitivity",
          target: targetFixture({ kind: "finding", title: "Barrow", finding: null }),
          data: { from: "protected", to: "open" },
        }),
      ),
    ).toBe("Morag Kerr changed the level of the finding “Barrow” from guarded to open.");
    // A level /meta has no words for, kept in the log from another version, is shown by its code.
    expect(
      actionSentence(
        metaFixture,
        actionFixture({
          action: "change_sensitivity",
          target: targetFixture({ kind: "finding", title: "Barrow", finding: null }),
          data: { from: "open", to: "under_review" },
        }),
      ),
    ).toBe("Morag Kerr changed the level of the finding “Barrow” from open to under review.");
    // An admin's removal of an orphaned marking: the log holds the revisions, never a shape.
    expect(
      actionSentence(
        metaFixture,
        actionFixture({
          action: "remove_marking",
          target: targetFixture({ kind: "finding", title: "Road", finding: null }),
          data: { from_revision: 3, to_revision: 1 },
        }),
      ),
    ).toBe("Morag Kerr took back the marking of the finding “Road” to its shape at revision 1.");
    expect(
      actionSentence(
        metaFixture,
        actionFixture({
          action: "remove_marking",
          target: targetFixture({ kind: "finding", title: "Road", finding: null }),
          data: { from_revision: 3, to_revision: null },
        }),
      ),
    ).toBe("Morag Kerr took back the marking of the finding “Road” and removed its line or shape.");
    expect(
      actionSentence(metaFixture, actionFixture({ action: "resolve_report", data: { outcome: "dismissed" } })),
    ).toMatch(/^Morag Kerr dismissed a report on a comment/);
  });
});

describe("where a member's points came from", () => {
  it("puts the steps a finding reached in one sentence, then the rest", () => {
    expect(pointSourceWords(metaFixture, ["tier_seen", "tier_corroborated", "known_record"])).toEqual([
      "Their finding reached Seen by others and Corroborated",
      "Their finding matched a known record",
    ]);
    // In the ladder's order, whatever order the server sends.
    expect(pointSourceWords(metaFixture, ["tier_ground_checked", "tier_seen", "tier_corroborated"])).toEqual([
      "Their finding reached Seen by others, Corroborated and Checked on the ground",
    ]);
    expect(pointSourceWords(metaFixture, ["second_looks"])).toEqual([
      "Their second looks agreed with how findings turned out",
    ]);
  });
});

describe("who may do what", () => {
  it("lets trusted members, archaeologists and moderators approve photos", () => {
    expect(mayApprovePhotos("member")).toBe(false);
    expect(mayApprovePhotos("trusted")).toBe(true);
    expect(mayApprovePhotos("expert")).toBe(true);
    expect(mayApprovePhotos(null)).toBe(false);
  });
});

describe("what a moderator is offered for one person", () => {
  it("offers exactly what the server allows, and says why each other thing isn't in the server's words", () => {
    expect(personOffer(modPersonFixture())).toEqual({
      roles: ["expert"],
      ban: "ban",
      refusals: [
        { what: "Trusted member", why: "A member needs 50 points to be made trusted, and they have 12 points." },
        { what: "Moderator", why: "Only an admin makes or unmakes a moderator." },
        { what: "Admin", why: "Admins are made and unmade outside OpenAntiquity." },
      ],
    });
  });

  it("offers to lift a ban, and no change of role while it lasts", () => {
    expect(personOffer(bannedPersonFixture())).toEqual({
      roles: [],
      ban: "unban",
      refusals: [
        { what: "Member, trusted member or archaeologist", why: "This account is banned. Lift the ban first." },
        { what: "Moderator", why: "Only an admin makes or unmakes a moderator." },
        { what: "Admin", why: "Admins are made and unmade outside OpenAntiquity." },
      ],
    });
  });

  it("says once that nothing can be done to a deleted account", () => {
    expect(personOffer(deletedPersonFixture())).toEqual({
      roles: [],
      ban: null,
      refusals: [{ what: null, why: "Their account is deleted, so nothing can be changed." }],
    });
  });

  it("names the ban among the refusals when it isn't allowed", () => {
    const offer = personOffer(modPersonFixture({ role: "moderator", actions: OUT_OF_REACH_ACTIONS }));
    expect(offer.roles).toEqual([]);
    expect(offer.ban).toBeNull();
    expect(offer.refusals).toEqual([
      { what: "Ban", why: "Only an admin can ban or unban a moderator." },
      {
        what: "Member, trusted member, archaeologist or moderator",
        why: "Only an admin makes or unmakes a moderator.",
      },
      { what: "Admin", why: "Admins are made and unmade outside OpenAntiquity." },
    ]);
    // Banned, and out of reach: it is the lifting that is refused.
    const banned = personOffer(bannedPersonFixture({ actions: OUT_OF_REACH_ACTIONS }));
    expect(banned.refusals[0]?.what).toBe("Lift the ban");
  });

  it("shows a role this build has no words for by what the server sends, and a refusal with no message plainly", () => {
    const person = modPersonFixture();
    const actions = {
      ...person.actions,
      ban: { allowed: false, reason: "cooling_off", message: null },
      roles: { ...person.actions.roles, field_officer: { allowed: true, reason: null, message: null } },
    };
    const offer = personOffer({ ...person, actions });
    expect(offer.roles).toEqual(["expert", "field_officer"]);
    expect(offer.ban).toBeNull();
    expect(offer.refusals[0]).toEqual({ what: "Ban", why: "OpenAntiquity doesn't allow this just now." });
  });
});
