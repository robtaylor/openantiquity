# Changelog

All notable changes to OpenAntiquity are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/). OpenAntiquity is a deployed
service, so entries are dated, not versioned.

## [Unreleased]

### What this means for you

OpenAntiquity has been live at openantiquity.org since 12 November 2026. This is what it does for you.

- A pull request is marked "deployed to preview" once for each build of its test copy of the site, with the copy's address. Taking one of the ten places for a copy, and giving one up, are no longer listed as deployments, so a push to a pull request that changes only documents adds none.
- The names of the kinds of helper in Help wanted, and what each does, come from the server. Nothing changes in what you see.
- The reason given with each award of points comes from the server, once for the member and once for a moderator reading about them. A moderator's list of members now says that two people endorsed evidence "they added", where it said "you added".
- The words for how evidence bears on a finding, what a site visit found and what each person did for a finding come from the server. Nothing changes in what you see.
- The names of what a moderator can act on and what each action did, in the moderation log and on the report and hide buttons, come from the server. Nothing changes in what you see.
- The groups of activity the feed's filter offers, and their names, come from the server. Nothing changes in what you see.
- The names of roles, and what each means, come from the server. Nothing changes in what you see.
- The list of members who could be trusted takes the points they need from the server. Nothing changes in what you see.
- The two search fields take the longest search they allow from the server, so the two can't drift. Nothing changes in what you see.
- "Scan a square" takes its limits from the server, so the two can't drift. Nothing changes in what you see.
- The height profile takes its caps on points and samples from the server, so the two can't drift. Nothing changes in what you see.
- The notices about terrain the map and the height profile can't get take their words from the server that refused, so they can't drift from it. Nothing changes in what they say.
- A screen reader now gives the form for adding a LIDAR view as evidence the name its heading shows, "Add LIDAR view". Before, it was named "Add lidar view", which is read as a word.
- With two layers compared, the map's notice says why terrain in the comparison pane is blank even when the main pane also has a blank tile the server gave no reason for. Before, it said nothing.
- The welcome sheet offers only the age bands this copy of the site accepts, and says its own minimum age.
- The height under the pointer says plainly when a copy of the site doesn't fetch the one-metre LIDAR, rather than that it hasn't yet.
- The guide's account of how a finding climbs says that moderators' and admins' answers count as a trusted member's.
- The marking form says who will see a protected site's exact place in one sentence. The rule that downloads give the exact place to fewer people is said on the finding's page, where its level is changed.
- A moderator's tools on a finding's page now follow what the server allows, and say at once whether the finding is hidden, without reading the moderation log.
- When a moderator looks someone up, each thing they can't do says why in the server's words, such as that only an admin makes a moderator, rather than one sentence covering several rules.
- A finding's timeline now says why each step up or down the ladder happened, such as a second look or a vote, even when no single piece of evidence did it. It names nobody. Its steps come with the finding, so the page makes one request fewer.
- The code is open. It is published at github.com/robtaylor/openantiquity under the GNU Affero General Public License, version 3, so anyone may read it, change it and run their own copy, and whoever runs a changed copy has to share its source.
- "Report a problem", on the about page and wherever something fails to load, opens a short form that shows exactly what it will send and lets you open it as a GitHub issue or copy it. It never gives where the map is unless you tick for it, and then only the one-kilometre square and the zoom. A page showing a finding, a draft or an investigation doesn't offer it.
- The about page links to the source code and the list of known problems, and says which build is running.
- A new issue on GitHub offers two short forms, one for something that isn't working and one for an idea. Once a maintainer has read an issue, they may ask an AI agent (Claude) to read it and the code and answer there. Its comment says an AI wrote it and that it can be wrong. "Report a problem" on the site still opens a filled-in issue as before.
- A maintainer can also ask the AI agent to work on an issue. It writes a test that shows the problem, then the change, working as a user of its own on the machine that can't touch anything else there. Its work goes on a branch of its own only after a separate step has checked it. A comment on the issue says what it did, quotes the agent's own words as its own, and notes that an AI wrote it, and a maintainer reads the change before anything lands. So far it has run on test issues only.
- A test copy of the site made for a proposed change says so in a strip across the top of every page, and that anything made there is thrown away. Search engines are told not to list it, and it sends no email. The live site is unchanged.
- If you want to work on the code, each part of it now has a page that says what it does today, under `docs/architecture/` in the repository. Start at its `README.md`.
- A pull request from an agent's branch, or one opened by anyone but a maintainer, gets its test copy of the site only once a maintainer has read it. A comment names the commit in full, and the maintainer adds the label `preview` to make the copy. If the agent is still working on that branch when the label is read, no copy is made, and the comment says to add the label again once the agent has finished. When someone other than a maintainer opened the pull request from an agent's branch, the maintainer first approves that commit in a review, and the copy is made only of the commit they approved.
- It is called OpenAntiquity, at openantiquity.org. While it was being built it was called Field Club, and two early letters to record holders carry that name.
- You can look at England's LIDAR as slope, sky-view, relief and other views made for spotting earthworks, and light it from any direction you like. You don't need an account to look at anything.
- Designated sites and other heritage records sit on the same map, each with who published it and under what licence. Where a record office doesn't let us keep its records, the map asks it directly or links to its own site.
- Heritage records kept here are read again from their sources about once a week, so a change at a source can take up to eight days to show.
- Radiocarbon dates from XRONOS are refreshed again. The weekly read had failed since XRONOS moved its dates for England, Wales and Scotland under its `GB` label, so they had stayed as they were on 29 November.
- A finding can be marked as a building or ruin: the walls or foundations of a house, a barn, a chapel or another building, standing or fallen. It sits beside "Settlement earthworks" in the list of what it looks like.
- You can mark something you think is there. Other people then take a second look without seeing what you said, and the finding climbs from "Spotted" to "Seen by others" and on as people agree and add evidence.
- A heritage record linked to a finding now says what kind of record it is, where it comes from and under what licence, and the start of what its source says. Its name opens the record's page here, and "See the original record" opens the source's own page in another tab.
- A name read from the six-inch map of about 1900 now has "See it on the old map", on its page and wherever it is linked to a finding. It opens that map at the place the lettering sits, on the National Library of Scotland's viewer.
- A finding's page now says who found it, and who keeps it when someone else does. Found by is the credit and never changes. Whoever keeps a marking can change its shape and its words.
- You can suggest a change to someone else's line or shape. "Suggest a change" opens the drawing tool on it, and its keeper sees your suggestion drawn beside the shape as it is, under "Suggested changes", and accepts or declines it. An accepted change names you in the timeline. A suggestion you haven't sent stays on the map, like an unfinished marking, and nothing else takes the tool from it without asking.
- Pending suggestions are shown only to people who are signed in.
- A keeper can hand a marking on with "Hand it on". The person asked sees "Keep this marking?" on its page and answers "Take it on" or "No thanks". Nothing passes until they take it on.
- When the account of someone who kept markings is deleted, the admins are told, and they find those markings under "No keeper" in moderation. An admin can offer one to a member, or put back an earlier shape of one that causes trouble. The finding, its second looks and its evidence stay. Nobody else is shown that a marking has no keeper.
- "Change the shape" asks before it discards something you haven't saved, an unfinished marking or a change to another finding's shape, and can take you back to it.
- Findings are easier to spot at a glance. Their markers are larger, with a light ring inside the dark edge, so even a grey "Spotted" one stands out on grey or colourful terrain. Heritage record squares are smaller and a little fainter, so they sit behind the findings.
- Zoomed out, the map no longer fills with numbered squares counting heritage records, so the findings stand out. The counts are a switch in the Layers panel, "Counts when zoomed out", under the heritage records, and a link you share keeps it on. Single records still appear as you zoom in.
- Findings stay on the map and in the Explore list however far out you zoom, where they used to vanish below a county's width. Where there are more in view than the map can draw at once, it says so, and zooming in shows the rest.
- A marking you haven't finished no longer hides when you close the tool. It stays on the map, dashed, and pressing it takes you back to it. "Mark a finding" pressed somewhere else leaves the map where it is and asks whether to go to the unfinished one or discard it and start here, where it used to jump to it. A discarded marking can be undone.
- The map zooms in two levels further, so something a couple of metres across can be drawn round without its points crowding each other. The terrain itself is no sharper there: the survey is one-metre data.
- "Change the shape" on something small now brings it up to a size you can work on, where it used to stop while the shape was still a few pixels across.
- A right-click on the map, which on a Mac is also a two-finger click or a Ctrl-click, no longer leaves a drawing for "Open elsewhere". While you are marking or changing a shape it does nothing.
- The code is one press away: a GitHub link sits at the foot of the left-hand rail with Guide and About, and under "More" on a phone.
- The map opens on Multi-direction shade, lit from three sides so that nothing hides by running along the light. Composite and the other views are a press away in the Layers panel.
- Zoomed out, the map names its cities and towns again, with smaller places appearing as you go in. The record counts used to crowd them out.
- Opening the Layers panel and closing it no longer takes the map back to the record, finding or investigation whose page is open. The map stays where you had moved it.
- Clicking the map inside a very large record, such as the extent of a county-wide survey, no longer opens that record and carries the map off to its middle. A record that fills the whole view isn't opened by a click inside it, and a record you open by clicking the map leaves the map where you clicked.
- Opening a road you're zoomed in on, or pressing "Change the shape" on it, no longer takes the map off to the middle of the road or out to the whole of it. The map stays on the stretch you were looking at.
- A marking you haven't saved is no longer lost when you open the Layers panel, a record or anything else over it, or close the marking panel. Open "Mark a finding" again and it carries on where you left it.
- Jumping to somewhere nobody has looked at yet no longer ends with "the layer isn't loading". The terrain there takes a few seconds to draw the first time, and the map now waits for it.
- The switch for the roads and names drawn over the terrain is the first thing in the Layers panel. Switch it off to see the terrain alone.
- A finding can be a spot, a line or a shape. Tap once for a spot, keep tapping for a line, straight or curved through your points, and tap the first point to close it into a shape. A line can run as far as a Roman road, and you can carry it on from either end later. On a phone a long press on a point switches it between straight and curved, and every gesture has a button that does the same.
- While you draw, a short list on the map, where the search box usually sits, shows what each tap, drag and key does at that moment, with a button to search instead and one to fold it away. A faint dot half way along each stretch of a line adds a point there when you drag it, which is how you bend a curve where it strays.
- When you add to a line others have already looked at, their second looks still count, and the page says how much is new and asks for a look at it. Most of what they looked at has to stay where it was.
- Where findings overlap, a tap opens the most specific one, a point before a line and a line before an area's edge. Where two are alike, you choose from a short list. An area opens from its edge, so whatever lies inside it stays easy to reach.
- A protected line or shape is shown to people who aren't signed in only as its one-kilometre square, on the map, on its page, in the activity feed and in downloads.
- While you take a second look, the heritage records are hidden as well as the findings, so a record at the spot can't answer the question for you. They come back once you've answered.
- You can try marking, answering and scanning before you join. What you do is kept in your browser, and when you sign in from the same tab it waits for you to press send, so nothing someone else left in an open tab is saved as yours.
- On a shared computer, nothing the last person drafted is saved to your account or shown as yours. You see that it's there, by kind alone, and can discard it, or save it as yours if you made it.
- An emailed sign-in link opened on another device asks you to type your address, and signs you in only if it's the one the link was sent to.
- You can sign out on every device at once from your account page. A session ends after 90 days unused, and a year after you signed in at most.
- A mention whose link would show where a protected finding is shows its title alone to people who see only the square, and says why. A map view or height profile near such a finding in an investigation says it is held back.
- Signing in is with Google, Apple, Microsoft, Facebook or OpenStreetMap, or an emailed link. You must be 16 or over to add anything.
- Nothing anyone links, writes or draws beside a protected finding gives away more than its one-kilometre square to people who see only the square: map links, saved map views, height profiles and an investigation's notes and area included.
- Nobody can tell how a named person answered a second look from what happens when their role changes or they are banned.
- A map view drawn near a protected finding is held back in every investigation, not only one that holds the finding, and still after the finding is taken off. An investigation's area near one is shown as whole one-kilometre squares, and its title is hidden the same way in the activity feed.
- If you edit an investigation that hides a place from you, what you can't see is kept as it was: edit around each "[position hidden]" and leave it in place.
- Your own map views and notes in an investigation are always shown to you as you made them.
- Positions written in full-width figures, plus codes and short links to map sites are hidden or refused like grid references.
- Once you have signed in with an emailed link, that browser can still ask for a link when strangers have asked for too many for your address.
- Names that pass for staff or for a deleted account, such as "Site Moderator" or "Former member (deleted)", are refused, and changing your handle again and again can't reserve names.
- Pages from OpenAntiquity make your browser fetch nothing from Google, Facebook or the other sign-in providers: profile pictures from them aren't shown.
- Possible burial mounds and other sites at risk from looting are shown as a one-kilometre square to anyone who isn't signed in.
- A finding is open or protected. The restricted level is gone, because it kept a finding's exact place from people who could still draw beside it.
- There are no private messages. Everything people say about a finding is public and attached to it.
- If you find an object, OpenAntiquity records nothing about it and tells you who to report it to in your part of the UK.
- A second look counts the moment you press your answer. You can then say what you think it is, or not, before you see what the finder and everyone else said. If you leave in between, you're offered the same choice when you come back.
- If a protected finding's title or note says where it is more closely than its one-kilometre square, the form says which one and what to take out.
- When a video, article, podcast or paper talks about a finding, you can add it to the finding's page. You see what the link is before you save it, and a video opens at the moment the finding comes up.
- A finding's page has a timeline of what has happened on the ground and on record, such as visits, surveys, digs and new heritage records, and says which of them moved it up.
- You can keep a notebook for a piece of work, an investigation, gathering findings, records, map views and notes, and publish it when you're ready.
- "Scan a square" sends you to a square few people have looked at, so the whole country gets looked over and not only the famous places.
- Each person has a page showing what they have found and checked. Someone aged 16 or 17 shows only a handle.
- Anything that looks wrong has a Report button. Moderators see reports in one place, and everything a moderator does is logged.
- A ground photo is shown to everyone only after a moderator, archaeologist or trusted member has approved it.
- A guide shows how to read LIDAR, with real earthworks beside the modern things that look like them, and the about page gives the terms, the privacy notice and how to ask for something to be taken down. Those four notices are drafts until they have been checked.
- The height beside the grid reference is shown with "≈" when it comes from the far-out overview and not from the one-metre survey. Rest the pointer on it and it says why.
- When terrain can't be drawn, the map says why: the server is busy and the map is asking again, or part of the terrain can't be read just now and stays blank. Terrain the server puts off is asked for again after the wait the server names, and no sooner. Where the terrain stays blank and the street map is switched off, the map is empty, so the notice offers "Show the streets". A drag that starts on one of the map's notices moves the map under it.
- A height profile the server puts off says why, tries once more after the wait it was given, and then offers "Try again".
- A finding's timeline lists every step it has taken on the ladder, up or down, by date. A step that a visit, a survey or a new record caused is shown on that entry.
- A finding saved without a title is named from what it looks like and the square it is in, and the name follows it when you move it. A line or a shape could be named for the wrong square before.
- The guide gives the ladder's numbers: how much each kind of member's answer weighs, and what each step needs.
- Help wanted counts each kind of work exactly, where it used to say "or more".
- "Open elsewhere" says what the tags on its links mean. Credits in the status bar and beside a record use each source's short form.
- A handle that is refused says why.
- The terms, the about page and the welcome step link the licence your contributions are under, and the notices say how to reach the project.
- Moderators can look up a banned or a deleted account. The lookup offers the roles, the ban or the lifting of one that the server allows for that person, and says why it doesn't offer the rest. A ban is given from the lookup: a reported person's card and each "Could be trusted" card link to it.
- Every date is the day in Britain, wherever you read it from. A record's survey date no longer shows as the day before west of Greenwich, and something done just after midnight in summer no longer shows as the day before on a finding's page.
- The guide says what the Environment Agency's and the National Library of Scotland's hillshades are and what each is good for.
- While two layers are compared, the map says why terrain on the right-hand side is blank, as it already did for the left.
- A height in the status bar marked ≈ can be pressed, by keyboard or by touch, to say why it is only approximate. The reason used to show only when a mouse rested on it.
- If you run your own copy without the elevation supply's login, terrain it can't fetch is blank at once with a notice saying so, where it used to say it was being prepared and then refuse.
- Opening Invitations in the investigations list no longer shows your own investigations, each with Accept, for a moment before your invitations arrive.

