import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Search, ShieldOff, Unplug, Users, UserX } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { ApiError, isTransient } from "../../api/client.js";
import type { Meta } from "../../api/meta.js";
import { Avatar } from "../../ui/Avatar.js";
import { Button } from "../../ui/Button.js";
import { ChipGroup } from "../../ui/Chip.js";
import { EmptyState } from "../../ui/EmptyState.js";
import { Field } from "../../ui/Field.js";
import { scrollBehaviour } from "../../ui/motion.js";
import { Skeleton } from "../../ui/Skeleton.js";
import { toast } from "../../ui/toastStore.js";
import { formatDate } from "../finding/describe.js";
import { toastFailure } from "../finding/feedback.js";
import { isNoSuchPerson, profilePath } from "../people/api.js";
import { joinedWords, pointsWords } from "../people/describe.js";
import { roleWords, useRoles } from "../people/roles.js";
import { changeRole, type Eligible, fetchEligible, fetchPerson, type ModPerson, type Role, setBanned } from "./api.js";
import { BanButton } from "./BanButton.js";
import { pointSourceWords } from "./describe.js";
import { FinishJoiningFirst } from "./FinishJoiningFirst.js";
import { moderationKeys } from "./keys.js";
import { lookUpPath } from "./paths.js";
import { personOffer } from "./personActions.js";
import { ReasonDialog } from "./ReasonDialog.js";

const retry = (failureCount: number, error: Error) => failureCount < 1 && isTransient(error);

function RoleDialog({
  handle,
  choices,
  initial,
  onConfirm,
  onClose,
}: {
  handle: string;
  choices: readonly string[];
  initial: Role | null;
  onConfirm: (role: Role, reason: string) => void;
  onClose: () => void;
}) {
  const [role, setRole] = useState<Role | null>(initial);
  const roles = useRoles();
  return (
    <ReasonDialog
      title={`Change ${handle}'s role`}
      confirmLabel={role ? `Make them ${roleWords(roles, role).label.toLowerCase()}` : "Change it"}
      ready={role !== null}
      onConfirm={(reason) => {
        if (role) onConfirm(role, reason);
      }}
      onClose={onClose}
    >
      <ChipGroup
        label="New role"
        value={role}
        onChange={(value) => setRole(value as Role)}
        options={choices.map((id) => ({ id, label: roleWords(roles, id).label }))}
      />
      {role ? <p className="fc-mod__hint">{roleWords(roles, role).hint}</p> : null}
      {role === "trusted" ? (
        <p className="fc-mod__hint">
          A trusted member's second looks count for more, they can protect a finding someone else found, they approve
          photos, and their downloads give the exact place of protected findings. Check that their points come from
          findings other people checked, not from the same few accounts.
        </p>
      ) : null}
    </ReasonDialog>
  );
}

