# Accounts and drafts

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

Anyone can read everything public without signing in. Every write needs a session, and every session belongs to a real account: there are no guest accounts ([Decision 0002](decisions/0002-accounts-required-to-save.md)). This doc covers signing in by provider and by emailed link, sessions, the welcome step and the minimum age, handles and display names, changing and deleting an account, people's pages, the interface's session, and the drafts that carry signed-out work through a sign-in. The backend's code is `backend/src/fieldclub/auth/` with its routes in `api/auth.py`, and people's pages are `api/users.py` and `services/people.py`. The interface's is `frontend/src/features/account/`, `features/drafts/` and `features/people/`. The `users`, `auth_identities`, `user_sessions`, `magic_links` and `released_handles` tables are described in [Data model](data-model.md). The `X-OpenAntiquity-Client` header every write must carry, paging and the general rate limits are [API](api.md)'s. Bans and roles are [Moderation](moderation.md)'s.

## Who may do what

`auth/deps.py` holds the FastAPI dependencies every route uses to know who is asking.

| Dependency | Gives | Refuses |
|---|---|---|
| `OptionalUser` | The signed-in user, or `None` | Never. A banned user is `None` |
| `CurrentUser` | The signed-in user | 401 `unauthorised` when nobody is signed in, 403 `banned` for a banned account |
| `Contributor` | The user once the welcome step is done | 403 `onboarding_required`, or 403 `below_minimum_age` |
| `require_role(...)` | The user if they hold one of the roles | 403 `forbidden` |

Every route that stores a contribution takes `Contributor`. A deleted account's sessions resolve to nothing, so it is signed out everywhere. Resolving a session that hasn't been touched for an hour (`TOUCH_INTERVAL`) extends it, commits, and sends the cookie again with a fresh `FIELDCLUB_SESSION_DAYS` lifetime. Near the maximum the browser's copy outlives the server's session, which then resolves to nothing.

The caller's address comes from `client_ip`, described in [API](api.md).

## Signing in with a provider

Sign-in is by provider, with no passwords. Google, Apple, Microsoft, Facebook and OpenStreetMap are offered, and an emailed one-time link is the fallback. A provider is offered only when every setting it needs is present (`OAuthProvider.is_configured`), and the API's [`GET /meta`](api.md#the-meta-document) lists every provider with `enabled` (`auth/providers.py`, `provider_statuses`). Every provider runs a server-side authorisation-code flow with `state` and PKCE S256 (Decision 0002).

### The flow