### Changed

For whoever runs the service, as it moves to Fly.io (Decision 0018):

- Buckets are reached through the S3 interface, such as Tigris, and no longer through Cloud Storage. `FIELDCLUB_STORAGE_BACKEND=s3` replaces `gcs`, `FIELDCLUB_S3_BUCKET`, `FIELDCLUB_S3_PREFIX` and `FIELDCLUB_S3_NAMESPACE_BUCKETS` replace the `FIELDCLUB_GCS_*` settings, and terrain folders are written `s3://bucket/prefix`. A `gs://` folder is refused at start-up.
- Anything kept in a bucket needs `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_ENDPOINT_URL_S3`, as Fly sets them when a Tigris bucket is attached, and the settings refuse to load without them. `AWS_REGION` is `auto` when unset.
- `DATABASE_URL`, as Fly attaches it, is read on a Fly machine when `FIELDCLUB_DATABASE_URL` is unset, and ignored anywhere else. Either may be a plain `postgres://` address, and Fly's pooled host is replaced by its direct one. The address used is logged with its password masked.
- `FIELDCLUB_CLIENT_IP_HEADER` names a header the proxy sets to the visitor's address. On Fly it must be `Fly-Client-IP`, and production accepts it in place of `FIELDCLUB_TRUSTED_PROXY_HOPS`.
- On a Fly machine the settings refuse to start unless `FIELDCLUB_ENV=prod` and `FIELDCLUB_CLIENT_IP_HEADER` are set, as they refuse anything but production on Cloud Run.
- The image listens on 8080 unless the platform sends another `PORT`, and no longer sets `CPL_MACHINE_IS_GCE`.
- The live event stream finds a database connection that went silent, as one may while Fly has a machine suspended, within about ten seconds of the next visitor, and tells browsers to refresh what they show.
- A full ingest run whose lock went with its database connection fails with `ingest_lock_lost` instead of deleting records.
- The deployment is now Fly.io: `fly.toml` for the web app, a second app for the jobs that alone holds Defra's login, `infra/fly_jobs.py` to build the jobs app's own image and start each job as a machine under a time limit, `infra/fly-secrets.sh` to set secrets without showing them, and `deploy.yml` deploying with a deploy token from main. `infra/README.md` is the new runbook. The Google Cloud deployment stays in `infra/terraform` until the cut-over, and an image built from main no longer runs there.
- `FIELDCLUB_REDIRECT_HOSTS` lists the site's other names. A request for one is answered 308 with the same path on `FIELDCLUB_PUBLIC_URL`.
- `fieldclub-jobs due` deletes old sign-ins, then runs whichever of the channel scan and the source refresh is due, for a scheduler that can only start it every hour.
- An ingest download removes the copy it replaces before it fetches, so the disk that keeps downloads needs room for one copy of each file and not two. If the disk fills all the same, the download removes what it had fetched and the run fails with `DiskFullError`, so one source can't leave the others without room (Decision 0043).
- The deploy workflow asks `/healthz` once as its last step, which wakes a machine, and fails if the site doesn't answer.
- The source refresh writes down each of its runs, in a new table, `refresh_runs`. Its rules moved from `jobs/sources.py` to `services/refresh.py`.
- The refresh fetches each source again a week after its last good run, and no sooner. The thirteen that were fetched every night, the National Heritage List layers among them, now wait a week like the rest, so a change at a source can take up to eight days to show here. The owner chose it on 2026-11-28, because what the sources hold changes slowly. A test refuses a source that asks for less than `services.refresh.DEFAULT_MAX_AGE`. The refresh job still runs every night. A file a run kept is reused for a day, as before (`adapters.download.SAME_DAY`), so a run that failed on what it fetched reads a new file the next night.
- `FIELDCLUB_TERRAIN_API_FETCH=false` stops the API adding tiles to the mirror, for a web app that holds no supply login: a tile it lacks is answered `elevation_unavailable` without writing anything.
- Terrain tiles draw on Fly. GDAL was told where the bucket is on one thread only, and tiles are drawn on others, so every tile failed there. The setting now reaches every thread.
- A deploy checks the elevation mirror before it replaces anything (`fieldclub-release`, Decision 0027): every tile of the catalogue is there and one can be read as a map tile reads it. `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING` lets a deploy through with tiles missing. A server that can't add tiles says in its log which ones the mirror lacks.
- On Fly a machine draws four tiles at once and keeps 16 waiting, inside its soft limit of 20 requests, so a burst of uncached tiles is answered `tiles_busy` before it can hold every request slot. The jobs app is no longer given a session key.
- The settings refuse a mirror and national overview folder that are the same or one inside the other, and an overview build removes only its own build files.
- A misnamed or missing bucket is now an error at the first read or write, instead of an empty folder or an elevation lock that waits and then says "being prepared".
- `infra/jobs/mirror_shard.py` takes the shares to run as `--shares 4 --share N`, one or more, in place of Cloud Run's task variables.
- The interface takes from `/meta` what it used to keep copies of: the sensitivity levels' words, the link vocabulary, each next step's label and description, which evidence kinds are follow-ups, the ladder's numbers, the licence address and the contact. It refuses a `/meta` that lacks any of them, after asking for it once more past the browser's cache.
- The moderators' member lookup asks `GET /mod/users/{handle}` what may be done to a person and offers only that. The interface no longer holds the rules for roles and bans.
- The interface sends no title with a new finding when none was typed, so the server names it and renames it when it moves.
- A terrain tile refused with 429 is asked for again as one refused with 503 is, after the wait the server names. In development, a tile refused because the elevation supply isn't set up is drawn blank and asked for once, and the map says why.