function EligibleCard({ meta, member, onTrusted }: { meta: Meta; member: Eligible; onTrusted: () => void }) {
  const { user } = member;
  return (
    <li className="fc-mod-card">
      <div className="fc-mod-person">
        <Avatar name={user.display_name} handle={user.handle} size={36} />
        <div>
          <p>
            <Link to={profilePath(user.handle)}>
              <strong>{user.display_name}</strong>
            </Link>
            {user.display_name !== user.handle ? <span className="fc-muted"> @{user.handle}</span> : null}
          </p>
          <p className="fc-muted">
            {pointsWords(user.reputation)} · {joinedWords(user.created_at)}
          </p>
        </div>
      </div>
      <div>
        <h4 className="fc-mod-card__subhead">Where the points came from</h4>
        <ul className="fc-mod-sources">
          {member.sources.map((source) => (
            <li key={source.finding?.public_id ?? source.reasons.join(",")}>
              <span className="fc-mod-sources__points">{pointsWords(source.points)}</span>
              <span>
                {source.finding ? (
                  <Link to={`/f/${encodeURIComponent(source.finding.public_id)}`}>{source.finding.title}</Link>
                ) : (
                  "Second looks, counted together"
                )}
                {source.finding?.hidden ? <span className="fc-muted"> (hidden)</span> : null}
                <span className="fc-mod-sources__why">{pointSourceWords(meta, source.reasons).join(". ")}.</span>
                {source.others.length > 0 ? (
                  <span className="fc-mod-sources__why">
                    Also on it: {source.others.map((other) => other.display_name).join(", ")}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      </div>
      {member.associates.length > 0 ? (
        <div>
          <h4 className="fc-mod-card__subhead">Who else was on those findings</h4>
          <p className="fc-mod__hint">The same few names on every finding can mean accounts working together.</p>
          <ul className="fc-mod-associates">
            {member.associates.map((associate) => (
              <li key={associate.user.handle}>
                <Link to={profilePath(associate.user.handle)}>{associate.user.display_name}</Link>{" "}
                <span className="fc-muted">
                  on {associate.shared_findings} of {member.sources.filter((source) => source.finding).length}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="fc-mod-card__actions">
        <Button size="sm" variant="primary" icon={<BadgeCheck size={14} aria-hidden />} onClick={onTrusted}>
          Make trusted
        </Button>
        <LookUpLink handle={user.handle} />
      </div>
    </li>
  );
}

/**
 * The points that make a member eligible, as `/meta` gives them. A server
 * that doesn't say gets words with no number in them.
 */
function pointsToBeTrusted(meta: Meta): { reach: string; atLeast: string } {
  const points = meta.limits?.moderation?.trusted_at_points;
  return points === undefined
    ? { reach: "enough points", atLeast: "enough points" }
    : { reach: `${points} points`, atLeast: `${points} points or more` };
}

function EligibleList({ meta }: { meta: Meta }) {
  const query = useInfiniteQuery({
    queryKey: moderationKeys.eligible,
    queryFn: ({ pageParam, signal }) => fetchEligible(pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor ?? null,
    retry,
  });
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [trusting, setTrusting] = useState<Eligible | null>(null);
  const items = (query.data?.pages.flatMap((page) => page.items) ?? []).filter(
    (member) => !done.has(member.user.handle),
  );
  const mark = (handle: string, gone: boolean) =>
    setDone((before) => {
      const next = new Set(before);
      if (gone) next.add(handle);
      else next.delete(handle);
      return next;
    });

  async function trust(member: Eligible, reason: string): Promise<void> {
    const { handle } = member.user;
    mark(handle, true);
    try {
      await changeRole(handle, "trusted", reason);
      toast(`${member.user.display_name} is now a trusted member.`, { kind: "success" });
    } catch (error) {
      mark(handle, false);
      toastFailure("Their role couldn't be changed.", error);
    }
  }

  let body: ReactNode;
  if (query.isPending) {
    body = (
      <div role="status" className="fc-mod__loading">
        <span className="fc-visually-hidden">Loading the members who could be trusted</span>
        <Skeleton lines={3} />
      </div>
    );
  } else if (query.isError && items.length === 0) {
    body = (
      <EmptyState
        tone="error"
        icon={<Unplug size={22} />}
        title="The list couldn't be loaded"
        action={
          <Button variant="primary" onClick={() => void query.refetch()}>
            Try again
          </Button>
        }
      >
        <p>{query.error.message}</p>
      </EmptyState>
    );
  } else if (items.length === 0) {
    body = (
      <EmptyState icon={<Users size={22} />} title="Nobody is waiting">
        <p>
          Members who reach {pointsToBeTrusted(meta).reach} show here, for a moderator to decide whether to trust them.
        </p>
      </EmptyState>
    );
  } else {
    body = (
      <ul className="fc-mod-list" aria-label="Members who could be trusted">
        {items.map((member) => (
          <EligibleCard key={member.user.handle} meta={meta} member={member} onTrusted={() => setTrusting(member)} />
        ))}
      </ul>
    );
  }

  return (
    <section className="fc-mod-section" aria-labelledby="fc-mod-eligible">
      <h3 id="fc-mod-eligible">Could be trusted</h3>
      <p className="fc-mod__hint">
        Members with {pointsToBeTrusted(meta).atLeast}. Points never make anyone trusted by themselves: a moderator
        decides, because a few accounts working together could otherwise earn it.
      </p>
      {body}
      {query.hasNextPage ? (
        <div className="fc-mod__more">
          <Button disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
            {query.isFetchingNextPage ? "Loading…" : "Show more"}
          </Button>
        </div>
      ) : null}
      {trusting ? (
        <RoleDialog
          handle={trusting.user.handle}
          choices={["trusted"]}
          initial="trusted"
          onConfirm={(_role, reason) => void trust(trusting, reason)}
          onClose={() => setTrusting(null)}
        />
      ) : null}
    </section>
  );
}

/** "Look up": the lookup for one person, which says what may be done to them. */
export function LookUpLink({ handle }: { handle: string }) {
  return (
    <Link
      className="fc-button fc-button--secondary fc-button--sm"
      to={lookUpPath(handle)}
      state={{ lookUp: true }}
      aria-label={`Look up ${handle}`}
    >
      <Search size={14} aria-hidden />
      Look up
    </Link>
  );
}

/**
 * What a refusal of the lookup itself says, by its code, or null for a
 * failure worth trying again. A 401 needs nothing here: the session hears
 * it and the whole panel asks the person to sign in.
 */
function lookUpRefusal(asked: string, error: Error | null): ReactNode {
  const code = error instanceof ApiError ? error.code : null;
  if (isNoSuchPerson(error)) {
    return (
      <EmptyState icon={<UserX size={22} />} title="Nobody has that handle">
        <p>
          Nobody has the handle <strong>{asked}</strong>. Check it and try again.
        </p>
      </EmptyState>
    );
  }
  if (code === "onboarding_required") {
    return <FinishJoiningFirst />;
  }
  if (code === "moderators_only") {
    return (
      <EmptyState icon={<ShieldOff size={22} />} title="This is for moderators">
        <p>Only moderators look people up. Your role may have changed since this page opened.</p>
      </EmptyState>
    );
  }
  if (code === "banned") {
    return (
      <EmptyState icon={<ShieldOff size={22} />} title="Your account is suspended">
        <p>While it is, you can't moderate.</p>
      </EmptyState>
    );
  }
  return null;
}

/** One person as a moderator sees them, with what this moderator may do and why not the rest. */
function PersonCard({ asked, person }: { asked: string; person: ModPerson }) {
  const client = useQueryClient();
  const key = moderationKeys.person(asked);
  const [changing, setChanging] = useState(false);
  const [saving, setSaving] = useState(false);
  const roles = useRoles();
  const offer = personOffer(person, roles);
  // A banned or deleted person's page can't be found, so their name isn't a link to it.
  const findable = !person.banned && !person.deleted;

  /**
   * Send the change, then ask the server for the person again, whether it
   * was made or refused. Neither answer carries what may be done now, so the
   * card says it is saving and offers nothing until the fresh person is in.
   * Asking again cancels a lookup already on its way, whose answer could be
   * from before the change.
   */
  async function apply(send: () => Promise<unknown>, done: string, failed: string) {
    setSaving(true);
    try {
      await send();
      toast(done, { kind: "success" });
      void client.invalidateQueries({ queryKey: moderationKeys.eligible });
      void client.invalidateQueries({ queryKey: moderationKeys.actionsAll });
    } catch (error) {
      toastFailure(failed, error);
    }
    await client.invalidateQueries({ queryKey: key });
    setSaving(false);
  }

  const ban = (reason: string) => {
    const lifting = person.banned;
    void apply(
      () => setBanned(person.handle, !lifting, reason),
      lifting ? `The ban on ${person.handle} is lifted.` : `${person.handle} is banned.`,
      lifting ? "The ban couldn't be lifted." : "They couldn't be banned.",
    );
  };
  const giveRole = (role: Role, reason: string) =>
    void apply(
      () => changeRole(person.handle, role, reason),
      `${person.handle} is now ${roleWords(roles, role).label.toLowerCase()}.`,
      "Their role couldn't be changed.",
    );

  const standing = person.deleted
    ? "Account deleted"
    : person.banned && person.banned_at
      ? `Banned since ${formatDate(person.banned_at)}`
      : person.banned
        ? "Banned"
        : null;
  return (
    <div className="fc-mod-card">
      <div className="fc-mod-person">
        <Avatar name={person.display_name} handle={person.handle} size={36} />
        <div>
          <p>
            {findable ? (
              <Link to={profilePath(person.handle)}>
                <strong>{person.display_name}</strong>
              </Link>
            ) : (
              <strong>{person.display_name}</strong>
            )}
            {person.display_name !== person.handle ? <span className="fc-muted"> @{person.handle}</span> : null}
          </p>
          <p className="fc-muted">
            {[
              roleWords(roles, person.role).label,
              standing,
              pointsWords(person.reputation),
              joinedWords(person.created_at),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
      </div>
      {saving ? (
        <p className="fc-mod__hint" role="status">
          Saving…
        </p>
      ) : offer.roles.length > 0 || offer.ban ? (
        <div className="fc-mod-card__actions">
          {offer.roles.length > 0 ? (
            <Button size="sm" onClick={() => setChanging(true)}>
              Change role
            </Button>
          ) : null}
          {offer.ban ? <BanButton handle={person.handle} banned={offer.ban === "unban"} onConfirm={ban} /> : null}
        </div>
      ) : null}
      {!saving && offer.refusals.length > 0 ? (
        <ul className="fc-mod-refusals" aria-label="What you can't do">
          {offer.refusals.map((refusal) => (
            <li key={refusal.why}>
              {refusal.what ? <strong>{refusal.what}: </strong> : null}
              {refusal.why}
            </li>
          ))}
        </ul>
      ) : null}
      {changing ? (
        <RoleDialog
          handle={person.handle}
          choices={offer.roles}
          initial={null}
          onConfirm={giveRole}
          onClose={() => setChanging(false)}
        />
      ) : null}
    </div>
  );
}

function LookUp() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const asked = params.get("handle")?.trim() ?? "";
  const [typed, setTyped] = useState(asked);
  // A link from elsewhere in moderation changes the handle under the form, which then shows it.
  const [shown, setShown] = useState(asked);
  if (shown !== asked) {
    setShown(asked);
    setTyped(asked);
  }
  const heading = useRef<HTMLHeadingElement>(null);
  // Arriving by a link, focus goes to the lookup, which may be below a long list.
  const arrival = (location.state as { lookUp?: boolean } | null)?.lookUp === true ? location.key : null;
  useEffect(() => {
    if (arrival === null || !heading.current) return;
    heading.current.scrollIntoView?.({ behavior: scrollBehaviour(), block: "start" });
    heading.current.focus({ preventScroll: true });
  }, [arrival]);
  const person = useQuery({
    queryKey: moderationKeys.person(asked),
    queryFn: ({ signal }) => fetchPerson(asked, signal),
    enabled: asked !== "",
    retry,
  });

  function submit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    setParams(
      (next) => {
        if (typed.trim()) next.set("handle", typed.trim());
        else next.delete("handle");
        return next;
      },
      { replace: true },
    );
  }

  let result: ReactNode = null;
  if (asked === "") result = null;
  else if (person.isPending) result = <Skeleton lines={2} />;
  else if (person.data) result = <PersonCard key={asked} asked={asked} person={person.data} />;
  else {
    result = lookUpRefusal(asked, person.error) ?? (
      <EmptyState
        tone="error"
        icon={<Unplug size={22} />}
        title="They couldn't be looked up"
        action={
          <Button variant="primary" onClick={() => void person.refetch()}>
            Try again
          </Button>
        }
      >
        <p>{person.error?.message ?? "The server didn't answer."}</p>
      </EmptyState>
    );
  }

  return (
    <section className="fc-mod-section" aria-labelledby="fc-mod-lookup">
      <h3 id="fc-mod-lookup" ref={heading} tabIndex={-1}>
        Find a member
      </h3>
      <form className="fc-mod-lookup" onSubmit={submit}>
        <Field label="Handle" hint="Change someone's role, ban them or lift a ban.">
          {(control) => (
            <input
              {...control}
              className="fc-input"
              autoComplete="off"
              spellCheck={false}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
            />
          )}
        </Field>
        <Button type="submit" icon={<Search size={15} aria-hidden />}>
          Look up
        </Button>
      </form>
      {result}
    </section>
  );
}

/** Members who could be trusted, with where their points came from, and finding anyone else by handle. */
export function Members({ meta }: { meta: Meta }) {
  return (
    <>
      <EligibleList meta={meta} />
      <LookUp />
    </>
  );
}