1. **Start.** `GET /auth/oauth/{provider}/start?next=` checks `next` (see [Where a sign-in lands](#where-a-sign-in-lands)), makes a fresh `state`, OpenID Connect `nonce` and a 64-character PKCE verifier (`auth/flow.py`, `new_flow`), and redirects 302 to the provider.
2. **The flow cookie.** The state, nonce, verifier, provider and `next` travel in `openantiquity_oauth`, an HMAC-signed, HttpOnly cookie that lasts ten minutes (`FLOW_LIFETIME_S = 600`). Its key is derived from `FIELDCLUB_SECRET_KEY`. It is signed, not encrypted, and is at most 3,800 characters (`MAX_COOKIE_LENGTH`). It is scoped to the provider's callback path, `/api/v1/auth/oauth/{provider}/callback`.
3. **Callback.** The provider returns by GET, or for Apple by a cross-site POST (`response_mode=form_post`). The callback refuses with `state_mismatch` unless the cookie is valid, is for this provider, and its `state` matches. It then completes the provider's exchange, finds or makes the account (`signin.user_for_identity`), starts a session and redirects 303 to `next` on this site. Every outcome is a redirect, and every callback to a provider that is offered clears the flow cookie.
4. **Apple.** Apple's POST can't carry the client header, so `POST /api/v1/auth/oauth/apple/callback` is the one path exempt from it, for POST only (`oauth.FORM_POST_CALLBACK_PATHS`, `CLIENT_HEADER_EXEMPT` in `main.py`). Its flow cookie is SameSite=None and Secure. The session cookie is SameSite=Lax and doesn't reach that POST, so the flow also holds the SHA-256 of the session the browser presented at the start (`presented_session`), and the callback ends that session too.

Every sign-in, by any route, issues a new session and ends any session the browser presented (`signin.begin_session`). A session token planted before sign-in never becomes a signed-in one.

### The providers

Google, Microsoft, Apple and OpenStreetMap go through one OpenID Connect client (`auth/oidc.py`). It caches each provider's discovery document and key set for a day, fetches the key set again when a token names an unknown key at most once a minute (`JWKS_MIN_REFRESH_S = 60`), and accepts only RS256 and ES256 signatures (`ALLOWED_ALGORITHMS`). It checks `iss`, `aud`, `azp`, `exp` and `iat` with a minute's leeway, and the flow's `nonce`. Facebook is plain OAuth 2 with a profile call signed by `appsecret_proof`.

| Provider | Asks for | Name from | Address counts as verified |
|---|---|---|---|
| Google | `openid email profile` | `name` | When `email_verified` is true |
| Microsoft | `openid email profile` | `name` | Only with the domain-owner flag `xms_edov`. The issuer is the tenant template filled from the token's `tid` |
| Apple | `name email` | The `user` form field, sent on the first sign-in only | When `email_verified` is true or `"true"`. Only the identity token's address is read, never the form's |
| OpenStreetMap | `openid` | `preferred_username` | Never: no address is asked for |
| Facebook | `public_profile email`, then the fields `id,name,email` from the profile call | `name` | Never |

Apple's client secret is an ES256 token signed with `FIELDCLUB_APPLE_PRIVATE_KEY`, lasting five minutes (`apple_client_secret`). No picture is asked for, read or stored, and no response carries one ([Decision 0020](decisions/0020-sign-in-providers-pictures-are-not-shown.md)). `users.avatar_url` is never written except to empty it, which every sign-in does. The page's `Content-Security-Policy` names no provider's image host (`security.py`).

### Finding or making the account

`signin.user_for_identity` decides whose account a provider identity signs in to:

1. An identity already known by provider and subject signs in its account.
2. Otherwise, when the provider asserts a verified address and an account holds that address verified, the identity is linked to that account.
3. Otherwise a new account is made (`accounts.create_user`) with a generated handle and the provider's name. The address goes on it only when it is verified and nobody else holds it, so nobody can claim an address they haven't proved.

Addresses are CITEXT, and Postgres `lower()` folds a few non-ASCII capitals to ASCII letters (`İ` to `i`). An address the database matches counts as the same only when the two differ in nothing but ASCII case (`same_address`). Otherwise an emailed link is refused with `email_unavailable`, and a provider identity gets an account of its own, without the address. Deleted and banned accounts can't sign in by any route (`check_can_sign_in`). Two requests signing the same new person in at once are settled by the unique constraints, with one retry.

### Failures

A sign-in that fails at the start or the callback redirects 303 to the `next` path with `?signin_error=` and a short code (`auth/failures.py`).

| Code | Means |
|---|---|
| `state_mismatch` | The flow cookie is missing, forged, expired, for another provider, or its `state` doesn't match |
| `invalid_token` | The identity token failed verification |
| `provider_error` | The provider refused the code or answered in a shape not accepted |
| `cancelled` | The person cancelled at the provider (`access_denied`) |
| `banned` | The account is banned |
| `account_deleted` | The account is deleted |
| `provider_unavailable` | A provider that isn't offered |
| `config_error` | A provider's settings can't be used, such as an Apple key that isn't an EC key in PEM form |
| `email_unavailable` | See [Finding or making the account](#finding-or-making-the-account) |
| `signin_failed` | Anything unexpected |

The start and the callback each allow 30 requests in ten minutes per caller. A caller over that limit gets the usual JSON 429 in the browser's window, not a redirect, and the callback then leaves the flow cookie.

### Where a sign-in lands

`next` comes from the browser, so `auth/redirects.py` (`safe_next`) accepts it only when it is printable ASCII starting with exactly one slash, at most 2,000 characters, and still starts that way, with no backslash, no `.` or `..` segment and no control or invisible character, after up to three rounds of percent-decoding. Anything else becomes `/`. The redirect is always built as `FIELDCLUB_PUBLIC_URL` plus the path (`app_url`). The interface's `features/account/next.ts` applies the same rules.

## Signing in with an emailed link

The emailed one-time link is for people who use none of the providers (`auth/email_link.py`). It is offered when `FIELDCLUB_MAIL_BACKEND` is set: `log` writes each message to the log and keeps the last 50 in memory, for development and tests only, and `smtp` sends through `FIELDCLUB_SMTP_HOST` (`auth/mailer.py`). Settings refuse `log` in production. A link that can't be sent answers 502 `mail_not_sent`.

### Asking for a link

`POST /auth/email/start` `{email, next}` answers 202 with the same body for any well-formed address. It never looks the address up, so the answer never says whether an account has it. It stores the SHA-256 of a fresh token on a `magic_links` row and emails `<FIELDCLUB_PUBLIC_URL>/signin/email?next=…#token=…`. The token is in the fragment, so it stays out of server logs and `Referer` headers.

`start` sets `openantiquity_email_link`, an HttpOnly cookie scoped to `/api/v1/auth/email` that lasts as long as the link. It holds a random value whose hash is stored on the link, and a browser keeps its value across asks. Asking again from the same browser spends the unspent links that browser asked for before for that address, so only its newest works. A stranger asking for the same address spends none of them.

The budgets, counted on the mailbox an address delivers to (`rate_key`: casefolded, `ann+tag@` counted as `ann@`):

| Budget | Limit | Key |
|---|---|---|
| Per mailbox for each caller | 3 an hour | The mailbox and the caller. An IPv6 caller is counted by its /48 (`IPV6_SITE_PREFIX`) |
| Per mailbox from all callers | 20 an hour | The mailbox |
| Per mailbox from browsers that have signed in to it by link | 10 an hour, in place of the two above | The mailbox |
| Per caller, on the route | 10 an hour | The caller |

A browser that has signed in to a mailbox by link is known by `openantiquity_email_known`, scoped like the link cookie and kept a year. It holds a keyed hash of each of the last four mailboxes the browser signed in to (`KNOWN_MAILBOXES_MAX`), and nobody can make one without the server's key. Such a browser asks from the known-browser budget, so strangers using up the shared one from many addresses can't lock its owner out. `FIELDCLUB_RATELIMIT_ENABLED=false` switches every budget off.

### Following a link

`POST /auth/email/verify` `{token, email?}` spends the link with one conditional update: a link works once, within fifteen minutes (`LINK_LIFETIME`), and an unknown, spent or expired link all fail with 400 `link_invalid`.

- **In the browser that asked.** When the link cookie comes back, verify signs in at once.
- **In any other browser.** Verify answers 409 `confirmation_required` with `details.email` masked (`a***@example.org`) and spends nothing. It signs in only when posted again with the address the person types as `email`, which must be the one the link was sent to, ignoring case. Another address is 409 `email_mismatch`, and spends nothing either. The interface never shows the masked address ([Decision 0022](decisions/0022-signed-out-drafts-belong-to-the-tab-that-made-them.md)).

A followed link proves the address. `signin.user_for_email` signs in to the account that holds it, marking it verified if it wasn't, or makes one with that address. The answer is the person, as `GET /auth/me` gives them, with `asked_here`: false when the link was asked for in another browser, and the interface then takes no signed-out drafts over. Verify clears the link cookie and adds the mailbox to the known cookie.

## The development sign-in

`POST /auth/dev-login` `{handle, role?, display_name?}` signs in as a named test user, made if need be, through the same `begin_session` as every other sign-in, so it ends the session the browser presented. Given a role, the user ends up with it. A handle that was given up is refused, 409 `handle_held_back`, as it is everywhere else. `GET /auth/dev-outbox?to=` lists, newest first, the messages the log mailer sent to that address, each sign-in link apart. Both are on `dev_router`, mounted only when `FIELDCLUB_ENV` is `dev` or `test` and `FIELDCLUB_DEV_LOGIN` is on, and each checks again and answers 404 otherwise. `/meta` says so as `auth.dev_login`. They are how local development and the end-to-end tests get a session. Settings refuse `FIELDCLUB_DEV_LOGIN` in production.

## Sessions

A session is an opaque 32-byte random token (`auth/tokens.py`). The browser holds it in `__Host-openantiquity_session`, HttpOnly, SameSite=Lax, Secure and path `/`, or `openantiquity_session` without Secure in local development over http. The database holds only its SHA-256, with the user agent cut to 400 characters and a keyed hash of the address (`auth/sessions.py`).

| Setting | Default | Means |
|---|---|---|
| `FIELDCLUB_SESSION_DAYS` | 90 | A session ends this long after it was last used |
| `FIELDCLUB_SESSION_MAX_DAYS` | 365 | A session ends this long after sign-in however much it is used. Settings refuse a value below `FIELDCLUB_SESSION_DAYS` |

Each use, at most once an hour, pushes the expiry out again, never past the maximum. `POST /auth/logout` ends this session and is safe to call signed out. `POST /auth/logout-everywhere` ends every session the person has. A ban ends every session of the banned person (`services/moderation.py`). Expired sessions, and sign-in links spent or expired over a day ago (`LINK_KEPT`), are deleted by `sessions.purge`, which the `fieldclub-jobs purge-sign-ins` job runs (see [Ingest](ingest.md)).

`GET /auth/me` gives the signed-in person as `Me`, or 401 when nobody is, and 403 `banned` for a banned account. `GET /auth/session` gives `Me` or null, so a signed-out page load is no error. `Me` carries the stored display name, the address, `email_verified`, the full reputation, the settings, `age_band`, `terms_accepted_at`, `needs_welcome` and the account's own `id`. The id never changes, so the browser can tell whose drafts are whose after a change of handle. `PublicUser` never carries it, but it isn't secret: the moderation routes name a reported or acted-on person by it.

## The welcome step and the minimum age

Contributors must be 16 or over ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)). A first sign-in makes an account with no `age_band` and no `terms_accepted_at`, and `Me.needs_welcome` is true until both are set. Until then every route that stores a contribution refuses with 403 `onboarding_required` (`auth/onboarding.py`, `check_contributor`). The account routes stay open, so the person can finish the step, change their details, sign out or delete the account.

`POST /auth/welcome` `{age_band, accept_terms, handle?, display_name?}` stores both, once. Done again it is 409 `already_welcomed`. `accept_terms` other than true is 422 `terms_not_accepted`. Everything is checked before anything changes, so a refusal leaves the account as it was.

- **The bands** are `16_17` and `18_plus` (`vocab.AgeBand`). The minimum age is `FIELDCLUB_MIN_AGE`, 16 to 18, default 16. A band is accepted only when its youngest age is at least that (`allowed_age_bands`), so at 17 or 18 only `18_plus` is. `/meta` lists the accepted bands as `auth.age_bands`. A band outside them is 403 `below_minimum_age`, and an account already in a lower band is refused the same way on every contribution.
- **Handle only.** An account in the 16 to 17 band shows only its handle, never a provider name, and so does an account that hasn't chosen a band (`User.shows_handle_only`). `PublicUser` gives the handle as its `display_name` for them, and refuses to be built from anything but a `User`, so the rule can't be skipped. Welcoming into the 16 to 17 band without a chosen display name sets the display name to the handle.
- **A bio counts.** A bio is public free text, so `PATCH /auth/me` refuses a non-empty `bio` with `onboarding_required` until the welcome step is done, and with `below_minimum_age` for an account in a band the minimum age doesn't allow. Changing handle, display name or settings, and clearing a bio, stay open.
- **Field visits.** `/meta` serves `notices.field_visit_16_17`, which the evidence form adds for someone in the 16 to 17 band, telling them to go with an adult.

There is no private messaging and no private channel between members (Decision 0009). A person's page says so and offers only a report button. A private investigation has exactly one member ([Investigations](investigations.md)), and an uploaded photo is shown to other people only after a moderator or trusted member approves it ([Evidence and discussion](evidence-and-discussion.md)).

## Handles and display names

A handle is the unique name in `/u/<handle>`. A display name is free text shown beside contributions. `auth/handles.py` holds the rules for both, so the welcome sheet, `PATCH /auth/me`, a provider's name and the development sign-in all apply the same ones.

| Rule | Handle | Display name |
|---|---|---|
| Shape | 3 to 30 characters, a letter then letters, digits, `-` or `_` (`HANDLE_PATTERN`) | 1 to 60 characters on one line, runs of spaces closed up, NFC. No control, format, surrogate, private-use or unassigned character |
| Refused with | 422 `invalid_handle` | 422 `invalid_display_name` |
| Reserved words | `RESERVED`: admin, administrator, anonymous, eligible, guest, fieldclub, me, mod, moderator, openantiquity, root, staff, system | The same less `me` and `eligible`, plus "Former member" |

Nobody may pass for the project, its staff or a deleted account. Names are compared by their `skeleton`: NFKC, casefolded, marks dropped, Cyrillic and Greek letters drawn like Latin ones read as those, digits used as letters read as letters (`0` as `o`, `1` as `i`), anything but letters and digits removed, and `rn` read as `m` and `vv` as `w`. A number at the end is also set aside. A name whose skeleton holds either project name is refused (`PROJECT_NAMES`), and so is a staff word with at most two generic words from `STAFF_AFFIXES` on either side of it. The staff words are admin, administrator, moderator, mod, staff, system, root and official (`STAFF_WORDS`). So `Open-Antiquity`, `Open Antiquities`, `Admin-Team`, `Site Moderator` and `Аdmin` with a Cyrillic A are refused, and `Badminton` and `Staffordshire` aren't. A name that starts like a deleted account's label (`Former member (deleted)`) is refused, and so is a handle starting `Former-`.

A new account gets a generated handle such as `QuietBarrow42`, an adjective and an archaeological noun with two digits, or four after four taken tries, at most ten tries (`generate_handle`, `accounts.create_user`). Its display name is the provider's name when that passes the rules, and the handle otherwise. `GET /auth/handle-suggestion` offers a free generated handle for the welcome sheet. The unique constraint `uq_users_handle` decides who gets a name, inside a savepoint (`claim_handle`), and a taken one is 409 `handle_taken`.

A handle given up, by a change or by deleting the account, is never anyone else's to take (the `released_handles` table), and asking for it is 409 `handle_held_back`. The handle an account was given when it was made counts, once its holder chooses another. Whoever gave a handle up may take it back, but only one of their latest three (`MAX_TAKE_BACK_PER_ACCOUNT`). An older one stays held back and is tied to nobody, so it is refused to them too, and changing name again and again builds no store of names to go back to. A handle taken back leaves the table, so it isn't one of the three. Every write of a handle goes through `claim_handle` in `auth/handles.py`, which reads the hold after it has written the name and undoes the write when the name is held back. Someone else's request that was waiting for a name while its holder gave it up is refused that way, and so is the development login. A change to an account's details, the welcome step and the account's deletion each lock the account's row and read it again first (`lock_account`), after writing out anything set on it and not yet saved. So of two requests from one account at the same moment, the second gives up the handle the first left the account with, a second welcome finds the step done, and a change that waited for the account's deletion is refused as signed out. Each change of handle, on the welcome sheet or the account page, is counted against a budget of five a day for the account in each server process (`auth_handle_change` in `api/auth.py`), which slows how fast one account can take names out of use. A change of case alone gives nothing up. While a display name is still the handle, changing the handle changes it too.

## Changing your details

`PATCH /auth/me` `{handle?, display_name?, bio?, settings?}` changes the fields sent (`auth/profile.py`, `update_profile`). Null for handle, display name or settings means "leave it". An empty or null bio clears it. A bio is at most 1,000 characters (`MAX_BIO`) with no control character. `settings` is merged into what is stored one top-level key at a time, a key set to null is removed, and the result must be plain JSON at most 8,192 bytes and six levels deep. Everything is checked before anything changes.

| Route | Limit per caller |
|---|---|
| `PATCH /auth/me` | 120 an hour |
| A change of handle, counted once it succeeds | 5 a day |
| `POST /auth/welcome` | 30 an hour |
| `DELETE /auth/me` | 10 an hour |
| `POST /auth/logout`, `/auth/logout-everywhere` | 60 an hour, shared |
| `GET /auth/handle-suggestion` | 120 an hour |
| `POST /auth/email/verify` | 30 an hour |
| `POST /auth/dev-login` | 600 an hour |

## Deleting an account

`DELETE /auth/me` deletes the account at its owner's request and clears the session cookie (`accounts.delete_account`).

- **What goes:** the address, the provider identities, every session, the sign-in links for the account or its address, the bio, settings and picture column, the person's follows and notifications, their private investigations, their memberships and invitations elsewhere, and the file of every photo they uploaded. A shared investigation they own passes to an editor (`investigations.forget_account`, [Investigations](investigations.md)). A photo's row goes with its file, except for a refused or hidden photo, whose row stays so that the same image stays refused to everyone, and which nobody can download any more (`media.forget_account`). The files are deleted only after the deletion commits, so a failure leaves orphaned files rather than rows without one.
- **What stays:** findings, second looks, evidence, votes, comments, mentions, square surveys and investigation items, credited to "Former member". So do reports they made or that are about them, the moderation log, and their role, reputation and its events.
- **The row** stays, marked `deleted_at`, with the display name "Former member" and a handle of `Former-` and a random code. The old handle is held back for good, tied to nobody, and handles they gave up before stay held back, tied to nobody.
- **Markings they kept** stay kept by the account, so each is orphaned. Offers of the keeping to them or on what they kept are cleared, their pending suggestions are withdrawn, and each admin is told how many (`keeping.forget_keeping`, see [Findings](findings.md#keeping-and-suggestions)).

`backend/tests/auth/test_account_deletion.py` lists what deletion does to every column that refers to `users`, and fails for a new one until it is listed.

## People's pages

### The routes

`api/users.py` serves a person's page and its lists, and `services/people.py` holds the logic. Every answer depends on the viewer, so each is `Cache-Control: private` with `Vary: Cookie`. An unknown, deleted or banned handle is 404 `user_not_found`, whatever it was. Handles match without regard to case.

| Route | Gives | To whom |
|---|---|---|
| `GET /users/{handle}` | `ProfileOut`: handle, display name, role, bio, `joined_at`, public `reputation`, `reputation_total`, `counts` and `is_me` | Anyone. `reputation_total` and `counts.second_looks` are null for everyone but the person |
| `GET /users/{handle}/findings` | Their findings, newest first, as `GET /findings?author=` lists them for this viewer, as `FindingSummary` | Anyone |
| `GET /users/{handle}/contributions` | Evidence, comments and mentions together, newest first, each with its finding and kind | Anyone |
| `GET /users/{handle}/contributions?kind=second_look` | The findings they took a second look at, newest finding first, with no id, date or answer | The person. Everyone else gets an empty page |
| `GET /users/{handle}/points` | Each reputation event, newest first, with its finding where they may still see it | The person. Anyone else is 403 `points_are_private` |

The lists are paged by cursor (see [API](api.md)). An account that shows only its handle (see [The welcome step and the minimum age](#the-welcome-step-and-the-minimum-age)) arrives with the handle as its name and no bio.

What a page counts and lists follows the viewer. Findings that are withdrawn or hidden from the viewer, and anything deleted, are left out. A hidden comment or mention is left out for everyone but moderators and the person themselves, and hidden evidence for everyone. Second looks are counted and listed only to the person, without dates, and the public `reputation` leaves out the points answers earn (`reputation.ANSWER_REASONS`), so nobody can read from someone's page how they answered ([Decision 0008](decisions/0008-second-looks-are-blind.md), [Decision 0010](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)). How reputation is earned is [Confidence and second looks](confidence.md)'s.

### The page in the interface

`/u/:handle` (`features/people/ProfilePanel.tsx`) shows `GET /users/{handle}` as the server sends it. The panel's title is the display name, with `@handle` beneath when the two differ, so an account that shows only its handle shows it once. The picture is the person's initials (`ui/Avatar.tsx`). The head gives the role and the month they joined, and a sentence on what the role means for any role but member. Then come the bio and the four counts.

Two tabs, "Found" and "Helped", list what they found and what they helped with, 20 at a time with "Show more" (`PEOPLE_PAGE_SIZE`). The person's own page adds "Second looks", which never says how they answered, and "Points", with the total and where each point came from. Neither is asked for on anyone else's page. Someone else's page says that OpenAntiquity has no private messages and offers only a report button, and to a moderator or admin a "Moderate" link to that person in `/mod/members`. An unknown, deleted or banned handle reads "There's nobody here".

The words for roles come from the API, as `vocab.roles` in what [`GET /meta`](api.md#the-meta-document) answers (`roleWords(roles, role)` in `people/roles.ts`, given the vocabulary by its caller through `useRoles()`, which says only the role's id, with no hint, for a server that gives none), and the words for point reasons from `vocab.point_reasons` in the same answer (`pointWords` in `people/describe.ts`, which takes the sentence to the member or about them to a moderator; for a server that gives none it names a tier from `vocab.tiers` and says any other reason by its code, spelt out, with no id). There is no leaderboard.

## The interface's session

### Who is signed in

`features/account/session.ts` is the only place that knows who is signed in. `useSession()` answers from `GET /auth/me`, held in TanStack Query under `accountKeys.me` and kept until something changes it: `status` is `loading`, `signed-out`, `signed-in`, or `unknown` when the server couldn't be asked. It also gives `me`, `role`, `needsWelcome`, and `ready` for someone signed in and through the welcome step. `signedIn(client, me)` and `signedOut(client)` are how a sign-in, a sign-out, a deletion or a saved change of details tells the whole app.

`useSessionSync()`, mounted once by `AccountLayer.tsx`, keeps the answer true:

- A 401 from any request signs the whole interface out, and someone who was signed in is told so with "Sign in" (`onUnauthorised` in `api/client.ts`).
- A 403 `onboarding_required` from any request asks for the session again and opens the welcome sheet (`onForbidden`).
- A sign-in or sign-out in another tab is picked up through the `localStorage` key `fieldclub.session-changed`, whose value is only a nonce.
- Whenever the person changes, told apart by `accountIdentity(me)` (`person:` and the account's id), every query whose answer depends on the viewer is dropped and asked again, and every listener given to `onPersonChanged` is told, so a feature can forget what it keeps outside the cache. The finding last chosen, a marking's saved drafts, the saved answers of second looks, the review queue's state and photos waiting for approval are forgotten this way.

### Asking for an account

A feature gates a save with `useRequireAccount()` from `features/account/requireAccount.ts`. The function it returns resolves at once with the person when they are ready. Otherwise it opens the sign-in sheet, or the welcome sheet, over the current view, and resolves when they are ready or rejects with `AccountRequiredError` if they close it. When the session isn't known and the server can't be asked, it says so in a toast and rejects with `SessionUnknownError`, a kind of `AccountRequiredError`, rather than treating the person as signed out. A provider sign-in is a full-page round trip, so the promise never settles for it, and work that has to survive it is a draft.

### The sign-in sheet

The sign-in sheet (`SignInSheet.tsx`) offers each provider `/meta` lists as enabled, in the provider's own style (`ProviderButton.tsx`), then "Email me a link" when the emailed link is enabled, and the development sign-in when `auth.dev_login` is true. A provider button is a link to `/api/v1/auth/oauth/{provider}/start?next=`, with `next` set to the current path and map position read from the map itself (`returnPath.ts`), or to where the opener chose. `next.ts` checks every `next` by the rules in [Where a sign-in lands](#where-a-sign-in-lands), and the app follows one only through the router, never by assigning it to `location`.

A `signin_error` in the address opens the sign-in sheet with a message for its code and is then removed (`signinErrors.ts`). An unknown code gets the general message, and the code itself is never shown.

### The emailed link's page

The emailed link's token is taken out of the address before the app renders (`captureEmailLinkToken` in `emailLink.ts`, called from `main.tsx`), held in memory only, and sent nowhere but `POST /auth/email/verify`, at most once for each token and typed address. `/signin/email` (`EmailLinkPage.tsx`) exchanges it and follows the link's `next`.

A link opened in a browser that didn't ask for it asks the person to type the address they asked for it with, in a field that is empty and never filled in, and shows no masked address. "It isn't mine" forgets the token and signs nobody in. A different address is `email_mismatch`, and the page says that someone else's link would sign them in to that person's account and offers to ask for their own. A spent or expired link offers a new one with the same `next`. After a sign-in with `asked_here: false` the page forgets the sign-in this tab noted, so no drafts are taken over.

### The welcome sheet and the account page

The welcome sheet (`WelcomeSheet.tsx`) opens by itself once for someone who owes the welcome step, and whenever a save needs it. It asks for a handle, offering "Suggest another", an age band and acceptance of the contributor terms. It offers "Under" the minimum age, then each band `/meta`'s `auth.age_bands` accepts that the interface has a name for, youngest first (`bandChoices`, with `knownBands` and `minimumAge` in `features/about/facts.ts`): "Under 16", "16 or 17" and "18 and over" at the default minimum, and "Under 18" and "18 and over" at 17 or 18, each band in the words the about page uses. Every minimum age the settings take leaves `18_plus` accepted, so the list is never empty. Its hint says contributors must be the minimum age or over. "Under" stores nothing and offers to delete the sign-in just made. A `/meta` from a server older than `auth.age_bands` gives both bands, as the backend's default does. A server that still refuses the band chosen has its `below_minimum_age` message shown beside it.

`/account` (`AccountPage.tsx`) shows the person's name, handle, a link to their page, the moderation link for their role, their notifications, a form for display name, handle and bio, a sentence on pictures, and "Sign out", "Sign out everywhere" and "Delete my account". The bio is closed until the welcome step is done. Signing out with drafts in the browser asks whether to keep them, and deleting the account discards them unless told not to.

Both forms check a handle against the pattern in `account/handles.ts` before sending it, as a hint only, and show the server's own message for `invalid_handle` and `handle_held_back`, so a reserved name and one that was given up are explained in its words. The client keeps no list of reserved names.

## Drafts made signed out

Marking a finding, answering a second look and scanning a square all work signed out. The result is a draft kept in the browser, and drafts never reach the server until they are saved through their kind's saver (Decision 0002). Drafts live in `localStorage`, which survives a provider's full-page round trip.

### The store

`features/drafts/store.ts` keeps drafts under `fieldclub.drafts` as `{version: 3, drafts: [...]}`. A draft is `{id, kind, data, owner, createdAt, updatedAt, state}`, with `held` on a draft taken over at sign-in and `failure` on one that failed. `kind` is one of `DRAFT_KINDS` (`finding`, `observation`, `square`), and `data` is the owning feature's JSON, at most 100,000 characters (`MAX_DRAFT_CHARS`). `state` is `waiting`, `saving` while a tab holds a claim on it, or `failed` with its reason.

A feature defines its kind once with `defineDraftKind<T>({kind, label, parse, save, describe})` from `features/drafts/savers.ts`, which registers the saver and returns `put(data: T, id?)` and `read(draft)` bound to that kind. `useKindDrafts(draftKind)` reads that kind's drafts in a component with typed data, and `DraftBadge` goes beside anything drawn from one. `put` throws `DraftTooLargeError` for data too big to keep and `DraftBusyError` while the draft is being saved. Marking registers `finding` (`features/mark/findingDrafts.ts`), second looks register `observation` (`features/finding/secondLook/answerDrafts.ts`) and scanning registers `square` (`features/scan/squareDrafts.ts`). Fixture mode registers one stand-in kind, `fixture_probe`, for the end-to-end tests. A finding draft's id goes as the finding's `client_ref`, so one draft sent twice makes one finding (see [Findings](findings.md)).

Reading survives damage. An unreadable store is copied aside under `fieldclub.drafts.unreadable.<time>`, at most three copies, and reading starts empty. An older version is migrated: version 2's browser-wide epoch is dropped, so its signed-out drafts are nobody's until claimed. A newer build's store is left alone, and the page keeps its drafts in memory. When the browser won't store everything, what it refuses stays in memory and the rest, removals above all, is still stored. The drafts bar then says the drafts will go when the page closes.

### Whose a draft is

A browser can be shared, so `owner` records who made each draft ([Decision 0022](decisions/0022-signed-out-drafts-belong-to-the-tab-that-made-them.md)). It is `{account}` with `accountIdentity(me)` for someone signed in, or `{signedOut: visit}` for someone who wasn't. A visit is a random value in the tab's `sessionStorage` (`fieldclub.drafts.visit`), so a signed-out draft belongs to the browser tab that made it. A reload and a provider's round trip keep the visit, and a new tab, window or browser doesn't. It starts afresh whenever a signed-in person leaves the tab: a sign-out, a ban, the session running out or another account (`setDraftsViewer`).

`useDrafts`, `listDrafts` and `useKindDrafts` give only the viewer's own drafts (`isViewersDraft`): the signed-in account's, or, signed out, this visit's made in the last 24 hours (`VISIT_DRAFT_MAX_AGE_MS`). So the map, "Your marks", `/mark/:draftId`, the scan and the second-look cards never show anyone else's. `useAllDrafts` and `listAllDrafts` give every draft in the browser, for the drafts bar, the account page and the scan's layout. Drafts whose owner is the account's former identity, its creation time (`formerAccountIdentity`), become the person's own when they sign in (`adoptFormerDrafts`).

### Taking drafts over at sign-in

The sign-in sheet notes in `sessionStorage` (`fieldclub.drafts.signin`) that a sign-in started in this tab, from which visit and how: a provider's button, an emailed link asked for, or the development sign-in (`noteSignInStarted`). Only a sign-in that finishes in the same tab, the same way, within 30 minutes takes over that visit's drafts (`SIGN_IN_MAX_MS` and `adoptDraftsAfterSignIn` in `store.ts`, called from `useDraftAutoSave.ts`). A provider's comes back as the page loading signed in, and the others finish in the page (`onSignedInHere` in `session.ts`). Reading the note forgets it. The emailed link's page forgets it when the server answers `asked_here: false`. A page that loads already signed in without a note, or hears of a sign-in from another tab, takes over nothing.

Every draft taken over at sign-in is `held`, whatever its kind ([Decision 0024](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)). It waits until the person presses "Send" on it or "Send all" in the drafts bar, "Send it and see how it compares" on a second look's card or in the review queue, or "Save finding" on the draft's own form (`sendHeldDraft`). Changing a held draft keeps it held. A toast says how many drafts from before the sign-in are waiting, with "Show", and the drafts bar says the same with the reason: they were made in this tab before the sign-in, and someone else may have used it first.

### Saving

Once the person is ready, every waiting draft of theirs with a saver that isn't held is saved exactly once (`saveWaitingDrafts`): one run at a time in a page, a Web Lock (`fieldclub.drafts.save`) across tabs, and a claim on each draft in storage, which another tab may take over after two minutes (`CLAIM_LEASE_MS`). A saved draft is removed, unless it was changed while it was being sent, when it waits to be sent again. A failed one stays with its reason and can be tried again. A 401 or `onboarding_required` stops the run and leaves the rest waiting. A toast says how many were saved, and how many failed.

Drafts that aren't the viewer's own are never saved unasked. The drafts bar (`DraftsBar.tsx`) shows them by kind alone, without their description, and offers "Save as mine" to someone signed in and "Discard" to anyone (`claimDraftsAsOwn`). A discard can be undone from its toast.

## Constraints

- A visit is a tab, not a person. Whoever sits down at a tab someone left open sees that person's signed-out drafts as their own, and only the hold on taken-over drafts stands between them and sending them.
- Drafts made in one tab and signed in from another, or before an emailed link opened elsewhere, have to be claimed with "Save as mine".
- A session lasts at most `FIELDCLUB_SESSION_MAX_DAYS` from sign-in, and a deleted account can never sign in again.
- An account's address is set only from a verified address nobody else holds. OpenStreetMap and Facebook never put an address on an account or link one.
- The emailed link works only within fifteen minutes and once. Asking from a browser that has never signed in to the mailbox shares a budget of 20 links an hour with every stranger.
- A provider sign-in is a full-page round trip, so nothing in memory survives it.
- Nothing frees a handle that was given up, short of its former holder taking it back. No admin action removes a row from `released_handles`, so a name taken and given up by mistake, or taken to keep it from someone, stays out of use. Any account can do that to a free name, at the rate the budget for handle changes allows.
- The budget for handle changes is counted in the route, from the handle the request loaded before the lock. Of two requests from one account at the same moment, the second can be counted for a change the first made, and its own change goes uncounted when it ends on the handle it loaded. Either way the miscount is one of that account's five for the day, and no handle is freed.
- Only the handle itself is held back, compared without case. A look-alike of a given-up handle, such as `Barr0wBeth` for `BarrowBeth`, is free to take.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Sessions, the dependencies, tokens, cookies | `backend/src/fieldclub/auth/sessions.py`, `deps.py`, `tokens.py`, `cookies.py` |
| Provider sign-in and the flow cookie | `backend/src/fieldclub/auth/oauth.py`, `oidc.py`, `flow.py`, `signin.py`, `redirects.py`, `failures.py` |
| The emailed link | `backend/src/fieldclub/auth/email_link.py`, `mailer.py` |
| Accounts, handles, details, the welcome step | `backend/src/fieldclub/auth/accounts.py`, `handles.py`, `profile.py`, `onboarding.py` |
| The routes | `backend/src/fieldclub/api/auth.py`, `api/users.py` |
| People's pages | `backend/src/fieldclub/services/people.py`, `schemas/people.py`, `frontend/src/features/people/` |
| The interface's session, sheets and pages | `frontend/src/features/account/` |
| Drafts | `frontend/src/features/drafts/` |

The backend's tests are in `backend/tests/auth/` and `backend/tests/people/`, with fake providers in `tests/auth/fakes.py`. The interface's unit tests sit beside each file. The browser tests are `frontend/e2e/account.spec.ts` and `drafts.spec.ts` against a stubbed server, and `frontend/e2e-full/account.spec.ts` and `email-link.spec.ts` against the real one. How each runs is [Testing](testing.md)'s.

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Provider sign-in over its rate limit | The start and the callback answer a JSON 429 in the browser's window instead of redirecting with `signin_error`, and the callback leaves the flow cookie | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0002 — Accounts are required to save](decisions/0002-accounts-required-to-save.md)
- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0010 — People who answered are named only to those who may see answers](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)
- [Decision 0020 — Sign-in providers' pictures are not shown](decisions/0020-sign-in-providers-pictures-are-not-shown.md)
- [Decision 0022 — Signed-out drafts belong to the tab that made them](decisions/0022-signed-out-drafts-belong-to-the-tab-that-made-them.md)
- [Decision 0024 — Drafts taken over at sign-in wait to be sent](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)
- [Decision 0052 — A provider sign-in keeps its flow in a signed cookie, and links accounts only by addresses it can trust](decisions/0052-a-provider-sign-in-keeps-its-flow-in-a-signed-cookie-and-links-accounts-only-by-addresses-it-can-trust.md) (Proposed)
- [Decision 0053 — An emailed link never says whether an account exists, keeps its token out of logs, and is limited in layers](decisions/0053-an-emailed-link-never-says-whether-an-account-exists-keeps-its-token-out-of-logs-and-is-limited-in-layers.md) (Proposed)
- [Decision 0054 — A link opened in another browser signs in only when the address is typed in full](decisions/0054-a-link-opened-in-another-browser-signs-in-only-when-the-address-is-typed-in-full.md) (Proposed)
- [Decision 0055 — A handle given up is held back for a year, and an account holds back at most three](decisions/0055-a-handle-given-up-is-held-back-for-a-year-and-an-account-holds-back-at-most-three.md) (Proposed)
- [Decision 0056 — Deleting an account keeps what was contributed, credited to a former member](decisions/0056-deleting-an-account-keeps-what-was-contributed-credited-to-a-former-member.md) (Proposed)