### Added

- A pull request from a branch of the repository gets a preview of the whole site at one of ten fixed addresses, `https://openantiquity-preview-NN.fly.dev`, with its own copy of the live database, and gives it up when it closes. `infra/fly_previews.py` claims, deploys, releases and lists the ten slots, and `.github/workflows/preview.yml` runs it on each pull request and writes the address in a comment. Previews have run since 6 December 2026. Sign-in on one is by Google or OpenStreetMap, through clients made for previews alone, and opens the account the same sign-in opens on the live site.
- `claim` in `infra/fly_previews.py` forks the previews' template only while its machine is stopped, waiting up to `template_wait_s`, 25 minutes, for a nightly copy to finish. A fork taken mid-copy on 2026-12-06 had 1.8 GB of log to replay before it would answer, which is hours, and its claim failed with the slot held. A database still starting up now says so when the claim gives up, and how to get a clean one.
- The nightly copy of the live database into the previews' template: `infra/fly/snapshot.sh` dumps, restores, checks and swaps the copy in whole or leaves the last good one, `infra/fly_snapshot.py` keeps its daily machine on Fly and reads the template's age, and `template-check.yml` opens an issue each morning the template is more than two days old.
- An area doc for every area of the code under `docs/architecture/`, eighteen in all, each written from the code and checked against it by a second reader. Every decision record now carries a status set from what the code does and a link to the doc that describes it today. Seven are only partly in effect, and `docs/plans/interface-leftovers.md` lists what each lacks.
- `GET /meta` says whether the development sign-in is on, which age bands the welcome step accepts, the contributor terms, each feature class's starting sensitivity and, per nation, where to report a find.
- `GET /auth/session` answers with the signed-in person or null. `GET /auth/me` carries a stable `id`, and `PATCH /auth/me` removes the picture a sign-in provider gave.
- `POST /findings` takes a `client_ref`, so a draft sent twice is saved once.
- `GET /records/{id}/findings`, the nearest settlement in `GET /geo/point`, what each context link shows, and how to read each live source.
- Explore lists the findings in view beside the map, kept in step with it, with filters for step, state and what a finding looks like. Choosing a finding in the list or on the map opens it and marks it.
- "Mark a finding": place a mark by tapping, clicking or with the keyboard, drag or nudge it, pick what it looks like and save. A title, the view you were using and the period are filled in for you. Signed out, the finding waits in your browser as a draft and is saved once you sign in.
- A finding's page shows how far it has got up the ladder and what would move it up, each with a button for what you could do about it. You can give it a second look there, add evidence of every kind, ground photos included, link a heritage record, join the discussion and follow it. It names the nearest place, and one press shows it as its finder saw it. Its finder can edit it, withdraw it and protect it more, and a moderator can lower its protection with a reason for the log. What anyone is offered is what the server says they may do. Evidence says how many people endorsed and disputed it. A page left open while the site is updated gets the buttons for a new kind of next step without being reloaded.
- Second look: findings waiting for another pair of eyes, one at a time, in the view their finder used and with nothing about what they thought. Answer with one press, or the keys 1, 2 and 3, which sends it at once, add detail if you like, and then see the finding, how your answer compares and whether it moved it up. Nearby findings come first. Signed out, your answer waits as a draft you can still change, and is saved and revealed when you sign in.
- Mentions on a finding's page, newest first, with adding one after a look at what the address holds, and removing your own. Mentions the channel scan found are marked as found automatically. "Recent mentions" lists them across the map, with each finding as you may see it.
- The follow-up timeline on a finding's page, drawn from its site visits, surveys, digs, heritage records and designations, in date order.
- Help wanted: the next steps on everyone's findings, by the kind of work they are, such as map detectives checking old maps and sky checkers looking at aerial photos. Each finding opens with the form for that work ready. Second looks are offered only through the blind queue.
- Investigations: a notebook tied to the map for one piece of work. Start one with a title, then gather findings, heritage records, saved map views, height profiles, references and notes in it, in the order you choose, from its own page or with "Add to an investigation" on a finding, a record, a height profile or the layer panel. Notes take headings, bold, italics, lists and links. It starts private; make it unlisted or public to invite people by their handle, who join once they accept. Download it as GeoJSON, as a spreadsheet with Historic Environment Record field names, or as a printable report. Something taken out of one can be put back with “Undo” for a few seconds.
- Scan a square: one press sends you to a one-kilometre square few people have looked at, near where you are looking, framed on the map with the ground outside it shaded. Look it over in any view, mark what you see, then say "Nothing obvious" or "I marked something", or skip it, and one more press brings the next. Saving a finding you marked there brings you back to the square. An empty square counts: it shows the ground was checked. Signed out, your squares wait in your browser and are saved when you sign in. The scan coverage layer shows how many people have looked over each square in view.
- Activity: what people have been doing, newest first, in plain sentences, everywhere or in the map's view and by kind. A second look's part in it names nobody. It keeps up by itself while the page is open.
- Notifications: a quiet count on Account when a finding you follow changes, and the list on your account page, marked read as you see it.
- A finding's page shows a move up the ladder as it happens, without a reload.
- Profiles, a Report button on findings, evidence, comments, photos, mentions, investigations and profiles, the moderators' queue and log, and photo approval.
- The guide to reading LIDAR, the about page with its credits, and four draft notices: contributor terms, privacy, reporting and takedown.
- Downloads are named `openantiquity-…`, an export's id column is `openantiquity_id`, the cookies are `openantiquity_session`, `openantiquity_oauth` and `openantiquity_email_link`, and requests that change data carry `X-OpenAntiquity-Client`.
- `GET /sources/refresh-state` reports how the nightly source refresh is going: whether last night's finished, and whether each source it covers is current, failed, overdue or never loaded. It gives the kind of error a failed run ended with and never the message (Decision 0044).
- The issue agent's look run: when a maintainer adds the label `agent:look` to an issue, `.github/workflows/agent-look.yml` checks they may write, has Claude Sonnet 5.5 read the issue and the code with nothing but file reading, and posts its answer in one comment under a notice that an AI wrote it. `infra/agent_issue.py` gives the agent the issue as GitHub renders it for a reader, framed as a report from outside, with comments made after the label left out. The agent runs in a restricted session that can only read, search and list files in the checkout, and the Claude token is named in that one job. Its answer is checked there for anything shaped like a credential before it leaves. When it is posted, `@` before a name gets a zero-width space so it mentions nobody, character references are spelt out, and references and addresses into other repositories are broken. Its first runs on GitHub were on 2026-12-10, on test issues. `docs/architecture/issue-agent.md` describes it, and `infra/README.md`, "The issue agent", says how to start and stop a run and how to end the token.
- The issue agent's lockdown check. `check` now refuses the answer of a session whose first message shows a tool other than Read, Grep, Glob and the schema's, an MCP server, or a permission mode other than `default`, and the run shows red. `.github/workflows/agent-lockdown-check.yml`, run by hand, plants canaries outside the checkout, in `.git/config` and behind links, has the agent try to read them as the look run starts it, and judges from the session's own messages whether anything came back. `infra/README.md`, "Checking the lockdown", says when to run it and how to read it.
- Issue forms for a bug and an idea under `.github/ISSUE_TEMPLATE/`. Blank issues stay open for "Report a problem".
- A scheduled workflow, "Refresh check", reads that report every morning and keeps one GitHub issue open, labelled `refresh-failed`, while the refresh didn't run or didn't finish or a source is behind. It closes the issue when nothing is.

### Security

- A preview of a pull request that someone other than a maintainer opened from a branch under `claude/` is made only at a commit a maintainer approved. The `preview` label deploys the head when the last review a maintainer sent is an approval that names it, so a push after the approval gets no preview until a maintainer approves again. A collaborator can push to such a branch at any moment, and before this the label deployed whatever the head was when it was read. The project's machine account became a collaborator on 2026-12-14, and the rule was seen on GitHub that day. Decision 0046 records the choice and what it leaves open. An approval sent from a page loaded before a push names the newer commit. And a pull request a maintainer opened from such a branch, as each of the AI agent's is today, still deploys on the label alone.
- Only a maintainer starts the AI agent, a test copy of a change, or a deploy, and a maintainer is someone with the admin role: on this repository, its owner. Write access alone, which a collaborator has, starts none of them: not by a label, a push, or a run started by hand or run again. Until now write access was enough for the agent and the test copies, and anyone with it could start a deploy of `main`. Nobody but the owner had it. A run made before this change can still be run again by anyone with write access, for 30 days.
- Pull-request previews run from `main`. `.github/workflows/preview.yml` runs on `pull_request_target`, runs only `main`'s scripts, and splits the work into four jobs, so that the one that sees the pull request's code holds one slot's token and the ones that hold all eleven never see it. The pull request's head is checked out as files that Fly builds and the runner never runs, and no line of the build's log can act as a command to the runner. A preview deploys on its own only for a branch outside `claude/` whose author and pusher are maintainers, and otherwise when a maintainer adds the `preview` label. Before, the workflow ran the pull request's own copy of the previews script with all eleven tokens.
- Preview builds and the live site's builds ask Fly for a build cache of each app's own: each deploy passes `--depot=true --builder-pool=false --depot-scope=app`, because flyctl ignores the scope unless the other two are set.
- No line of a build's log, a file's name from a pull request or another program's error can act as a command to GitHub's runner: the previews' scripts print each such line behind a prefix, with `##[` broken up.
- The organisation named on a piece of evidence goes through the same check as its title and note: a position written in it is hidden from anyone who sees only a protected finding's square. Before, it was sent as typed.
- Every page and answer is sent with a Content-Security-Policy, and no other site may show OpenAntiquity in a frame.
- A request body over 1 MB is refused before it is read, except a photo, which may be 15 MB.
- The API's interactive docs and its schema aren't served in production.
- Production refuses a secret key shorter than 32 characters and cookies that aren't Secure.
- The session cookie is `__Host-openantiquity_session`, which another site on a neighbouring address can't set.
- A session ends after 90 days without use and a year after sign-in, and `POST /auth/logout-everywhere` ends all of yours at once.
- Expired sessions, and sign-in links a day after they are spent or expire, are deleted by `fieldclub-jobs purge-sign-ins`, and by every hourly `fieldclub-jobs due` run on Fly.
- An emailed sign-in link opened in another browser signs in only when you type the address it was sent to, and a stranger asking for links to your address can no longer use up your allowance or spend the link you're about to click.
- Handles and display names that pass for OpenAntiquity, its staff or a former member, in look-alike letters or with hyphens, are refused, and a handle someone gives up is held back from others for a year.
- A mention's or an evidence item's link on a protected finding reaches only people who see the finding exactly, and a map link to the spot is refused on such a finding.
- Saved map views and height profiles near a protected finding are held back, and the area is coarsened, in investigations, for people who see the finding only as its square.
- Outlines and areas have at most 2,000 points.
- Map tiles are limited to 2,400 a minute from one address, and one address may hold at most eight live update streams, six on each machine on Fly.
- A shape with an empty or malformed part, such as a polygon with an empty hole, is refused before the geometry library sees it. One request with such an outline used to end the whole API process (a fault in GEOS, reported as [libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604)). A publisher's polygon with an empty hole is stored without it.
- A second look and a vote count at the weight of the role their giver had when they gave it, and keep counting through a ban.
- A page whose server names an odd character set is read as UTF-8, and a page that breaks the reader no longer causes an error.
- Record addresses from publishers are kept only when they are web addresses, and record names and summaries are cut to length.

### Removed

- `docs/ARCHITECTURE.md`, the build contract for the first version. The area docs replace it. Its last version is in the repository's history.
- `avatar_url` from every person in the API, and from `PATCH /auth/me`.
- `findings_reassessed` from the moderators' ban and unban answers.
- `confirm` from `POST /auth/email/verify`, which takes the typed `email` instead.
