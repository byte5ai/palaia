# palaia v3 — changelog

This is the v3 track's changelog (the `v2-maintenance` line keeps its own
history at the repo root). Versions follow `v3/VERSION`.

Curated from the merged-PR record — every PR merged into the v3 line before a
version's tag — grouped by what a user actually gets, not by internal SPEC
number, and hand-written in plain language. Internal-only PRs (scaffolding,
ADRs, phase-gate records, SPEC index docs, CI and release plumbing) are left
out on purpose; they moved the project forward but nothing in them is a
capability a user would notice.

## 3.1.0-rc10 — 2026-12-30

- **Signing in works at the first try** after palaia signed you out on its own, also
  when the sign-in page was open for days or in several tabs. Signing in over http and
  over https at the same name no longer get in each other's way, and wrong passwords
  typed elsewhere do not lock you out of a browser you signed in with before.
- **palaia is better protected.** Without sign-in, the dashboard answers only at an IP
  address, a name in your own network, a Tailscale name or, in current browsers, an
  https address. If you open it over plain http at a domain of your own, or with a
  script or an old browser, turn on sign-in, or list the name under
  `dashboard.trusted_hosts` in `config.yaml`. The sign-in pages, Public mode
  behind a tunnel and the add-ons' networks got stricter checks too.
- **The Browser add-on opens public internet addresses only.** From version 0.3.1 it no
  longer reaches your server, your home network or your tailnet. If it should open a
  device of yours, such as a NAS, enter it in the add-on's settings under "Private
  addresses the browser may open". Its AI apps can also read, list and bring in
  files, and are told when a website asks for a sign-in.
- **Import loses no notes:** two notes with the same title and text but other dates or
  tags both come in, and a possible duplicate is listed by name. ZIPs with the same
  name inside one ZIP keep all their files.
- **Notes written or captured at the same time** under one name are all saved. A file
  or folder palaia may not open is named, with what to do.
- **Files added outside palaia are found by search**, also while palaia is writing. A
  file palaia cannot read no longer blocks its memory, and `palaia doctor` names it.
- **Tidying up can be undone after you moved a note**, and moving a note no longer makes
  a run fail. Links in the notes lead to where their notes are now. A new time that already passed today waits for its next day.
- **Automations and agents:** a webhook that was switched off is not shown as failing,
  a second outage of an external agent is notified too, every waiting message says so
  when its agent does not run or was deleted, and a changed schedule never starts an agent at once.
- **An updated add-on is available as soon as it answers**, not up to a minute later,
  also after a change of its network route.
- **The Claude Code channel renews its sign-in by itself** when palaia refuses it early.
- **Docker Desktop:** palaia checks its ports before it stops the running version, and a
  second palaia can use its own cloud port with `PALAIA_CLOUD_PORT`.
- **Two palaias on one Linux computer** run side by side when the second gets its own
  `PALAIA_HUB_PORT`, and the guides for a tunnel name the port palaia really uses.
- **Creating the owner account always signs you in**, and works with cloud mode set by
  hand in `config.yaml`.
- **Agent rules are clearer:** the first tab shows only the rules. The preview and the
  settings are on the tab "How each app gets the rules".
- **The server log no longer holds the values of badly formed tool calls.**

## 3.1.0-rc9 — 2026-12-30

- **What palaia shows in a chat is short and reads like the rest of palaia.** Tools
  answer in plain sentences, long lists come in pages, and what your AI app remembers
  stays within a fixed amount of text. Panels appear only where there is something to
  decide or to look at.
- **Search finds more of what you mean:** the beginning of a word, German spellings such
  as "ß" and "ss", and long passages to their end. Notes that are too far off are left
  out. The search index is rebuilt once after the update.
- **The dashboard asks for your account as soon as you create it**, even if you skip
  cloud access. If an account exists but is not asked for, Settings says so.
- **Schedules follow your time zone.** Until now "every day at 7:00" meant 7:00 on the
  server, which is usually UTC. Choose the zone under Settings; until you do,
  everything stays as it was.
- **Creating an agent asks for what its job needs.** Your bots, chats and simple
  schedules are lists, recipes come in your language, and an existing agent can be
  changed. Switching an agent on no longer starts a run for a time already past.
- **A Telegram message that reaches nobody says so**, in palaia with the reason and in
  the chat. A rule belongs to the chat itself, not to its public name, and a rule or
  automation can address an AI app or a project instead of one session.
- **A failing automation or webhook says why** and notifies you once.
- **After an update palaia removes its old images** and keeps the previous version for
  going back. It warns you before the disk is full.
- **A direct import continues where it stopped** after a new access key or sign-in.
  Moved notes and renamed notebooks do not come in twice, and a Notion export in
  several ZIPs comes in as one. Tags with spaces stay one tag.
- **A moved note keeps its history**, and links to it in other notes follow. Two notes
  whose titles give the same file name can both be saved.
- **Nothing you entered is lost by accident:** dialogs ask before Escape or a click
  beside them discards it, and saving one part of a credential keeps the others.
- **palaia says when something did not load** in Notifications, tool sets, Telegram and
  on the Overview, and lets you try again.
- **The Claude Desktop extension and the Claude Code channel open one sign-in window**
  at a time.
- **`palaia backup` works while palaia is stopped.**
- **Hubs on 3.0.x can load the official add-on catalog again.**
- **Browser 0.2.1** gives your AI app the content of a page again when it opens one or
  clicks. **Phone 0.0.1-beta.7** greets ChatGPT in the test call instead of playing a
  tone, so ChatGPT has something to answer.

## 3.1.0-rc8 — 2026-12-30

- **Every field with an input restriction works the same way.** A name turns into its
  saved form while you type it: "My Bot" becomes `my-bot`. Numbers, addresses and
  passwords say what is wrong when you leave the field, and a text that is too long
  says by how much instead of being cut or refused on saving.
- **A Telegram rule is chosen, not typed.** The form lists the chats that wrote to the
  bot, your palaia agents, the open Claude Code sessions and the AI apps. One sentence
  says what the chosen recipient does with the messages, and what is rarely needed is
  under Advanced.
- **A Telegram rule for all AI apps reaches them.** Before, it was saved but delivered
  only with the message type "broadcast".
- **Add-ons › Installed** has no heading above the add-ons when nothing else is listed.

## 3.1.0-rc7 — 2026-12-29

- **palaia watches the memory of the server and of every add-on.** The Overview shows
  how much is free, Add-ons › Installed what each add-on uses of its limit. palaia
  notifies you when the server or an add-on is almost out of memory, and when the
  server ended a part of an add-on for that reason.
- **An add-on can ask for more memory than 1 GB.** The dialog before an install says
  how much, and warns when the server has less than that free.
- **Phone (Beta) gets 2 GB**, so ChatGPT loads in it. Its page says step by step what to
  do in ChatGPT, right above the window. **Restart ChatGPT** helps when the window
  stays empty or hangs, and you stay signed in.
- **Tidying up gets through a memory.** A run looks at up to 200 groups of notes instead
  of stopping after 50, files imported notes more readily, and looks once more at what
  it left alone before.
- **The journal under Memories › Tidying up says what came of a run**, in your language:
  how far it is, what palaia suggested or changed, what it left as it was and why,
  and how much follows the next time.

## 3.1.0-rc6 — 2026-12-29

- **Imported notes keep their titles exactly as they were**, with every version and
  date. palaia no longer rewords a title, and such a note can be edited later.
- **Memories › Browse is made for large memories.** Folders are a tree with the
  number of notes in each, and beside it the notes of a folder are a table you can
  sort and narrow by type and tag. The browser's back button leads from a note
  to its place in the list.
- **Notes can be deleted and moved in the dashboard**, one at a time or many at
  once. The search index follows every change.
- **A memory can be emptied in one step:** its notes, their history and the search
  index are deleted and the memory is created anew. Its name, description and
  connected AI apps stay.
- **The list of notes and the links of a note open quickly** in a memory with over
  a thousand notes, also while palaia is still indexing.
- **Installed add-ons are a table**, with the state, version and buttons of each
  under one another.
- **The chosen option of a choice bar is plainly marked**, and texts in the
  dashboard are plain sentences.

## 3.1.0-rc5 — 2026-12-29

- **Importing is a sequence of pages, one step each:** choose the tool, connect or
  bring the export, watch it read, check the preview, done. A tool's page shows
  only what that tool needs. For a chat app you copy a question, ask it there and
  paste the answer.
- **The preview shows the folders your notes go into**, and you can still choose
  another memory without reading everything again.
- **An import you began is not lost.** The import page lists it, its notification
  leads to it, and one left untouched for 14 days is cancelled. Closing a memory
  cancels its open imports.
- **Import is in the quick search and in an empty memory**, and after a direct
  import palaia asks whether to keep the connection.
- **Imported notes keep their titles and folders.** A date in a title is written
  out ("Standup 8 December 2026") instead of the note being called "Imported …
  entry"; a version is left out. Folders named after a date or version stay. The
  original title stays with the note, and a search finds it.
- **The import no longer refuses notes** because it took digits of an address it
  had made itself for a date or version.
- **A note whose header cannot be read comes in with its text** from Obsidian,
  Joplin and other note apps, instead of being left out.
- **An error of the service no longer passes for a missing note.** palaia tries
  again; a note that keeps failing is listed and does not stop the others.
- **An AI app can cancel an import it began**, and messages and notifications
  about an import are in the language of your dashboard.

## 3.1.0-rc4 — 2026-12-29

- **The direct import reads basic-memory behind another server.** Where a server
  in front passes answers on in its own wrapping, every try ended with "could
  not read its list of projects completely".
- **Signing in takes one click.** "Connect" on the import page and "Sign in" at an
  add-on open the service's page in a new tab right away; the tab closes itself
  afterwards, and the import reads on without another click. Choosing the access
  and using your own client moved under "Advanced".
- **The sign-in dialog no longer waits for nothing or starts over by mistake.** It
  says so when you declined or the time ran out, sees a sign-in completed from
  another open dashboard, and names the reason when pasting the address is
  refused, too.
- **More services accept palaia:** if a service refuses the return address, palaia
  tries the next one whatever error it answers with. A client you registered
  yourself can use the pasted address, and the dialog shows the return address
  the service must know.
- **Why a direct import failed** is said in the language of your dashboard.
- **An open dashboard follows an update of palaia:** it says that a new version is
  there and loads it when you go to the next page.
- **palaia's icon is available at its public address**, for AI apps that show the
  icon of a connector's address.

## 3.1.0-rc3 — 2026-12-29

- **Signing in to an outside service finishes by itself.** Where palaia can be
  reached from the internet (Cloud and Public mode), or the dashboard is open
  over HTTPS, also inside a private network, there is no address to copy
  any more: allow access on the service's page and palaia carries on. This
  covers add-ons you sign in to and importing directly from basic-memory.
- **Where pasting stays, the dialog says it in one sentence.** It is needed only
  when neither applies, or when a service refuses palaia's return address.
- **An unfinished new sign-in no longer endangers the current one:** palaia keeps
  renewing it as before until the new one is complete.
- **Phone (Beta) 0.0.1-beta.4** in the catalog, for 3.1.0-rc2 and later: health
  checks no longer use up the sign-in attempts of its display.

## 3.1.0-rc2 — 2026-12-28

- **Installing an add-on asks only what matters.** Under Browse, an opened
  add-on says where it runs and what it needs, next to the install button.
  Optional settings are changed afterwards with the gear button under
  Installed, and tool sets under Settings; a new add-on starts in the standard
  tool set.
- **"Reviewed by palaia" is gone.** palaia's own add-ons are always reviewed;
  only what is not, a tool you added or one from another list, is marked.
- **On a phone**, the mark and buttons of a tool you added no longer cover its
  name.
- **X 0.1.1 reads profiles again.** The X add-on asks for your app's bearer
  token when you install it, because it does not run without it.
- **An update that needs a missing setting says so first.** If a new version of
  an add-on requires a setting you have left empty, palaia names it and waits,
  instead of starting a version that stops again.
- **A remote add-on that takes one of several keys** asks for them when you
  install it.
- **Connect directly: cancel while palaia reads.** What it read so far and the
  access key are removed. A restart also removes import keys no longer needed.
- **Connect directly misses nothing** when entries are deleted in Hindsight,
  Honcho, Mem0 or MemPalace while palaia reads: it reads the list again until
  nothing new turns up. A service that keeps sending the same page now ends
  with a message.
- **Large Roam graphs come in whole**, read directly or from an export file of
  up to 4 GB; the limit was 16 MB. Large OpenViking packages no longer slow
  palaia down, and a damaged one is explained with a way to import it.
- **Notes with the same address in two basic-memory projects** are both
  imported; the second was left out before.
- **Connect directly leaves no unused connection behind** when an address
  belongs to another kind of server or offers no sign-in, and names the new
  address when a service has moved. Connections and keys you already had are
  never touched.
- **Access keys and sign-in tokens with stray spaces or line breaks** no longer
  appear in error messages or the log; palaia says which setting to fix.
- **Phone (Beta) has its own controls in the dashboard**: audio check,
  sign-in, Voice and a test call with measured levels, time left and a stop
  button. ChatGPT opens only when you need it, and hiding it does not interrupt
  a test. This needs Phone 0.0.1-beta.3, which the catalog now offers; older
  versions keep showing their own screen. If a step hangs for a minute, the
  page offers to connect again.
- **Advice on signing in to websites** now appears only for the managed
  browser, not for every add-on with a screen.

## 3.1.0-rc1 — 2026-12-27

- **Import from basic-memory without an export file** (#1301). Under
  Memories › Import, palaia connects to a running basic-memory, signs in
  where it asks for that, reads every note itself and shows the usual
  preview. It only reads there, and imports nothing when it could not read
  everything. The export file stays as the second way.
- **The same for further sources** (#1301): MemPalace's facts over its MCP
  server, and Hindsight, Honcho, Mem0's hosted service, OpenViking, Roam,
  Supermemory and Zep with an access key. The key is kept encrypted while
  palaia reads and removed afterwards.
- **Phone (Beta) is among palaia's add-ons** (#1302): a voice chat in the
  browser with a phone on your own server. It cannot call phone numbers.
- **A tool's access key pasted with a space or line break around it works**,
  and one no request can carry is named as such. Before, the error could show
  the key in the dashboard and the log.

## 3.0.1 — 2026-12-27

- **The model choice shows that palaia is still looking.** While the server is
  searched for AI tools, or a found one is still being checked, its place in
  the list says so with a spinner; before, it looked as if there were none.
- **AI apps shows every app that signed in.** Claude, ChatGPT, Grok, the Claude
  Desktop extension and other apps signed in with your palaia account now count
  as connected, with their last request, and can be signed out in their panel;
  before, only Claude Code and ChatGPT desktop did. In German, the button that
  takes back the permission to manage palaia says "Entziehen", not "Trennen".

## 3.0.0 — 2026-12-27

The first final release of palaia v3. Since rc24, every known bug is fixed
and the whole documentation was checked and corrected.

- **Automations on "A note is captured" start** (#1284), and a memory
  created in the running dashboard reports what happens in it at once.
  Notifications about a problem always carry its text (`detail` in the event;
  `message`, the name release candidates used, still works), the recipe for
  the last AI app also works for apps that sign in through the browser, and a
  run whose condition did not match says so (#1287).
- **Rules do not run in circles** (#1296). A note an automation or a palaia
  agent saves no longer starts the sorting of new notes at once, which could
  start the automation again, and an automation never starts the agent whose
  own run caused the event.
- **Importing again from palaia v2 or basic-memory** recognises a retitled
  note and names one whose text changed (#1285).
- **A tool you added can be removed in the dashboard** while it is offered
  (#1286).
- **After a restore on a new server, container add-ons start again** in the
  version you approved (#1293), also when their download takes minutes: the
  other add-ons, the network route and the page do not wait for it (#1296).
- **The dashboard shows when an agent keeps failing** (#1288).
- **On Umbrel, CasaOS, Runtipi and TrueNAS, the access mode chosen in the
  dashboard stays** (#1291). One chosen earlier, which was ignored until now,
  takes effect with the update; if it does not work with the other settings,
  palaia starts as Private and says so.
- **The self-test of the public address checks the credential gateway**
  (#1292), and Settings shows its result in your language.
- **Edit, delete, copy and dismiss are icons across the dashboard** (#1297);
  their names show as tooltips. On a phone, the buttons of a Telegram bot no
  longer squeeze its text.
- **Texts that did not match the behaviour** are corrected (#1289).
- **Documentation:** every page checked against the code, with pictures of
  the dashboard in all five languages (#1290).
- **The `stable` channel exists.** The install commands, the compose file and
  the store packages use it.

## 3.0.0-rc24 — 2026-12-25 (release candidate)

The add-on page is rebuilt, removing an add-on keeps its data, Finance can
read German bank accounts as a beta, and every open finding of the rc23
review is fixed. Still a pre-release — the `:beta` channel.

### Add-ons

- **Removing an add-on keeps its data** (#1275). Its tools and the keys
  you entered for it go; what it saved on your server (for Finance, your
  portfolio and watchlists) stays and is back when you install it again.
  You can delete it with the add-on, or later under "Kept data". Only the
  same add-on from the same source gets it back: if another one would use
  it, the install stops, says which data to delete and keeps what you typed.
- **After restoring a backup, an add-on never gets data another one left on
  the server** in the meantime, and palaia does not delete such data
  unasked. It is listed under "Kept data".
- **An update is offered only for the same add-on from the same source.**
  Another one that uses the same ID by now does not get its data and keys.
- **"Reviewed by palaia" now marks only palaia's own add-ons.** An add-on
  from another list says where it comes from, and one you added says so.
  The mark always belongs to the version you confirm; if who stands behind
  an add-on changed, palaia shows it again first.
- **The add-on page no longer claims more than is true.** After an install
  it says whether the add-on runs and whether an AI app can use it yet; a
  sign-in says whether it went through; a status that could not be
  refreshed says so.
- **Installing is quicker.** Every add-on has its Install button on its
  card; only the settings it cannot do without are asked, the rest waits
  under "More settings".
- **Add-ons speak your language.** palaia's own add-ons show their
  names, descriptions and settings in the dashboard's language, and the
  search finds them in it.
- **Add a tool by its address** right on the add-on page.
- **Calmer cards.** Technical details (exact version, addresses) fold
  away, the catalog line shows only when something is wrong, and Settings,
  Remove and Close are icons.
- **An update that fails keeps its dialog open** with the reason, ready
  to try again, also when the new preview fails too.
- **Finance 0.2.0 in the catalog, with read-only access to German
  banks as a beta** (#1276, #1282). Your AI apps can read balances,
  bookings and depots, never transfer money or trade. It has been tested with an
  invented bank only, not yet with a real one. Finance also speaks your
  language now, and you tick its market data services in a list. Every
  server with the online catalog gets it as an update, without a new
  palaia version.
- **"Check again" now also shows new versions of the add-ons you have
  installed** (#1261), without reloading the page.
- **The add-on catalog can no longer go back to an older version** (#1259)
  when two checks run at once.
- **An add-on update cut off by a restart keeps the new version's way of
  using the network route.**
- **A key you typed for a service and then unticked is no longer sent** to
  the add-on.
- **Closing the install panel stops an install that has not begun yet**, and
  a late answer no longer changes another panel.
- **AI apps that manage palaia can remove any tool you added by its
  address**, also one the page still offers.
- **palaia stops without hanging** when an add-on is removed in the same
  moment.
- **A remove or delete dialog left open can no longer delete a newer
  installation or newer data.**
- **Browse shows one add-on per ID.** A tool you added yourself whose ID a
  listed add-on now uses is at the end of the page, where you can remove it.

### Network route

- **Add-ons and script steps can no longer keep using a route you have
  changed** (#1269). Their access to the route is now bound to the route it
  was handed out for: if a change does not get through to an add-on, or
  the old route keeps running, the old way out stops working instead of
  carrying traffic on.
- **The route's status no longer claims more than is in place.** A late
  answer about the previous route no longer marks it as running, a route
  that did not come up is taken down, and an add-on counts as on its route
  only once its container really is. Script steps wait until the route is
  confirmed instead of using a half-applied one.
- **A proxy password only ever goes to its own proxy** (#1271). palaia now
  stores it with the proxy's address and user name, and the Tailscale auth
  key with its exit node. If you change one of them, the page asks for the
  new password or key, or you go on without one. Two changes saved at once,
  a save cut off by a restart or a restored backup can no longer mix them
  up; at worst palaia asks for the password again.
- **A password or key you typed is sent only with the address you typed it
  for.** If you then change the address, the user name or the exit node,
  the field is empty again.
- **An outdated page can't undo a newer network route.** If the route was
  changed elsewhere since you opened the page, palaia saves nothing and
  shows you the current settings. The same holds for saving or removing
  only the password or key.
- **palaia checks `config.yaml` after writing a route** and refuses a file
  that has the `network` section twice before it changes anything.
- **Backups hold the proxy password and the auth key only together with
  their address.** If you restore such a backup with rc23 or older, enter
  them there again.
- **For scripts that use the API:** `PUT /api/network` needs the
  `revision` it got from `GET`; so does storing or deleting the proxy
  password or the auth key through `/api/secrets`.
- **Routes per add-on survive a failed read** of the add-on list.
- **The network page shows each part's status without scrolling sideways.**
- **An add-on palaia cannot move onto the route is stopped** instead of
  being left on its direct way out, and starts again once the route works.
- **A stopped browser add-on with its own route settings from rc22 stays
  stopped** when palaia moves those settings.
- **You can go back to rc23 without restoring a backup first** (#1271),
  with the route's address and password in place. If you change the
  password or the auth key there and update again, palaia asks for it once
  more.
- **The network page now keeps a secret that an agent target uses
  owner-only**, as the secrets page already did.
- **An add-on started outside palaia no longer gets a direct way out**
  (#1259) while its route is a proxy or Tailscale. palaia puts it on its
  route within a minute. An add-on installed before rc16 has no internet
  access on such a route until you update it.
- **A route chosen for every part of palaia separately now works** when the
  server-wide choice is another one.
- **A proxy address with port 0 is refused** when you save it.
- **Docker no longer calls a working route gateway unhealthy**, the
  Tailscale status no longer fails when its answer arrives in pieces, and
  Grok no longer shows the sign-in of a route it does not use any more.
- **Add-ons stay on their route even when the catalog cannot be read**, and
  a problem with one add-on no longer affects the others. palaia checks all
  of them every minute.
- **An add-on palaia stopped because of its route starts again** once the
  cause is fixed, also after a restart of palaia.

### Agent targets

- **An agent target with a malformed header name or address no longer shows
  its token in the targets list.** Anything that does not parse cleanly is
  masked.
- **A call that may have arrived is never sent a second time** (#1260)
  because a later attempt could not connect.
- **Changing a rule's target no longer gets around the new target's hourly
  limit.**
- **A target changed directly in `targets.yaml` keeps its chats' sessions**
  instead of starting a new one for every message.
- **A retry sends exactly the same request**, also when the automation was
  renamed meanwhile or the call was queued by rc22.
- **An XML body with a comment in it keeps its placeholders escaped**, so
  "Meyer & Partner" arrives as valid XML.
- **A key with a very long name can be replaced in the dashboard** (#1261).
- **When palaia cannot write down the outcome of a call**, for example
  because the disk is full, it no longer makes the call again.
- **An invalid header no longer shows its prefix** in the targets list.

### Automations

- **An automation palaia was carrying out when it stopped no longer acts
  twice** after the restart (#1260): no second message, notification, note
  or agent run, however long palaia was off.

### Secrets and servers

- **Tidying up an old key no longer deletes a secret an external server
  still uses** after a failed settings save.

### Messenger

- **A long messenger message to a palaia agent is no longer cut off.** A
  message with too many references is refused with what to do instead, and
  AI apps are told the limit beforehand.

### Telegram and Claude Code sessions

- **When another session takes a channel over, the last waiting messages
  are no longer left behind** (#1260), also with more than 500 open.
- **Expired messages no longer hold up new ones.**
- **A tool approval no longer goes to Telegram from a session that has just
  lost the channel.**
- **A Telegram message that Telegram delivers twice reaches the messenger
  once.**

### Install and update

- **A failed update on a Raspberry Pi is undone completely** (#1259), also
  when the disk is full, the update is stopped, or the AI tools helper does
  not come back. Before, new and old files could be left mixed, or the
  update was reported as done.
- **The setup extension recognises password prompts more exactly.** A user
  name such as `tim` or `pi` no longer makes it take a one-time-code prompt
  for a password prompt, or refuse a real one.

### Backups

- **A backup taken after a restore that was cut off uses the restored
  backup password** (#1258), no longer the one from before the restore.
- **`palaia restore` says when it may not read the backup file**, instead of
  ending with a program error.

### Tidying up memories

- **Undoing a move that was cut off by a restart is now finished** (#1258)
  instead of leaving the note at its old place with the changed text.
- **An undone change is no longer also shown as in progress.**

### Agent rules

- **Removing a rule can no longer cut your agents' briefing short**
  (#1258). If the rules it replaced would then be too long together,
  palaia says so instead.
- **Every rule changed by removing another one gets its own version** you
  can go back to.
- **A faulty report from a computer no longer blocks its later ones.**
- **A folder such as `/rootdata` is no longer taken for one in root's home
  folder**, so it no longer gets another project's rules.
- **After a save whose result could not be loaded, the page says so** and
  allows no change until it is up to date (#1261). Before, the next change
  could overwrite the text you had just saved.
- **The approval shown for a hook belongs to the command you see.** After a
  change, the page no longer shows the old command's approval.
- **A computer that has removed palaia is shown as not set up**, with the
  way to set it up again.
- **A replaced Codex key is shown at once**, also when Codex is signed in.

### palaia agents

- **An old hook entry left in a hook file you kept as your own can no
  longer start a command approved for another app or event.** After the
  update, run `palaia agents sync` once; Codex asks you to trust palaia's
  hook entries again in `/hooks`, and again after each newly approved
  version of one of your hooks.
- **Signing in to another hub while `palaia agents remove` or a session
  start is running no longer sends that hub your repository folders and
  remotes.**
- **Orders to a palaia agent survive a restart** (#1260): none starts
  twice, and none is lost when the queue is full at that moment.
- **Stopping a computer on the dashboard now drops its hook approvals**
  (#1261). When you resume it, approve your hooks there again.
- **A hook file that cannot be written is reported as an error**, in the
  program and on the dashboard, instead of as installed.
- **Rules follow your repositories more exactly.** A changed Git remote
  counts from the next sync, two projects in one repository no longer get
  each other's rules while offline, and removing palaia from one worktree
  no longer shows its files in the others' `git status`.
- **Many repositories sync again.** With about 50 or more, a large answer
  was cut off and the whole sync failed.
- **Smaller fixes:** existing hooks in a Claude settings file no longer
  count as a change of yours, approving the same hook twice no longer
  crashes, and removing palaia's block no longer joins your own lines.
- **Rules from the hub a computer used before are no longer kept** for
  offline starts after you signed it in to another one.

## 3.0.0-rc23 — 2026-12-22 (release candidate)

palaia keeps the rules for your AI agents and hands them to every session,
takes one network route for everything it runs, loads the catalog of its
official add-ons online and signed, and connects ChatGPT desktop without a
file. Plus a large batch of fixes. Still a pre-release — the `:beta` channel.

### Agent rules

- **Rules for your AI agents, kept in palaia and pushed to every session**
  (#521). On the new **Agent rules** page you write the rules your agents
  must follow: for every app or only some, for every project or one, always
  or only in a situation ("before a release: look up the checklist").
  Every change is a version you can go back to, and only you, signed in to
  the dashboard or through the admin tools with a preview, can change a
  rule. A more specific rule can replace a general one for its project or
  app. palaia checks on every change that the rules still fit what each app
  takes at the start of a session, and tells you which app and project
  would go over.
- **Each app gets its rules once, at the start of a session.** Claude Code,
  Codex, Gemini CLI and Antigravity get them through their session-start
  hook, or through their instruction file if you prefer; Claude, ChatGPT,
  Grok, LM Studio and every other connection get the general rules in the
  server's instructions, and every agent can fetch its full set with the
  `rules_briefing` tool. The page previews what each app gets.
- **AGENTS.md, CLAUDE.md and GEMINI.md, written once in palaia and kept in
  sync on your computers** (#522). The global agent text and one text per
  project go into the instruction files each app reads, inside a marked
  block that is palaia's; what you wrote yourself around it stays
  untouched. A hand edit inside the block is reported, never overwritten,
  and you decide which side wins. The same goes for hooks: palaia sets them
  up for every app that supports them, and a computer runs a new or changed
  hook only after you approved it there. Nothing changes on a computer
  before you ran `palaia agents setup` on it, and you can stop the sync per
  computer from the dashboard.

### Add-ons

- **New versions of palaia's own add-ons without a palaia update** (#409).
  Every palaia server now loads the catalog of the official add-ons
  (Browser, Finance, X) online, about once an hour while you use
  **Add-ons**, so a new add-on version shows up as an update as soon as it
  is published. palaia uses the catalog only if its signature checks out
  against the key built into palaia, every add-on in it is published by
  palaia, and it is not older than the catalog the server already has.
  Otherwise, or without internet, **Browse** says so and shows the last
  catalog loaded online or the one that came with your palaia version, with
  the reason and a **Check again** button; nothing is installed from a
  catalog palaia could not check. An AI app that manages palaia sees the
  same status (`palaia_addon_search`, `palaia_marketplace_refresh`). An
  add-on version that needs a newer palaia waits until you update palaia.
  The catalog is loaded through palaia's network route. For maintainers:
  CI signs the catalog with a key that exists only as a GitHub Actions
  secret (`v3/tools/README.md`, "official_catalog.py").

### ChatGPT desktop

- **Connect ChatGPT desktop without editing a file** (#1110, #1111). Under
  **AI apps › ChatGPT desktop / Codex** (and in the first-run setup) a
  button opens ChatGPT's settings, and the panel walks through ChatGPT's
  own **MCP servers › Add server** form with the address of the tool set
  you pick. Where palaia's sign-in runs on an HTTPS address, private or
  public, ChatGPT signs in with your palaia account in the browser: one
  pasted address, no key. Otherwise you create an access key and paste
  its complete Authorization value into the form; it is shown only there,
  never in the test message. The panel says *Connected* only after
  ChatGPT made a request to that tool set since signing in, not when the
  browser sign-in finished, and a key or sign-in of another tool set never
  counts. Sign out, Connect again, Replace access key and Revoke access
  work per tool set, and the test message has a read-only variant. The
  settings file and the Codex command line stay available as tabs. The
  ChatGPT pages and troubleshooting in all five languages describe the
  same steps; ChatGPT on the web still needs a Business, Enterprise or Edu
  workspace to save notes (OpenAI help center, checked 2026-12-21).

### Network route

- **Choose how palaia and everything it runs reach the internet** (#1242).
  Under **Settings › Network route** you pick one route for the whole
  server: this server's own connection (as before), a proxy (HTTP or
  SOCKS5, with user name and password if it wants one) or an exit node of
  your Tailscale network. Each part can take another one: palaia itself,
  each add-on, and each AI tool on the server with its sign-in and
  installer. Use it for a company network that only lets traffic out
  through a proxy, for services that refuse requests from data centres, or
  to leave from a fixed, known address. Addresses in your own networks and
  your Tailscale network always stay direct. The proxy password and the
  Tailscale auth key are kept in palaia's secret store. For every part the
  page shows whether its route works, which address it leaves through, and
  when a part ignores the route; nothing set to a proxy or an exit node
  falls back to the server's own connection. On a Linux kernel 6.7 or newer,
  the AI tools can only connect through their route. Your AI app reads and
  changes the route with the settings tools. The browser add-on's own route
  setting moves here, with the route you had set; its stored password and
  auth key are deleted only once their copy is stored, so an interrupted
  start never loses them. **Settings › AI tools** shows for each tool
  whether it is held to its route, and why a tool whose route does not work
  is not started. On this server's own connection palaia keeps using a
  proxy set in its own environment (`HTTPS_PROXY`), as before.

### palaia agents

- A messenger message without a body reaches the agent whole: its subject
  now travels with the message text instead of in the input's label, which
  was cut at 120 characters, so a question at the end of a long subject got
  lost (#1148).
- A script step stopped too late can no longer stop the agent's next run:
  each step container carries its run, and a run's stop reaches only that
  run's containers. Before, a stop that arrived after its timeout stopped
  whatever step of the agent was running then (#1149).
- A message to an agent's messenger handle is no longer lost when palaia
  cannot acknowledge another message of the same batch: messages are
  acknowledged one by one once the run is in the journal, the run keeps
  every message it took, and one that could not be acknowledged waits in
  the inbox for the next run (#1145).
- Messenger messages too many or too long for one run are no longer lost:
  a run takes the oldest that fit, and the rest stay in the inbox for the
  next run, which starts right after it. Before, a run acknowledged them all
  and left the oldest out, which since #1148 already happened with four
  messages of 4,000 characters.
- A messenger message that arrived after an agent had used up its runs for
  the day is answered once the agent may run again; before, it waited until
  a new message, a restart or switching the agent off and on, and could
  expire meanwhile (#1147).
- A new agent created under a deleted agent's name no longer reads the
  messages written to its predecessor: deleting an agent expires the
  messages still waiting in its messenger inbox, and a new agent starts with
  an empty one (#1146).
- Switching Settings › Model from one API provider to another keeps the
  first provider's stored key bound to the endpoint it was set up for (kept
  as `model.key_endpoints` in `config.yaml`). Before, that binding fell back
  to the provider's default address, so an agent on the key's own endpoint
  stopped running, and one on the default address could use the key there
  (#1194).

### Automations

- An automation no longer fires a Claude routine twice when palaia stops
  during the call. Every attempt is marked in the outbox before it is sent;
  after a restart, an interrupted call to a target that recognises a retry
  is sent again, while one to a Claude routine or a Managed Agent shows as
  **Unclear** in the automation's log and is not sent again (#1153).
- An automation's order to a palaia agent that is waiting behind a running
  run is no longer lost when palaia restarts before it starts: the agent
  keeps the order in its journal until the run starts, and queues it again
  after a restart (#1189).

### AI tools on the server

- Codex installs again from the dashboard. The helper's service no longer
  sets `RestrictSUIDSGID=`, which makes systemd refuse `openat2()`; tar
  builds that open archive members that way failed on every file with
  "Cannot open: Function not implemented" (#1235).
- On the Raspberry Pi, an update from the dashboard brings the AI tools
  helper and its systemd units to the new version too, and takes them back
  with the rest if the update is rolled back. Until now a Pi kept the helper
  of the image it was flashed with, so fixes to it (such as the one above)
  never reached it. The update also replaces the updater itself, with its
  settings and systemd units, by the new version's, so every later update
  runs the updater of the version installed before it. A Pi flashed with
  an older image keeps its old updater, which does neither: there every
  update, the first to this version and every later one, changes only the
  palaia container (#1237).
- On the Raspberry Pi, the AI tools' messages name the Pi's own fix: update
  palaia in Settings › Updates, or restart the Raspberry Pi, instead of
  "update palaia with its installer", which a Pi does not have; in all five
  languages, and in `palaia doctor` (#1237).

### Dashboard

- On the Raspberry Pi, the AI tools page's hint when the AI tools are not
  available names the Pi's own fix: restart the Raspberry Pi, or update
  palaia in Settings › Updates, instead of the installer, which a Pi does
  not have; installer installs keep their hint; in all five languages
  (#1237).
- The AI tools on the server say less and mean it (#1240): the pill
  carries a tool's state and the row adds only its version, plan or what
  is wrong; the sign-in hint shows when the sign-in starts. A running
  check pulses and says it takes up to 5 minutes; a check that ended
  without a result says so, with *Check again* on the row, instead of
  showing "Checking" for good. The model choice offers only tools that
  are ready, *Continue* says what is missing instead of staying greyed
  out, and "When to tidy up" no longer shows as skipped before a model
  was chosen.
- The sign-in hint of an AI tool on the server (Claude Code, Codex,
  Antigravity, Grok Build) is in the dashboard's language; it came in
  English in every language (#1238).
- The step bar of a running update is one continuous bar: the finished
  steps are filled and the current step's part pulses, instead of three
  separate pieces with a block sweeping through one of them (#1231).
- The Overview's AI apps card says "Connected" once for apps that sign in
  with your palaia account, on their row; the card header no longer repeats
  it (#1233).
- One word per concept: the hub's English messages say "tool set" where they
  said "profile" (the config key `profile` stays), and the Memories tab is
  "Tidying up" like its page, in every language (it was "Consolidation"
  and the like in English, Spanish, French and Italian) (#1152).
- Dismissing two Overview notices quickly no longer brings the second back
  for a moment, and a dismissal of the AI tools move this browser kept from
  before is carried over even when the hub holds one of an earlier move
  (#1210).
- An add-on that stops right after starting, such as the browser with the
  proxy route but no proxy, says why: the error quotes its last lines
  instead of only the exit code (#1210).
- Add-ons: the update dialog says "Your settings stay as they are" only
  when no setting is deleted or stored differently, and says that a new
  setting without a default stays empty. On Browse, an add-on you just
  installed keeps its place in the list; **Manage**, and an "Install and
  connect" link for an add-on installed already, open that add-on under
  Installed (#1224).
- Set up tidying: a saved model moves on to the next step even when the
  setup status does not answer right after; an API key saved at its monthly
  limit says so instead of "palaia tidies up now"; times are named as the
  palaia server's. The Overview decides its tidying note only once the
  chosen AI tool's check has a verdict, and asks again while it runs.
  Choosing a model forgets an earlier "Don't tidy up", so a later return to
  no model asks again (#1225).

### Documentation

- The German "Connect your AI" pages end their time line with one period
  instead of two ("… · 1 Min."); the page generator no longer adds its own
  period after a value that already ends with one (#1151).
- The docs page "Profiles & access" is now "Tool sets & access" in every
  language (same address), and the pages that link to it, the developer
  guide and the Claude Desktop bundle's settings say "tool set" too. The
  CLI's help and output, and the hub's log and config messages, call it a
  tool set and name the `profile` / `gateway.profiles` key only as where
  it lives in config.yaml (#1152).

### Memories

- With a relative `PALAIA_HOME` (for example `./data`), creating a memory
  with the default folder works again; it was refused as "not an absolute
  path". The hub home is made absolute before any path is built from it
  (#1178).
- A memory whose creation fails at the very last step (for example on a
  full disk) is taken back completely: it is no longer left mounted, its
  name is free for another try right away, and if a part cannot be taken
  back the next start of palaia finishes it (#1170).
- A note someone edits while consolidation (or the curator) moves or
  archives it keeps that edit: the move is refused for a note that changed
  since it was checked, instead of moving the edited text and letting a
  later undo write the older text back (#1175).
- Consolidation applies and undoes a group of changes as a whole, also
  across a restart: the group is closed in one step, an undo is recorded
  before its first write and finished at the next start if palaia stops in
  between, and an undo that stopped half way can simply be run again
  (#1176).
- Undoing a consolidation run recorded by rc18 never changes a newer memory
  of the same name: such a run is undone only in the memory whose history
  holds its commits (#1179).

### Backups

- A `palaia backup` run as `root` no longer stops the hub's own backups
  without a password, or setting the first backup password: it left a lock
  file the hub's account could not open. The lock is now on the hub folder
  itself and leaves no file behind (#1183).
- A backup and a restore of the same palaia folder no longer run at once: a
  backup started during a restore stops with a message, and one taken after
  a restore was cut off finishes that restore first. Before, such a backup
  held the restore's half-moved files, and restoring it later could leave
  memories outside their place, or lose files if that restore was cut off
  too (#1171).
- Upgrading palaia while a restore of the earlier version runs no longer
  lets the new version take that running restore for a cut-off one: the
  start and backups stop with a message until it has ended (#1200).

### Agent targets

- A web service target's header is checked completely when it is saved: a
  header name with a trailing line break is refused (it also slipped past
  the rule that credential headers take their value from a secret), and so
  is a control character in a header's value or prefix or in the content
  type, which before was only refused when a call was sent (#1161).
- A web service target's plain address can no longer carry a user name,
  password or token (`https://user:pass@host/…`, `?token=…`): it was stored
  in plain `targets.yaml` and shown in the target list. Such an address
  belongs in the secret store as the address secret (#1157).
- A target can no longer be named `kinds`: `GET /api/targets/kinds`
  answered with the list of target kinds, so such a target could not be
  read by name. A name with a trailing line break is refused too (#1163).
- A placeholder inside an XML body's CDATA section gets the text as it is:
  the receiver got `Meyer &amp; Partner` instead of `Meyer & Partner`. A
  `]]>` in the text still cannot end the section early (#1199).
- A target change whose write to `targets.yaml` fails no longer applies in
  the running hub: the new address, the switch or the deletion took effect
  until the next restart although the API reported the error (#1162).
- One invalid target in `targets.yaml` (valid on an earlier build, or edited
  by hand) no longer stops the whole hub from starting. It loads switched
  off, the dashboard says what is wrong with it, it is never called (not
  even by a test) and cannot be switched on until it is edited and saved
  again. A record that palaia cannot read at all is kept in the file as it
  is and named in the log (#1196).
- A target's answer is no longer read into memory whole: palaia reads at
  most 256 KiB of it (none for a web service, whose status is enough), and
  a whole call takes at most twice its timeout, so a target that keeps
  sending slowly cannot hold the automations' delivery worker (#1159).
- A retry of a target call sends the same body under the same
  `Idempotency-Key`. The marker in the label around the forwarded content
  was drawn anew for every attempt, so a receiver that checks a repeated key
  against its body refused the retry; it is now drawn once per call and
  kept for its retries, in the automation's outbox and for a Telegram
  rule's retries (#1164).
- An automation's retry of a target call waits as long as the service asked
  (`Retry-After`, at most an hour). On a "too many requests" answer it used
  only its own backoff of seconds and could use up all five attempts before
  the service's wait was over (#1165).
- A Claude Managed Agents target keeps its chats' sessions when only its
  label or hourly limit is edited; before, every edit started a new session
  for every chat. Pointing it at another agent, version, environment or API
  key still starts new sessions, and a session that was being created for
  the old agent while the target changed is no longer kept, so the chat
  cannot go on talking to the old agent (#1154).
- A Telegram rule that hands messages to an agent target reports a message
  as not delivered, with the reason, when the target is switched off or its
  hourly limit (or the rule's) is used up. These are checked before the
  rule answers; before, the webhook answer, the dashboard's recent list and
  `telegram.message.handled` said "delivered" and only the background call
  found out (#1155).
- A Telegram message whose call to an agent target certainly did not get
  through (no connection) and whose retries a hub restart cut off is
  delivered when Telegram hands the update over again; it was dropped as a
  duplicate. The redelivery uses the same retry key and hourly slot, and an
  update whose call may have arrived is still handed over only once (#1198).
- When the admin tools refuse to create or change an agent target, the
  admin journal and the `admin.action` event keep only the target's name and
  kind. A token pasted by mistake into a field that is not a secret (a
  routine id, say) was refused but still written there (#1188).
- Editing a web service target with a plain header no longer asks for a
  secret for it when saving, and a new secret header gets a secret name no
  other header of the target uses: after removing a header and adding one,
  two headers could share one secret (#1160).
- Changing a target's key in the dashboard no longer overwrites the key
  the target uses before the hub has accepted the change. The new key is
  stored as a new version and the target switches to it together with the
  rest of the change; before, a refused change left the old address active
  with the new key, a call running meanwhile could send the new key to the
  old address, and creating a target under a taken name overwrote that
  target's key (#1158).

### Add-ons

- At the start, palaia no longer connects a container add-on at its recorded
  address before it knows where the add-on runs now. A container that does
  not run stays disconnected and is checked again until it runs, and when
  the list of installed add-ons cannot be read, every server that can be a
  container add-on stays disconnected: Docker may have given the old address
  to another container, which would have been asked for tools (#1172).
- A remote add-on's settings change that was cut off while being undone no
  longer sends the add-on's previous headers and key to another server: if
  the server under its name connects to another address by the next start,
  palaia leaves that server's settings alone and says so (#1173).
- Undoing an add-on's settings change no longer deletes a stored key that a
  server is still set up with: before palaia deletes a key, it checks every
  server and add-on, the add-on's own server included, in what runs and in
  the saved configuration (#1174).
- One container add-on the supervisor keeps refusing (a foreign container
  of the same name, for example) no longer keeps the others disconnected at
  the start: each add-on is checked on its own, and only the refused one
  stays disconnected and is tried again (#1195).
- The add-on list no longer waits up to 30 seconds while a container add-on
  is being updated: the supervisor reads the add-on's health output without
  waiting for the update, and palaia waits at most 3 seconds for it (#1207).
- An add-on's route line no longer disappears for good after one failed
  health check or a restart: palaia reads the route from the last check that
  passed, and the Add-ons page keeps following it until it shows up again
  (#1208).
- palaia's own add-on tools for your AI (`palaia_addons_list`, install,
  update, settings) no longer pass on the route text an add-on writes in its
  container: your AI reads those results as palaia's own words, so an
  add-on could have used that text to slip in instructions (#1209).
- The add-on update dialog says when the new version comes from another
  source than before, and shows the exact image right away when the source
  changed, when the version alone does not show what changed, or when palaia
  has not reviewed the add-on (#1223).

### Security

- The dashboard's development tooling is updated for two published
  advisories: Vite 8.3.8 (and Ladle's Vite 6.4.6) for remote code execution
  through a development server exposed on the network, and semver 6.3.2 for
  a slow regular expression. Neither is in the built dashboard, and no user
  runs these tools, so palaia was not exposed (#1212).

### Install and update

- The install skill keeps the setup code to you: with your own SSH key it
  could be the first to create `~/.palaia-setup`, and under the usual umask
  the folder and the log with the setup page's address and code were
  readable by other users of your computer. Folder and log are now yours
  alone (#1177).
- `palaia update` without `--file` names `docker-compose.yml` in every
  compose call of the line it prints. Before, that line followed a
  `COMPOSE_FILE` set in the shell and could download and restart another
  compose project than the file the command had read and changed (#1180).
- The setup extension for the Claude app sends your SSH password only to a
  prompt that asks for the password. A server whose first question at login
  was a hidden one-time code got the password typed into that field; now
  the extension stops and says so (#1181).
- The setup extension no longer hangs when the lock of its list of server
  keys cannot be used (a link in its place, or a left-over lock it may not
  remove); it stops and names the file to remove (#1182).

### Telegram and Claude Code sessions

- A Telegram message waiting for a Claude Code session no longer gains the
  right to answer its tool prompts when the owner changes the chat's rule
  before the session takes it: it keeps at most the right it had when it
  arrived, and only while the chat's rule still points at that session's
  channel (#1166).
- A message from another agent no longer gets lost when a second Claude
  Code session takes the channel over right after the first session's
  answer from palaia went missing on the way: the first session gets the
  message again before it hears that it was taken over (#1167).
- Switching a tool set's messenger off now also stops a Claude Code
  session's wait that is already running from reading that session's
  messenger mail (#1193).
- With more than 500 messages from other agents open, the Claude Code
  channel no longer forgets the oldest ones and pushes them into the
  session a second time; Claude can still answer or acknowledge each of
  them. palaia hands a session at most 500 open ones at a time, and the
  rest follow as Claude handles the earlier ones (#1168).
- Each tool approval sent to Telegram carries a short code of its own. An
  answer to an earlier approval can no longer approve a newer one that
  Claude Code happened to ask under the same code (#1191).
- An answer to a tool approval from the first chat now counts even when it
  arrives while palaia is still sending the approval to further chats; it
  was dropped, and the approval stayed open after a "no" (#1197).
- A long tool approval sent to Telegram in several parts stops going out
  as soon as the right to send it is gone: when the owner changes the rule,
  another session takes the channel over, or a group named by its public
  @name gives that name up. palaia checks this before every part (#1192).
- Removing or adding a rule for one chat of a bot now needs the signed-in
  owner when a rule for every chat (or for a public @name) of that bot lets
  named people approve tool use: the change decides whether that chat falls
  under the approval rule (#1190).

## 3.0.0-rc22 — 2026-12-21 (release candidate)

palaia takes over the look of its website: the new logo everywhere, and in
the dark theme the website's background and accent colour. Still a
pre-release — the `:beta` channel.

### Look

- palaia looks like its website now: the dark theme takes the website's
  near-black background with its blue and violet glow and the cyan accent,
  and the new logo, three rings in a blue-cyan-violet gradient, replaces the
  star in the dashboard, setup, the installer page, the sign-in page, the
  docs, the browser tab and the app icon of the store packages and the
  Claude extensions. The light theme keeps its look with the same logo and
  a faint glow. Buttons keep their corners (#1228).

## 3.0.0-rc21 — 2026-12-20 (release candidate)

When palaia does not tidy up yet, the Overview leads to a new page that
walks you through the model and when to tidy up each memory, and it warns
when the chosen model stops working. A running update shows its progress,
the Overview says when add-ons have updates, and the add-on update dialog
speaks plainly. Still a pre-release — the `:beta` channel.

### Dashboard

- Add-ons › Browse marks what is already installed ("Installed", with
  "Manage" leading to it under Installed) and lists it after the add-ons not
  yet installed. The line that said "Runs on this server" now says "Installs
  on this server", so it no longer reads as if the add-on were running (#1219).
- New page "Set up tidying" for an install whose setup is done: the model
  (install and sign in to an AI tool right there, an API key, or "No
  model"), then when to tidy up each memory nobody answered for, then what
  happens now (which model files new notes, how each memory is tidied up).
  The Overview leads there while no model is chosen and nobody answered
  "Don't tidy up", and while memories palaia can write to have no answer;
  read-only memories no longer count. It warns when the chosen AI tool is
  signed out, gone or cannot run safely, or the API key reached its monthly
  limit, with "Fix". A runner set in config.yaml counts as a model.
  Memories › Consolidation without a model links there too, and choosing
  "No model" under Settings › Model counts as "Don't tidy up" (#1221).
- While an update runs, Settings › Updates shows a spinner and a bar over its
  three steps (requested, installing the new version, restarting), so it no
  longer looks stuck. The updater's own English status line is gone from that
  card; the localized line says the same (#1213).
- The Overview says when installed add-ons have an update waiting, names
  them and leads to Add-ons. Hidden once, it stays hidden for those versions
  in every browser; a newer version shows it again (#1215).

### Add-ons

- The update dialog speaks plainly: which version comes, that the add-on
  restarts briefly and keeps what it saved, and that its settings stay. Only
  settings that need you are named, by their form title; new optional ones
  just get a hint. Permissions read as words ("Needs internet access"), also
  on the install page. The exact pinned image sits under "Technical details"
  (#1217).

## 3.0.0-rc20 — 2026-12-19 (release candidate)

The browser add-on can reach websites through a proxy or an exit node of
your tailnet, and palaia shows whether that route works. A dismissed
notice on the Overview stays dismissed in every browser, and the update
banner's button says where it leads. Still a pre-release — the `:beta`
channel.

### Dashboard

- **The update banner's button says where it leads** (#1202). While an
  update runs it reads "Show progress", otherwise "Details"; it used to say
  "Open Updates", which read like starting one.
- **"Trennen" instead of "Entziehen"** in the German dashboard, for the
  button under AI apps › Manage palaia that ends an app's right to manage
  palaia.
- **A dismissed notice on the Overview stays dismissed** (#1201). "First
  note saved — setup took …" and "Sign in to your AI tools again" came back
  after every sign-in, in every other browser, because only the browser
  remembered the click. palaia now keeps it on the server, for every
  browser; a dismissal a browser already remembered is carried over once.

### Add-ons

- **The browser can reach websites through a proxy or your own internet
  connection at home** (#1204). In the Browser add-on's settings you choose
  how it reaches websites: through this server's own connection (as
  before), a proxy (SOCKS5 or HTTP, with user name and password if it wants
  one), or an exit node of your tailnet, such as a computer at home. The
  proxy password and the Tailscale auth key are kept in palaia's secret
  store. Under Add-ons, the Browser shows which way it takes and, for a
  proxy or an exit node, whether that works and why not. The add-on moves
  to version 0.2.0.

## 3.0.0-rc19 — 2026-12-17 (release candidate)

Automations and Telegram hand work to agents outside palaia: a Claude Code
routine, a Claude Managed Agent, a ChatGPT workspace agent or any web
service, with the answer back in the chat where the agent gives one. A
Telegram rule can name the people it accepts messages from, and those
people can approve a Claude Code session's tool use from Telegram.
Messages from other agents reach a Claude Code session at once, and every
palaia agent can have its own handle in palaia's messenger. palaia's docs
come in German, Spanish, French and Italian too, and `about_palaia`
answers in your app's language. The Raspberry Pi image starts palaia
again. Plus the fixes from the rc18 reviews, for restores, memory
creation, add-ons, sign-ins, memory tidy-up, palaia agents, the setup
extension and the install guide. Still a pre-release — the `:beta`
channel.

### Agent targets

- **Automations hand events to outside agents**: a Claude Code routine, a
  Claude Managed Agents session, a ChatGPT workspace agent or any web
  service (n8n, Make, Zapier, your own), set up once as a target with its
  token kept in palaia's secret store. Automations can also start a palaia
  agent or send a messenger message. Calls are limited per hour, retried
  only where a retry cannot run the agent twice, and each target has a
  test button and MCP admin tools. An automation that starts a palaia
  agent counts as done only once the agent took the order (a busy agent is
  asked again later, a switched-off one shows as failed), and another
  automation can report an automation's failed target call. (#1103)
- **Telegram rules hand messages to these agents.** Where the agent can
  answer (Claude Managed Agents), the answer comes back into the chat as a
  reply; the others learn how to answer with `telegram_reply`. An answer
  goes back only when it provably answers that chat's message, also when
  several chats share one session. A message Telegram delivers twice is
  handed on once, also after a restart, and every edit of a message is
  handed on as its own. Each rule has its own hourly limit. (#1103)
- **The dashboard sets agent targets up**: Automations has an Agent
  targets tab to add, test, switch off and delete targets, the automation
  editor offers the new actions, and a Telegram rule can name a target.
  (#1103)
- **Agent targets keep your keys in.** Adding or changing a target, or a
  secret a target uses, needs dashboard sign-in, since a target decides
  where a stored key is sent; the dashboard offers to turn sign-in on. A
  refused target, the admin journal, the hub's log and a failed call's
  message never repeat a token, a secret address or what a service wrote
  back. Telegram display names and group titles stay inside the forwarded
  content, and a form or XML body is encoded field by field, so forwarded
  text cannot add fields. (#1103)

### Telegram and Claude Code sessions

- **A Telegram rule can name the people it accepts messages from** (Only
  these people, by Telegram user id). Messages from anyone else are not
  delivered, and the recent list shows their id so you can add them.
  (#1083)
- **Approve Claude Code's tool use from Telegram.** When a rule to a
  Claude Code session names its people, the session sends its approval
  prompts to them, and their "yes" or "no" answers the prompt. (#1083)
- **Who may approve Claude Code's tool use is the owner's decision.**
  Adding, changing or removing the people on a rule to a Claude Code
  session, moving such a rule, or changing the bot it uses now needs the
  signed-in owner (or an admin key), also when anyone on the network may
  otherwise use the dashboard. A prompt goes only to people the rule still
  names, and only from the session that holds the channel; an answer counts
  once, for a prompt still open, from a chat the prompt went to and written
  after it. (#1083)
- **Messages from other agents reach a Claude Code session at once.** A
  session started with palaia-channel gets messenger messages sent to it
  the moment they arrive, and Claude answers them with the plugin's
  `answer_message` tool. A message counts as read only once Claude has
  answered it or marked it read (`acknowledge_message`), not when it
  reaches the session: Claude Code does not confirm what it receives, and
  drops it unseen where it did not register the plugin as a channel. Until
  then the sender sees it as delivered. (#1084, #1125)
- **A tool set without the messenger no longer gets messenger messages
  through the Claude Code channel**; they stay in the messenger, unread.
  (#1084)
- **A second Claude Code session no longer takes Telegram messages from
  the one that listens.** It waits and takes over when that session ends,
  or at once when you ask Claude to (`take_over_channel`). A session that
  opened the channel and quit at once no longer counts as listening, so
  messages are not lost to it. (#1094)
- **The Claude Code channel works with tool sets that use semantic tool
  routing**, and a reply whose answer from palaia got lost is not sent a
  second time. Long replies are no longer split inside an emoji, and
  characters split across two network packets arrive whole. (#1094)
- **A grant on a group's public `@name` stops covering the old group when
  the name moves to another one**: palaia checks with Telegram before it
  sends there by the old id. (#1094)
- **Browser sign-in for the desktop bundle and the Claude Code channel
  waits for its own redirect**: another request to the local sign-in page
  no longer ends it. (#1094)

### palaia agents

- **A palaia agent can have its own handle in palaia's messenger.** Give
  it the messenger and it appears in the session directory as
  `agent-<name>`; your AI apps write to it there like to any other
  session. A message starts a run, and the agent answers the one who
  wrote, nobody else. palaia keeps the handle's secret to itself; a
  broadcast or a message from another agent starts no run. (#1086)
- **The gaps from the rc18 reviews are closed.** Two messages sent at the
  same moment can no longer both take the last one of the day; switching
  an agent off drops the runs that were waiting; dry runs count against
  the runs per day; the server-wide API spending limit holds while
  Settings › Model shows an AI tool; a damaged spending record no longer
  leaves an agent stuck as running; deleting an agent always removes its
  script steps' data. New: `mode: script_only` for an agent whose script
  steps do all the work, without a model. Also: a key changed in
  Settings › Model during a run never goes to the old address, an agent's
  tool set answers only its current run's key for everything it offers,
  events of one memory never reach an agent of another, the indexing of an
  agent's own notes no longer starts it again, a run is built for the
  model it checked, a script step stopped while its image downloads never
  starts, and an agent and a person creating the same connection at once
  no longer collide. (#1090)
- **An agent answers only the one who wrote.** When two sessions write to
  an agent in the same run, its answer to one of them can no longer reach
  the other: every answer names the message it answers and goes to
  whoever wrote that message. An agent whose name a profile of your own
  took while palaia was stopped no longer runs at all; its runs fail and
  say why, instead of getting a key for your profile. An agent with its
  own OpenAI-compatible endpoint keeps running while Settings › Model
  shows an AI tool, and a key set up there for a custom endpoint never
  goes to the provider's own address.

### Languages

- **The docs come in German, Spanish, French and Italian too.** Every page
  of palaia.byte5.ai/docs, the setup guide and the app pages included, is
  at `/docs/de/…`, `/docs/es/…`, `/docs/fr/…` and `/docs/it/…`, with the
  dashboard's own words for its buttons and menus; the English addresses
  stay as they are. A language picker switches between them, and the
  dashboard's links lead to the docs in its language. `about_palaia`
  answers in the language your AI app asks for. (#746)
- **A translated docs page can no longer fall behind the English one
  unnoticed.** Each translation records which English text it was made
  from, section by section; when an English section changes, the docs
  check names that section in each language until its translation is
  updated. All translations were checked against today's English first,
  and the few places that had fallen behind or named a dashboard button
  differently now match. (#1136)
- **One word for one thing, in every language.** The dashboard, the hub's
  messages and the docs now call each thing by the name the dashboard's
  menu and page titles use (the setup page and the install guide already
  did): for example "Aktive Sitzungen", "Tool-Set" and "Inhaber-Konto" in
  German, "jeu d'outils" and "Sessions en cours" in French, "Sesiones
  activas" in Spanish, "la dashboard" and "Accesso e login" in Italian,
  and "add-on supervisor" in English. A check keeps the old words from
  coming back. (#1135)

### Install and update

- **The Raspberry Pi image starts palaia.** The image held Docker's daemon
  but not the `docker` command (Debian 13 ships it as `docker-cli`, which
  the build left out), so palaia and its add-ons failed at every start and
  the hub never answered. The build now installs it and checks every
  program palaia's units start. On a card written without a user,
  `http://palaia.local/` no longer waits for someone to finish Raspberry
  Pi OS's first-user wizard at a screen. (#443)
- **`palaia update` starts on Windows**, and `--file` reaches every step:
  the printed line checks, downloads and restarts the compose file you
  named, not the one in the current folder. The compose update line also
  stops for a palaia image without a tag, the Windows line compares tags
  exactly and fails on a refusal or a compose file compose cannot read,
  and the repair line for a mirror image runs in Windows PowerShell.
  Settings › Updates no longer breaks when it asks a hub rolled back to an
  older version. (#1091)
- **The installer no longer calls a server new when it cannot read its
  nftables rules**: a failing `nft list ruleset` now says it is unclear
  whether a firewall is in effect, as the iptables checks already do.
  (#1091)
- **palaia's source archive builds the same package as the repository**:
  it now carries the docs pages and client skills the built hub serves.
  (#1091)

### Setup

- **The setup extension for Claude Desktop keeps the setup code to
  itself.** It no longer puts the code into a command other users on the
  server could see; the installer makes it and the extension reads it
  from the root-only log. It goes on to the installer only after a check
  that ran through, answers only a single password prompt (a one-time-code
  prompt stops the login), takes the password and passphrase exactly as
  typed, stops a command the server never confirms, and keeps its list of
  server keys safe when two chats connect at once. An accepted changed
  server key counts only for the change it reported, once. (#1093)
- **The install guide for AI apps keeps the setup code off the server's
  command line**, where other users of the server could read it: the
  installer makes the code and shows it, and the AI app tells it to you
  from there. (#1131)
- **On Windows, the install guide's cleanup also removes the
  `.palaia-setup` folder** when you stop while the install still runs: it
  first ends the hidden connection it started, which held two files open;
  the install on the server goes on. (#1130)

### Memory

- **A tidy-up run sees only the memory it tidies.** The model judging a
  memory's notes no longer learns the names and purposes of your other
  memories, and the internal connection it uses now opens only for the
  short-lived pass palaia gives each run, not for any saved access key.
  (#1095)
- **Tidying up a memory is safer in rare cases.** A note that arrives
  while palaia tidies up is looked at in the next run instead of being
  skipped. A plan too big for what is left of a run waits for the next
  run instead of being dropped. Undo puts a note back exactly as it was,
  comments in its header included, and never leaves a merge half undone.
  A run never goes on while a long import still writes, and an import's
  answer ("suggest only", "don't tidy up") decides before a run that
  waited for it. Schedules keep their local time across daylight saving
  changes. A memory closed and created again under the same name is never
  changed or undone by the earlier memory's runs. A stop or a failed save
  mid-run is rolled back completely, and an edit made meanwhile is never
  overwritten. Automatic rewrites keep every line exactly, and a memory
  that fails to close keeps asking before imports. (#1095)
- **Creating a memory holds up in races and crashes.** A second request
  for the same memory while the first is still being made is refused at
  once and can no longer take back the first one's success. A creation
  cut off by a process end is taken back at the next start also when the
  backup was restored on another computer, and a folder palaia did not
  make is never removed. If the disk refuses even the taking back, the
  next start finishes it instead of leaving a memory that blocks the
  retry. A memory folder given as a relative path is refused with a
  message, and a new memory's folder survives a power cut. (#1091)
- **A long memory purpose no longer pushes palaia's rules out.** Apps that
  keep only the first 4,096 characters of palaia's instructions now always
  get the memory rules and the hint to `about_palaia`; a very long purpose
  is shortened there (`memory_status` still shows it whole). With semantic
  tool search on, connected apps get the memory rules too. (#1091)

### Add-ons

- **Add-ons come back safely after a cut-off change.** After a restart,
  palaia connects a container add-on only once it has checked that the
  container runs the version you approved; until then it is not asked for
  tools. A failed update whose previous version did not start again stays
  open, so the next start brings that version back instead of leaving the
  add-on off. A failed install no longer returns as a connected server
  when another add-on was installed at the same moment, and an uninstall
  or update during the start-up check is no longer undone. A new update
  after an unfinished one replaces it, so the add-on's screen opens again.
  (#1091)
- **Container add-ons come back when the add-on supervisor starts late.**
  palaia keeps checking until the supervisor answers, at first every few
  seconds and then at most once a minute, instead of giving up after two
  minutes and leaving the add-ons off until the next restart. A new
  install after an install the start took back connects at once instead
  of staying off. (#1091)
- **Changing an add-on's settings:** a required setting can no longer be
  cleared, a second settings window no longer undoes the first one's
  change, a key the add-on's server refuses is never kept, and a change
  cut off by a restart or a failed undo ends with the settings palaia
  reported. (#1092)
- **`find_tool` finds tools by words in Chinese, Japanese and other
  scripts written without spaces** again. (#1092)

### Restores, backups and sign-ins

- **A restore and a start of palaia no longer run into one folder at
  once**: a start or a second restore while a restore is unpacking now
  stops with a message instead of deleting the folder it unpacks into. A
  restore with `--replace` no longer fails when the backup and the target
  both hold a rescue folder of one name; both are kept. (#1091)
- **A restore cut off while it ran as `root` no longer stops palaia from
  starting.** The lock that keeps two restores apart is now held on the
  data folder itself and ends with the process, so nothing is left behind
  that palaia's own account cannot open. (#1091)
- **A backup without a password never carries a kept restore folder's
  secrets**: a folder an earlier restore left in palaia's data now needs a
  backup password as soon as it holds a secret store (a Telegram bot token
  too), the key that opens it or a backup key, not only when it holds
  credentials or sign-ins. (#1091)
- **Sign-ins, push tokens and the AI tools helper hold up in races.**
  Signing out of an add-on while palaia was about to renew its sign-in, or
  while a new sign-in was still being prepared, no longer brings the old
  sign-in back. An old vault push token stays locked for its owner even
  when the start could not list the stored secrets. The AI tools helper no
  longer replaces or deletes a file that is not its own socket.
  `palaia signout` on a device stops with a message instead of removing
  the device certificate while it cannot take its lock. An
  `Accept-Language` header that weighs a language higher further down now
  picks that language. (#1091)

### Smaller fixes

- **The "grant again" notice on the Overview goes away** as soon as the
  credential is granted again, without a restart. (#1091)
- **Imports:** a duplicated browser tab no longer cancels the import the
  first tab has open, and the tool choice and a failed check now offer
  "Cancel this import". (#1091)
- **The backup folder example on the Backups page** now shows `/backups`,
  the folder an installer or Raspberry Pi install gives palaia. (#1091)

## 3.0.0-rc18 — 2026-12-16 (release candidate)

palaia agents: small helpers on your palaia server that work on a
schedule, when something happens, or when someone writes to them in
Telegram, each with its own memory, only the tools you give it and firm
limits. palaia can tidy up a memory, as suggestions you approve or
automatically, once you have said so for that memory. Write to a Claude
Code session from Telegram. Install palaia from
an ordinary Claude chat with the new setup extension for Claude Desktop.
The dashboard and palaia's own pages speak English, German, Spanish,
French and Italian. palaia's skill reaches every connected AI app without
an install, and its skills install as a Claude Code plugin. See when each
AI app last made a request, and change an add-on's settings without
reinstalling it. The Raspberry Pi card image is marked
experimental. Plus the fixes from the rc17 reviews. Still a pre-release —
the `:beta` channel.

### Agents

- **palaia agents.** Small helpers that run on your palaia server on their
  own: on a schedule, when something happens, or when someone writes to
  them in Telegram. Ask your AI app to set one up ("watch this page and
  tell me in Telegram when it changes"); palaia shows a plain summary
  first and creates nothing until you confirm. Each agent has its own
  memory, only the tools you give it, limits on run time, runs, turns,
  spending and messages per day, and a run journal. An agent can never
  manage palaia and writes only to the chats you named and the chat that
  wrote to it. Optional script steps (for example, fetching a page) run
  in a locked-down container. The new **Agents** page lists them, runs
  one by hand or as a dry run, and starts new ones from two recipes. An
  agent's API key goes only to the endpoint it was set up for, its tools
  answer only its current run, and it sees events only from its own
  memory. (#794)

### Memory

- **palaia can tidy up a memory, if you want it to.** It merges duplicate
  notes, files imported notes where they belong and marks outdated ones as
  superseded, either as suggestions you approve or fully automatically.
  Nothing happens until you answer for each memory: setup asks, every
  import asks before it writes anything (dashboard, your AI or `palaia
  import`), and Memories › Consolidation changes it any time. Nothing is
  deleted, notes a person edited stay as they are unless you allow it, and
  every change is in a journal where you can undo it. The AI model only
  reads and proposes; palaia checks each proposal and refuses any that
  would lose a fact, a source or a link. Runs after an import, daily,
  weekly or by hand (`palaia consolidate`, or ask your AI). (#786)

### AI apps

- **Write to a Claude Code session from Telegram.** A Telegram chat can
  now go to a Claude Code session that is running on your computer, and
  the session answers in the same chat. Pick **A Claude Code session** for
  the chat on the Telegram page, then start Claude Code with the new
  `palaia-channel` plugin. The session gets messages only from chats it
  may answer, and only while it runs. Claude Code still marks this feature
  as a preview: it loads the plugin only with its development-channels
  flag, or when an organisation's admin allows the plugin in Claude Code's
  managed settings. (#494)
- **Every connected AI app gets palaia's skill without an install.** Each
  memory connection offers the skill `palaia-memory` as a prompt, and the
  Claude Desktop extension does too. In Claude Code, type
  `/mcp__<server>__palaia-memory`. (#1074)
- **A ZIP for the Claude apps.** For Claude and Claude Desktop, the AI apps
  page offers **Download ZIP**, the file Claude's skill upload takes; you no
  longer zip the skill yourself. Each release carries one ZIP per skill.
  (#1074)
- **palaia's skills install as a Claude Code plugin.**
  `/plugin marketplace add byte5ai/palaia`, then
  `/plugin install palaia@palaia`, brings every palaia skill, the install
  guide included. (#655)
- **See when each AI app last used palaia.** AI apps › Manage palaia now
  shows every connection's last request — apps that sign in with your
  palaia account (Claude, ChatGPT, Claude Code) as well as access keys — and
  Claude Code's row says it too. The time is kept across restarts and in
  backups. (#589)
- **Ask your AI what palaia can do.** Every AI app connected to a memory can
  now look up palaia's own docs, for the version you run: "what can palaia
  do with Telegram?" gets the Telegram page, not a guess.
- **The same memory habits for every app.** Each connected app is now told,
  in six short lines, to check its memory before answering about your work,
  save what it learns as it goes, update a note instead of writing a second
  one, keep each note in one memory, and ask you rather than guess. This is
  what the palaia-memory skill teaches, for apps without the skill.
- **The Claude Desktop steps match the extension you get.** With palaia's
  sign-in on, the AI apps page and the setup no longer promise an access key:
  the extension signs in in the browser instead.
- **A warning before a settings file replaces yours.** The Gemini CLI and
  LM Studio downloads say that the file replaces the app's whole settings
  file, and to add the entry to your own file if it holds anything else.
- **Browser sign-in on Windows no longer goes through the command prompt.**
  When the Claude Desktop extension opens palaia's sign-in page on Windows,
  it hands the address straight to the browser, so nothing in it can run
  as a command. (#1078)

### Languages

- **palaia speaks English, German, Spanish, French and Italian.** The whole
  dashboard, the setup page, palaia's own sign-in and consent pages and the
  messages palaia sends (errors, start-up problems, the cloud check) follow
  your browser's language, in the same plain words as the website; any
  other language gets English. The sentence for bringing an old memory in
  works in all five. (#718)

### Install and update

- **Install palaia from an ordinary Claude chat.** The new palaia setup
  extension for Claude Desktop (`palaia-setup.mcpb`, attached to each
  release) lets Claude check your server, start the installer, follow it
  and give you the setup page's address and code, without a terminal or
  the Code tab. Your server password stays in your computer's secure
  storage, a key is used first when you have one, and the extension can
  run only palaia's check, its installer and a read of the install's log.
  The install page and the AI-guided setup offer it. (#656)
- **The Raspberry Pi card image is marked experimental.** It has never been
  started on a real Pi, so the install guide, the setup page and the setup
  assistant now recommend 64-bit Raspberry Pi OS with Docker on a Pi, and
  offer the card image only to try it out.
- **Updating a compose install works on Windows again.** The dashboard
  shows a command for PowerShell next to the usual one: it makes the same
  check before the download, without the `awk` that Windows lacks.
- **The compose update line stops before the download** when the compose
  file lets a variable or a pinned digest pick the palaia version, instead
  of restarting the old version and reporting success. `palaia update
  --channel` refuses such a file. (#1049)
- **The installer says when it is not sure about firewall rules.** When
  it cannot read older firewall rules, it reports that it is not sure the
  server is new instead of treating it as new. (#1073)

### Setup

- **A password window on Windows without Git Bash.** When the install guide
  sets up an existing server from a Windows computer whose shell is
  PowerShell (Codex, or the Claude app's Code tab without Git for Windows),
  the server password goes into palaia's password window, used once and
  saved nowhere, as on a Mac or Linux. The guide's other steps on that
  computer run in PowerShell too.
- **A short tour at the end of setup.** Once an AI app has saved and found a
  note, the install guide shows what else palaia does (more memories,
  Obsidian, live sessions, automations, add-ons, Telegram, backups and
  updates, letting an AI app manage palaia), where each is and how to try it.

### Add-ons

- **Change an add-on's settings without reinstalling it.** **Settings** on an
  installed add-on opens its install form with your current choices. Replace
  or remove a saved key, switch a service on or off. A container add-on
  restarts with them and keeps its data; if it does not start, palaia puts
  the previous settings back. AI apps that manage palaia can do the same.
  (#844)
- **Signing in to tools holds up in more cases.** Add-ons offers Sign out
  also while a tool asks for more access. If a tool's sign-in moved to
  another service after you opened the sign-in, palaia stops, sends
  nothing and shows where it signs in now. Signing out or changing a
  tool's own client also cancels a sign-in you started but did not finish.
  If a new sign-in fails, the old one keeps working. A sign-in the service
  gives without a way to renew it works until it runs out. A client secret
  with special characters works. (#1073)
- **A slow or hostile tool cannot hold up palaia's sign-in.** palaia gives
  up on a tool's sign-in service after a few seconds, reads only a bounded
  amount from it and contacts it only at public addresses, unless the tool
  itself runs on this machine. Tool calls waiting for the same renewal each
  get an answer within 9 seconds. Errors from the service show only its
  standard error code. (#1073)
- **The page after signing in works without a dashboard session.** When
  your dashboard session has expired, the page asks you to sign in to
  palaia and the tool's sign-in waits. Server logs no longer keep the code
  from that page's address. (#1073)
- **An add-on update cut off halfway always ends with a version that
  runs.** If palaia stopped after removing the old version or before
  starting the new one, the next start brings back the version before, or
  finishes the new one, and checks that it runs. (#1047)
- **A failed install cut off while palaia was taking it back is taken
  back at the next start** instead of leaving the add-on running unknown
  to palaia. (#1047)
- **An add-on installed with rc16 is connected only if it runs exactly as
  you approved it.** Otherwise it stays off, with a message, and its
  screen stays closed too. (#1047)
- **A damaged list of installed add-ons no longer stops palaia from
  starting.** Add-ons says what is wrong; everything else works. (#1047)
- **Fixed:** an install of an add-on from an address, cut off halfway,
  was never taken back; and the start could take back an install that
  had just finished. (#1047)

### Backups

- **A backup folder on the server for installer and Raspberry Pi installs.**
  palaia installed with the `get.palaia.ai` line or the Pi image now has a
  folder for the backups it writes by itself: `/var/lib/palaia/backups/palaia`
  on the server, `path: /backups` in `config.yaml`, with `keep_last` as on
  Compose. It stays through updates; an installer install gets it with its
  next update, a Pi with a newer image.
- **The backup check refuses an archive that cannot be restored** because
  it holds a file with the name of a folder it already filled; the
  installer's fresh start uses the same check. (#1049)
- **Old push tokens stay locked when the push settings cannot be read.** A
  `vault-remote.*` secret from rc15 stays for the owner only until palaia has
  read what the owner decided about it.

### Crash safety

- **A crash or a full disk never leaves half a state on drives without
  hard links.** palaia's own files, and a backup written to such a drive,
  appear under their final name only once they are whole; a cut-off backup
  no longer counts as one and no longer pushes an older one out. (#1046)
- **Creating a memory is undone only where it happened.** A creation cut
  off by a crash is undone at the next start without touching another
  memory of the same name, or the original memory when a backup of the hub
  is restored into a second folder. A memory whose registry could not be
  saved leaves nothing behind, and trying again works. (#1046)
- **A restore keeps the files an earlier restore set aside.** palaia no
  longer deletes the `.palaia-restore-old-*` folder in which rc16 kept your
  original files after a failed restore; it says it is there. Backups
  include that folder, so when it holds keys for other services, palaia
  writes a backup only with a backup password. (#1046)
- **Two device programs started at once no longer mix up the device
  CA.** (#1046)

### Credentials

- **Credentials to grant again show up where you look.** The Overview shows
  what palaia found while starting, with a button to the page that fixes it,
  and Settings › Credentials lists each credential to grant again. Before,
  only the setup page at `/onboarding` showed them.
- **Behind a company proxy, a key still never goes into your own network.**
  palaia checks where a service's name points and asks the proxy for exactly
  that address, so the proxy cannot take the key to a private address
  instead. A proxy that only allows names refuses this; the key then goes
  nowhere. (#1045)
- **Fixed:** a service's answer could pass on headers meant only for its
  way to palaia. (#1045)

### Imports

- **Importing on the dashboard no longer cancels someone else's import.**
  Choosing another file cancels only an open import this browser tab
  started, and only once the new one exists. An open import from another
  window or an AI app stays; the page shows it and lets you cancel it
  yourself. (#1049)
- **A JSON file holding just `null`, a number or `true` no longer stops
  an import's check.** (#1049)

### Tool sets, rights and settings

- **Settings saved at the same time both stay.** Saving an AI-app
  connection no longer undoes a change another screen, such as Telegram,
  saved while the connection was starting.

### Docs

- Troubleshooting explains why Claude shows a placeholder instead of
  palaia's icon for the connector.

## 3.0.0-rc17 — 2026-12-15 (release candidate)

Sign in to tools on the internet that ask for your account instead of a
key: palaia registers itself with each service, with no palaia service in
between, keeps the sign-in encrypted and renews it. Research X and publish
posts you approve with the new X add-on. palaia's own files now change all
at once or not at all, so a crash, a full disk or a power cut in the middle
of an add-on install or update, a restore, a fresh start, an import or a
change to a tool set leaves the old state or the whole new one, never a mix.
Plus about 70 fixes from the rc16 reviews, for credentials, devices, imports,
install and update, backups and add-ons. Still a pre-release — the `:beta`
channel.

### Add-ons

- **Research X and approve posts.** Choose X in Add-ons › Browse to read
  profiles, search posts and follow links to the originals. Publishing is
  optional. You approve each standalone post on your own device. The
  add-on cannot reply or change profiles. X charges for requests. (#1005)
- **Sign in to tools that ask for your account.** Some tools on the
  internet take no key; you sign in to them on their own page instead.
  palaia now says so before you install one, opens the sign-in right after,
  lets you choose what access to allow, keeps the sign-in encrypted and
  renews it on its own. If the service ends it or asks for more access,
  Add-ons says so and nothing changes until you agree. Everyone using the
  tool through palaia acts as you there. (#1021)
- **Your sign-in to a tool reaches only that tool.** palaia sends it only
  to the address you signed in for, and only over HTTPS. Changing a tool's
  address removes its sign-in; you sign in again. (#1050)
- **A sign-in to a tool reaches no other service on the way.** palaia no
  longer sends it to an address a server in between could read as another
  one, or with a Host header that names another site. Writing the same
  address differently, in capitals or with `:443`, keeps the sign-in. A
  request begun before you signed in again or signed out never uses the
  new sign-in and never brings the old one back. (#1044)
- **Your own add-on catalog adds to palaia's add-ons.** A signed catalog
  you configured used to replace them, so Finance could not be found;
  both are listed now. (#931)
- **A damaged saved catalog no longer breaks Browse.** palaia then shows
  the add-ons it ships with. (#956)
- **An add-on installed before rc16 offers a screen only if it has one.**
  palaia asks the running add-on instead of today's listing. (#966)
- **An old registry entry is reported once.** Browse leaves it out and the
  log names it once instead of on every visit. (#913)
- **An install or update cut off halfway is finished or undone at the
  next start.** palaia notes what it is about to start before it starts
  it: an install a restart cut off leaves no add-on running that palaia
  does not know about, and an update is completed only if exactly the new
  version runs. An add-on whose running version palaia did not approve is
  not connected, with a message saying what to do. (#994)
- **A read error never empties the list of installed add-ons.** (#995)
- **A failed install keeps an add-on's earlier data.** (#996)
- **An add-on never takes over a stored key of something else**, such as
  a Telegram bot's token. (#997)

### Credentials

- **A key never goes into your own network by accident.** palaia checks
  where a service's name points each time it connects, and refuses to send
  a key to an address on a private network, such as your home or office
  network or a tailnet, unless you switch on **The service runs on my own
  network** for that key. (#933)
- **A service's "not authorized" answer no longer locks out your
  computers.** Only a computer key palaia itself refuses counts towards the
  limit on failed attempts. (#936)
- **Two Higgsfield keys on one computer work with both Higgsfield
  libraries.** palaia tells them apart from what the JavaScript library
  sends too. (#937)
- **Saving who may use a key works after a computer signed out.** A
  Credentials page opened before a computer was signed out no longer fails
  to save; the signed-out computer is simply left out. (#953)
- **Fixed:** an answer whose length looked like a short numeric key broke
  off (#955); a request could pass on headers meant only for its way to
  palaia, and AI apps could use unusual request methods (#938); a path rule
  with `//` or an encoded `/` was saved but never applied, and is now
  refused when you save it (#965).
- **Only you can sign palaia in to a tool or out of it.** Like managing
  keys, signing in, choosing the client and signing out need you signed in
  to the dashboard, also on your own network. (#1050)
- **Only you can move or remove a tool you signed in to.** Changing its
  address, removing it or uninstalling it ends your sign-in there, so it
  needs you signed in to the dashboard too. Tools without a sign-in work as
  before. (#1044)
- **Fixed:** without dashboard sign-in, a malformed request to an owner-only
  page was answered "invalid" instead of "not allowed". (#954)

### Devices and the `palaia` command

- **A computer's sign-in link always leads to your own dashboard.** palaia
  builds it only from an address you opened the dashboard at yourself, never
  from what the computer sent; when it knows none, the computer tells you to
  confirm the code under Settings › Devices. (#940)
- **One network can no longer block everyone else's sign-ins.** At most
  three sign-ins from one network wait at a time. (#935)
- **The "Add a device" lines are safe to paste whatever your address
  contains.** The address is quoted for the shell. (#941)
- **`palaia signout` no longer says "signed out" while your hub still
  accepts the key.** If it cannot read the key (a locked keychain) or reach
  your hub, nothing changes and it tells you what to do; after removing
  the computer in the dashboard, `palaia signout --local` forgets the
  sign-in on the computer. (#934)
- **A credential cannot take over a variable palaia needs.** Names such as
  `SSL_CERT_FILE` or `CURL_HOME` are refused for a credential, and
  `palaia run` leaves them alone. (#942)
- **The `palaia` command never changes a folder its settings folder only
  points to.** When palaia's settings folder on a computer is a link to
  another folder, `palaia status`, sign-in and sign-out stop with a message
  instead of making that other folder private or removing files from it,
  on Windows too. (#993)
- **A sign-in or a new device certificate cut off midway keeps the old
  one.** The device's key, certificate and host list are saved as one: a
  crash or power cut while they change leaves the certificate your system
  already trusts, or the whole new one, never a mix that made the next run
  create yet another certificate to trust. A file a cut-off save left
  behind is removed later. (#981)
- **Fixed:** a refused request's message showed the full address including
  a signed query (#939); a sign-in folder with something unexpected in it
  had its permissions changed even though palaia then stopped (#979).

### Import

- **A crafted note no longer holds palaia up.** A heading with a long run
  of spaces, or many runs of backticks that never close, took minutes to
  read in the note-app imports while the hub waited; both now take time
  in step with the note's size. (#909)
- **Logseq graphs with many referenced blocks stay small in memory.** The
  import keeps only the short label a block reference shows, not each
  block's text. (#913)
- **A very large note cannot fill the server's disk during an import.**
  The free space is checked for every piece of a note palaia sets aside,
  not once per note. (#913)
- **OpenViking links reach the right memory.** `ACME.md` and `acme.md`
  are two memories, and each link reaches the one it names; a link in an
  indented code block stays as written. (#913)
- **A cut-off upload continues only with the same file.** Choosing a file
  again continues its upload only when its name, size, date and the part
  already sent all match; a newer export of the same name starts a new
  upload. Checking the same file again reuses its upload instead of
  sending it twice, and an import you replace with another file no longer
  leaves its copy on the palaia server. (#921, #957, #923, #904)
- **The import page keeps up after a hiccup.** One status request that
  palaia did not answer no longer freezes the progress until you reload.
  (#924)
- **Picking the tool after a check works.** When palaia found several
  tools that fit an export, choosing one now checks the export again
  instead of failing; a start refused for disk space keeps the tool you
  had chosen before. (#922, #967)
- **An AI's import session counts each file once.** Sending a file again
  no longer counts against the size limit twice, the file limit is checked
  as files arrive, and a batch of attachments only is recorded instead of
  failing. (#930, #980)
- **The command line reads big exports as the dashboard does.** An Evernote
  file inside a zip may be as large as on its own, and no folder or zip is
  read into memory before the import starts. (#925, #926)
- **Zip caps count every entry.** Damaged entries count with the size they
  can have reached, and entries the chosen source leaves out count against
  the file cap. (#880)
- **Notion re-imports see changed properties.** A row whose status or other
  property changed is reported as changed instead of already imported, and
  a database page waits for its CSV when the CSV was too large to read.
  (#880)
- **Logseq block references after a list-item code block resolve.** (#880)
- **Damaged exports are reported, not a crash.** A JSON file nested
  thousands of levels deep, a Holographic map with a damaged part, a Honcho
  file with an empty entry or a field of the wrong type is reported with a
  reason; records that are no records are named by their place in the file.
  (#905, #906, #929)
- **Ended facts stay out without an export date.** Holographic uses the date
  in its own map; other services skip a fact with an end date when the day
  of the export is unknown and say how to bring it. (#905, #906)
- **OpenClaw intents keep who they answer.** An intent limited to one sender
  says so in the note. The export commands for Honcho, Supermemory and
  OpenClaw stop after a timeout, and the OpenClaw command no longer shows
  the Gateway token in the process list. (#905)
- **Logseq mirror links find renamed files.** `[[Projects/Orion]]` finds the
  page the mirror saved as `Projects_Orion.md`. (#906)
- **The Apple Notes export script stops on a failed write** and refuses a
  folder that holds an earlier export, with the command to run instead.
  (#906, #927)
- **Imports survive a power cut and a damaged job.** The files of an
  import batch reach the disk before palaia counts the batch, so a power
  cut right after can no longer leave them empty; a read error on a
  batch's records keeps the batch for the next try instead of losing the
  files' times; and one damaged import job no longer stops palaia from
  starting — it is set aside with a message saying what to do. (#998,
  #999, #1000)

### Install and update

- **Add-ons count as ready only once they can run.** The add-on helper
  opens its connection only after Docker answered it, so an install or
  update no longer reports success while add-ons cannot start. (#879)
- **A Tailscale login finished at the last moment stays.** When the login
  on the setup page finished just as the page ended, palaia could log the
  new account out again; it now keeps it and continues. (#879)
- **The other name palaia suggests is always free.** With palaia2 to
  palaia9 all taken, the suggested name was palaia9 again; it is now the
  next free one. (#879)
- **Firewall rules loaded by hand count.** The check no longer calls a
  server new when firewall rules are in effect that neither ufw, Docker nor
  Tailscale set, or when nftables runs without starting at boot. (#932)
- **A failed download no longer takes palaia down.** The update command for
  a Docker install removes the old palaia only once the new version is
  downloaded; with Docker Desktop the download is a step of its own. (#881)
- **Compose updates install the version on offer.** The command first sets
  both palaia images in the compose file to the offered tag, also when the
  file named another tag or a version number. (#881)
- **The update banner keeps up.** When a newer version replaced the offer,
  it checks again and offers that one; an update started in another tab is
  followed to its result; and closing one result no longer hides the next
  one's. (#882)
- **Synology updates download the new version.** The guide now updates the
  image in Container Manager before it builds the project again. (#883)

### Backups

- **Copying memories to Git keeps the address and its token together.**
  When you change where a memory is copied and its access token at once,
  a full disk or a restart can no longer leave the old address with the
  new token. The token now lives where no connected tool can reach it,
  and a key from an earlier version that a connected tool also uses is
  used for neither until you say on the Backups screen whose it is; a key
  only a tool uses works for it again. (#986, #987)
- **A sign-in to a tool makes every backup encrypted, like a key.**
  Without a backup password palaia writes no backup that would carry it,
  and a fresh start stops before it deletes anything. Set one in
  Settings › Backups. (#1050)
- **A first sign-in made while a backup runs stops that backup.** Without
  a backup password, palaia checks what goes into the archive and stops
  instead of writing the sign-in unencrypted. (#1044)
- **A restore cut off midway is finished, never left half done.** A
  `palaia restore --replace` that is killed or loses power while it moves
  files keeps a journal; the next restore or start of palaia completes it,
  so the folder holds the old data or the whole backup, never a mix. (#981)
- **A fresh start cut off midway leaves nothing behind.** The half-written
  backup folder of a fresh start (`PALAIA_FRESH=1`) that was killed is
  removed when the installer runs again. (#981)
- **Starting fresh never loses data or leaves palaia stopped.** If palaia
  is started again while `PALAIA_FRESH=1` works, its data is no longer
  deleted; a backup from the same second is never replaced or removed; and
  a palaia that was running runs again when the installer is stopped or
  cannot make its backup folder. Backups no longer stop at an unreadable
  model folder they leave out anyway, never wait forever on a special file
  in palaia's data, and a backup's check now refuses what a restore could
  not unpack. (#952, #963, #977, #982, #983, #984, #985)

### Tool sets, rights and settings

- **Tool sets change all at once or not at all.** Creating, changing or
  deleting a tool set, and adding a memory, now saves `config.yaml`, the
  record of which tool set is which, the tool set's address and what an
  AI app may be granted together: if the disk is full, palaia is stopped
  or the power goes in between, the tool set stays exactly as it was. A
  deleted tool set no longer comes back under a new identity after a
  restart, two people creating the same tool set at once no longer take
  each other's sign-in away, and a memory whose setup failed no longer
  stays half registered. A damaged record of tool sets is recognised in
  more cases and closes every connection with a message saying what to
  do. (#990, #991, #992, #1002, #1003, #1004)
- **A right taken away is gone at once.** Switching the stash (or another
  tool) off for a tool set means an AI app can no longer be granted it,
  keeps it no longer when its sign-in renews, and loses it on the shared
  addresses too. Sign-ins, access keys and machine clients from before
  palaia told tool sets apart now count only for the tool set they were
  made for: one deleted and created again under the same name gets none
  of them, and a machine client goes with its tool set. A key made for no
  tool set keeps working on the shared addresses. Credentials granted
  before then stay granted where palaia can tell it is the same tool set,
  and the start-up messages name the ones to grant again. (#964, #970,
  #988, #989, #1001)
- **A save a restart cut off leaves nothing behind.** A half-written copy
  of `config.yaml` or of the list of installed add-ons is removed at the
  next start, and a backup whose archive is complete no longer reports a
  failure only because a leftover could not be removed. (#981)

### AI apps

- **Codex keeps its key after the terminal closes.** AI apps › ChatGPT
  desktop / Codex › Codex CLI now says to add the `export PALAIA_TOKEN`
  line to your shell's startup file, since Codex reads it at every start.
  (#1053)

### Memory & search

- **A note too large to read back is refused.** A write whose frontmatter
  palaia could not read back (over 256 KB or nested too deep) is refused
  with a fix instead of being confirmed and then shown as broken. (#928)
- **A note stays readable after an edit.** An edit, a rename or a new
  permalink that would make a note's frontmatter too large or too deep to
  read back is refused the same way, so the note stays as it was. (#881)

## 3.0.0-rc16 — 2026-12-12 (release candidate)

Keep the API keys your AI apps and scripts need in palaia, which adds them
to each request so that no agent ever holds them; sign your computers in
once with the new `palaia` command; and encrypt your backups with a
password. Every update offer now comes with what to do, a button or the
one command for your kind of install; the setup secures a new server after
one question; imports run on the hub until they are done, take exports of
several GB and come from many more tools, and recognise what came in
before, also when you renamed or moved it; the marketplace offers palaia's
own add-ons, now with Finance, instead of the public MCP registry; and
backups and the files palaia writes once survive a power cut. Still a
pre-release — the `:beta` channel.

### Credentials

- **Enter an API key once; your AI apps and scripts use it without seeing
  it.** Settings › Credentials keeps the keys your agents need. You enter a
  key once, choose which computers and AI app connections may use it, and
  where it may be sent; palaia adds it to each request on the way out, so
  no agent, script, file or chat ever holds it. Rules block requests or
  allow only so many a day, a key can be paused, and the screen lists every
  use and refusal. A connected AI app gets two tools to list its keys and
  call a service with one; scripts on your computers use it through
  `palaia run`. Higgsfield's API is ready to pick. Before the first key,
  palaia asks for a backup password, so a copied backup gives nothing away.
  With cloud access on, your computers can use their keys from anywhere.
  Only the signed-in owner can change who may use a key, approve a
  computer or set the backup password, also when palaia runs only on your
  own network; without dashboard sign-in these screens say so and offer to
  turn it on (or to create the owner account first). An AI app connection
  that connects without an access key gets no credential tools; a deleted
  connection or a signed-out computer loses its permissions with it, also
  when a connection is created again under the same name; rules and
  limits treat an address with international characters the same however
  it is written; and an error never repeats a key you typed. (#919, #949,
  #962)
- **Keys that go into the address.** Some services take their key only as
  a parameter in the URL (`?api_key=…`). Pick "Key in the URL" when you add
  a credential and name the parameter; palaia puts the key there on the
  way out. (#949)

### Devices

- **Sign your computers in to palaia.** Settings › Devices shows one line
  to paste into a computer's terminal, for Mac and Linux or for Windows.
  It installs the palaia command of your hub's version, checks that the
  download is the published file, and signs the computer in once you
  approve it in the dashboard, where you compare the code it shows. The
  screen lists your computers with when they were last used; signing one
  out takes effect at once. (#918)
- **Use your hub's credentials from programs on your own machines.** The
  new `palaia` command for macOS, Linux and Windows signs a machine in to
  your hub once (approve it in the dashboard, in the browser or with a
  short code). After that, `palaia run -- <command>` starts any script or
  tool so that it can call the services your hub keeps credentials for:
  the program sees only a stand-in value, and your hub puts the real key
  into each request on its way out. Calls to every other address go out
  directly, as before. The command is a single download with nothing to
  install first; its key is kept in the system's keychain where there is
  one. (#917)

### Backups

- **Encrypt your backups with a password.** Settings › Backups has a new
  **Backup password**: type one twice and from then on every backup is
  encrypted with it, whether you download it, palaia writes it into a
  folder by itself, or you run `palaia backup` on the server. A copy of
  such a file is useless without the password, and palaia does not keep
  the password either: if you lose it, those backups cannot be opened. You
  can change it (earlier backups keep needing the old one) or replace a
  lost one (new backups only). An encrypted backup is a `.zip`;
  `palaia restore` opens it with the password, and so does the free `age`
  tool; it changes the folder you restore into only once the whole backup
  has been checked and unpacked, so a damaged backup leaves your data as it
  was. With a backup password set, the backup the installer makes before
  `PALAIA_FRESH=1` deletes palaia's data is encrypted too; if the installed
  palaia cannot write an encrypted backup, or palaia stores credentials but
  its backup key file is gone, the installer stops before it writes
  anything and deletes nothing. Without a backup password, backups stay as
  they were. (#920, #945, #950)
- **A backup never leaves anything out without saying so.** A folder or
  file of palaia's data that palaia could not read was skipped without a
  word; now the backup stops and names it. `PALAIA_FRESH=1` checks this
  before it backs up, names what it cannot read with the command that
  fixes it, and deletes nothing. (#960)
- **Damage anywhere in a backup is found before anything changes.**
  `palaia restore` checks every part of a backup, and the installer's
  `PALAIA_FRESH=1` reads its backup back the same way before it deletes
  palaia's data. A backup damaged only in one file's header, in its end or
  in its last checksum used to pass: a restore then replaced your data
  with part of it, and a fresh start deleted the data behind a backup that
  could not be restored. The installer and `palaia restore` now read a
  backup with one and the same reader, so a backup one of them accepts the
  other restores. (#960)
- **Files with two names are backed up whole.** A file of palaia's data
  that also had a second name (a hard link), such as a database, made a
  backup that could not be restored, even with the right password. Each
  name is now backed up as a whole file, and palaia reads every backup it
  writes the way a restore would before it calls it done (for an encrypted
  backup, before it is encrypted). (#975)
- **`PALAIA_FRESH=1` deletes nothing while palaia still runs.** When
  palaia's container did not stop, the installer used to back up its data
  anyway, and what palaia wrote after the backup was deleted with the
  data. Now it stops, names why, and deletes nothing; the same if palaia
  was started again while its backup was written. (#975)
- **A git push address palaia cannot read gets a plain answer.** An
  address with a character palaia cannot read (an international `＠` or
  `／`, a port that is no number) is refused with a note to copy the
  address again. It used to end in a server error that wrote the whole
  address, and an access token pasted into it, to the server log. (#973)

### Access & sign-in

- **Only the signed-in owner lets an app manage palaia.** Creating an
  access key with "Let this app manage palaia", switching it on later for
  a key or a signed-in app, and changing the access token of a vault's git
  push under Settings › Secrets now need you signed in to the dashboard —
  also on a hub that has no owner account yet, and on a Private hub
  without dashboard sign-in, where these are refused with a note to turn
  sign-in on. Ordinary keys, switching "manage palaia" off and every other
  secret work as before. A git push token can no longer be used by an
  external server or bot that names it. Copying memories to a git
  repository needs the signed-in owner too, also before the owner account
  exists. (#962, #973)

### Install and update

- **Every update notice comes with what to do.** Where palaia has its
  updater, the notice at the top of the dashboard has its own **Update now**
  button, the same as Settings › Updates. Everywhere else the notice and
  Settings › Updates show the one command that installs the update on your
  kind of install, with a copy button: the `get.palaia.ai` line for a
  server set up with it, the right line for the Raspberry Pi, the
  `docker run` commands for a palaia started with them, the compose line,
  or the app store that updates it. Where palaia can't tell how it was
  installed, it links the update guide. No more "pull the new image and
  recreate the container". (#822)
- **A new server is secured, after you agree.** Since 3.0.0-rc5 the setup
  left a new server with its firewall off and SSH open to the internet with
  password login. Now the setup checks first whether the server is new. If
  it is, the guide asks once and then gives you your own login with a key
  from your computer and a password you choose, switches password logins
  off, turns on automatic security updates and protection against password
  guessing, and switches on a firewall that lets in only SSH and your
  private Tailscale network. Your provider's login stays, with your key.
  SSH stays reachable from the internet with your key unless you choose to
  close it; the guide asks once and recommends keeping it, so your key
  still gets you in if Tailscale fails. If you close it, the setup first
  checks that your login works over Tailscale; if that check does not come
  within 10 minutes, the server opens SSH again by itself (key only).
  Without a terminal on your computer there is no key: you get the
  updates, the protection and the firewall, password login stays, and the
  guide offers to finish the securing later from a computer with a
  terminal. No provider web console is assumed. A server you set up
  yourself before keeps its SSH, firewall, accounts and updates exactly as
  they are. The cloud setup file does the same by default and tries the
  securing again at the next start if it did not finish. (#823)
- **Securing keeps your AI tools as far as it can.** On a secured server
  the AI tools run under palaia's own user. When the securing moves them
  from your account, where they ran before, the installer installs the
  tools from your account's home again for palaia's user, and the end of
  the install, the Overview and Settings › AI tools name the tools to sign
  in to again (and any it could not install). Your account's own sign-ins
  can't come along: palaia never reads or copies them. (#826)
- **Rules you add to the firewall stay, and the check names them.** On a
  server palaia secured, `PALAIA_CHECK=1` and `PALAIA_HARDEN=prepare` run
  again name a rule someone added to the firewall, a default that lets in
  what no rule turns away, and rule files changed from how ufw ships them;
  palaia leaves all of it as it is. (#858)
- **Your own containers are safe from the installer.** A container named
  like palaia's (`palaia`) or like its add-on container (`palaia-addons`)
  that palaia did not start is never removed: the check says so, and the
  install stops before changing anything and gives the one command that
  solves it, such as installing palaia under another name. The setup
  counts such a container as another service when it checks whether the
  server is new. A rerun or update also no longer warns that palaia's own
  add-on container changed. (#805, #816, #838)
- **An update counts only when palaia's add-ons run too.** When the new
  version starts but the container that runs palaia's add-ons does not,
  the update through the dashboard now goes back to the version before
  instead of reporting success, on a server set up with `get.palaia.ai` and
  on the Raspberry Pi. That container also has its own health check now:
  Docker shows it healthy only while it really takes requests, instead of
  unhealthy all the time, or healthy because of a file an earlier version
  left behind. (#805)
- **No update button that nobody answers.** When the helper behind the
  dashboard's **Update now** button does not start, the installer leaves
  the button off and says so, instead of offering updates that would wait
  forever. (#805)
- **An update cut off at its very start still says so.** A power loss or a
  stopped helper right after you asked for an update now leaves the result
  "didn't work" in Settings › Updates, instead of the result of the update
  before. (#805)
- **Following an update survives an early restart.** When palaia restarts
  right after you click **Update now**, Settings › Updates and the
  dashboard notice keep following the update instead of saying it couldn't
  be started. After an update that didn't work, they name the version that
  actually runs now. (#805)
- **Who installed palaia stays who installed it.** `PALAIA_INSTALLED_BY`
  given to the installer is kept, and when that person's account is gone
  or renamed, the helper for the AI tools runs as the system user for now
  without forgetting them; the installer gives the command that moves it to
  the renamed account. (#805)
- **`PALAIA_CLOUD=0` says what it does.** It sets up no cloud access and
  turns none off that was set up before; the installer now says so and
  points to **Private** in the dashboard, which keeps AI apps on the
  internet out. (#805)

### Import

- **Large imports finish, also with the browser or chat closed.** An
  import is now a job of your hub: the dashboard uploads the export in
  pieces (an interrupted upload continues where it stopped), checks the
  free disk space instead of a 16 MB limit, and the hub imports on its own.
  Close the page and open it again later: progress and result are there,
  and a notification says when it is done. A restart or update of palaia in
  the middle goes on where it stopped, without importing anything twice; one
  file that cannot be imported never stops the rest. Imports write one
  commit per batch of 200 notes, about three times faster. (#782)
- **Large imports stay within the server's memory and disk.** An import
  job keeps the export's files on disk and reads each one only when it
  needs it, so a large export no longer fills the hub's memory. A zip is
  checked against the free disk space by the size it unpacks to, before
  and while it is unpacked, and imports running at the same time keep their
  space from each other. When the disk runs full, the import stops and
  says how much space it needs; after you free some, Continue goes on where
  it stopped. If palaia stops three times in a row at the same point of an
  import (for example because the server ran out of memory), it no longer
  starts that import again by itself: the import shows as stopped until you
  continue it. An OpenViking package is no longer held in memory as a whole
  while the links between its memories are worked out. An import that
  stopped after writing some notes keeps the files it had, so starting it
  again brings in exactly those. Files your AI sends count only once
  palaia has saved that it took them, so a batch that met a full disk is
  left out entirely; an import that stopped on a full disk, also while an
  upload was unpacked or the report saved, can always be started or
  cancelled again once there is room; and an import's leftover files that
  palaia may not delete no longer keep palaia from starting. (#911, #914,
  #947, #959)
- **Your AI can import a whole note library.** An import session takes
  any number of batches as one import, so links between notes, Notion
  databases with their pages and Logseq or Letta libraries come out as if
  imported in one go; no detour through the dashboard or the command line.
  Starting the import takes every file sent before it; files sent after
  the start are refused with a note to open a new import, so the report
  always matches the notes in the memory. A file sent without a date, or
  a zip entry without one, keeps no date instead of the upload time, and
  a single file uploaded in the dashboard keeps the date your computer
  shows for it, so Mem0 memories with an expiry date are judged as in a
  direct import. (#782, #947, #959)
- **Evernote exports of several GB.** An `.enex` file is read one note at a
  time, through the command line and the dashboard, with little memory.
  (#760)
- **Bring your memory from Zep, Graphiti, Supermemory, Honcho, Hindsight
  and Letta agent files.** Where a service needs a key, a short export
  script runs on your own computer, so the key stays there, and palaia
  imports the files it writes. Facts, summaries and memories land as
  entries to file, with their ids, dates and validity kept; replaced,
  expired, forgotten and invalidated ones are left out unless you ask for
  them, and so are the conversations a graph was built from. A Letta `.af`
  file brings each agent's memory blocks as notes, not its chat history.
  Supermemory is read through its v5 API, since v3 and v4 shut down on
  2026-12-31. (#742)
- **Bring your memory from OpenViking and Holographic.** OpenViking's
  `ov export` package and Holographic's memory map now import like the
  other Hermes memory providers: each memory or fact lands as an entry to
  file, with its id and days kept, and a link between OpenViking memories
  points at the entry its target became; ended facts and earlier texts are
  left out unless you ask for them. (#742)
- **Bear, Joplin JEX, Apple Notes and Logseq DB graphs come along with
  their dates.** A Bear backup (`.bear2bk`) imports with its tags, dates,
  and archived and pinned notes; an unpacked Joplin JEX or RAW export with
  notebooks, tags, times, links between notes and web-clipped HTML notes;
  Apple Notes through a short export script your AI hands you to run on
  your Mac, with folders and dates; a Logseq DB graph through its Markdown
  Mirror. A note renamed or moved in the app stays one note when you import
  again. Locked, encrypted and trashed notes are listed with the reason
  instead of imported; attachments are named, not imported. (#743)
- **All of OpenClaw comes along, every agent kept apart.** One import of
  `~/.openclaw` brings every agent's workspace (each note says which
  workspace and, where OpenClaw's folder name tells, which agent), the
  personal `users/<profile>/USER.md` files, the memory-wiki vaults and the
  Knowledge vaults; generated reports, wiki copies of memory files,
  unfilled templates and no longer active Knowledge records are listed as
  left out. Memories of OpenClaw's LanceDB plugin come in through the new
  source `openclaw-lancedb`, from what `openclaw ltm list` prints on your
  computer, as entries for review. The migration guide walks an AI through
  it on the machine that runs OpenClaw. (#742)
- **OpenClaw's standing intents come along too.** The reminders an
  OpenClaw agent keeps for when something comes up ("when the launch is
  mentioned, ask about rollback") come in through the new source
  `openclaw-intents`, from a listing your AI makes with OpenClaw's own
  running Gateway on your computer, as entries for review; done, cancelled
  and expired ones are listed as left out. OpenClaw's Honcho memory is now
  tested end to end with a self-hosted Honcho. (#742)
- **Your AI gets each source's export steps when it needs them.** The
  migration guide your AI reads now gives the general steps first; for a
  source with its own export script or chat-app prompt, the AI asks the
  guide for that source and gets exactly those steps. The `palaia-migrate`
  skill stays one short page. (#742)
- **A renamed, moved or edited item is not imported twice.** Importing a
  newer export recognises what came in before by the item's own id in the
  tool (a Notion page, a Mem0 memory) or its path, not by its name: a page
  you renamed or moved is reported as already imported, and links to it
  lead to the note it already has. An item whose text changed since, or a
  different file sent under a path imported before, never becomes a second
  note or inbox entry: it is listed with the note to update, or reported as
  already imported when its inbox entry was filed away already or it came in
  with 3.0.0-rc15 or earlier. A page that is twice in one export
  (a Notion page under two paths) comes in once, and links to either copy
  lead to that note. A project's `CLAUDE.md` from outside your home folder
  now goes in under its own path (`@root/…`), so it no longer collides with
  one inside it. (#769)
- **An imported note keeps its real last-change date.** When a file states
  only when it was last changed, the time it was copied or zipped no longer
  replaces that date. (#764)
- **A large or broken import no longer holds palaia up.** Every file in an
  uploaded zip counts against the import's limits as it is read, also the
  ones that are skipped, and pictures, documents and other attachments are
  skipped by name without unpacking them, so a zip of thousands of tiny or
  broken files is refused in seconds. Reading and sorting the files runs
  beside palaia's other work instead of stopping it until the import is
  done. A note whose frontmatter nests very deep or is larger than 256 KB is
  reported as broken frontmatter instead of ending the import with an
  error. (#777)
- **An import that would leave your notes out asks first.** An Obsidian
  vault (or another note app's) that also holds Claude Code's `MEMORY.md`
  with its memory files, or a `GEMINI.md` with saved memories, was imported
  as that AI tool, which took only its own files and silently dropped the
  vault's notes. Now `auto` asks which one you mean. The dashboard's
  question "Which tool does this come from?" now says the files could come
  from more than one tool, instead of that they fit "equally well". (#766,
  #848)
- **The import report lists every file it did not read.** Files a source
  does not take (another tool's files, settings, session logs) are listed as
  not imported instead of being left out silently; a hidden folder such as
  `.obsidian/` is one line. (#766)
- **The dashboard import imports only the export you checked.** Picking
  another zip or memory while a check was still running could show the old
  check and then import the new zip unchecked; now Import always imports
  the export that was checked. (#765)
- **A Notion export imports to the same notes however it was unzipped.**
  Notion puts every page into a folder `Export-<id>`; unzipped into a folder
  of the zip's name, or zipped again, the notes landed under that folder
  and got new addresses with each export. That folder is now left out, and
  its table of contents too. (#759)
- **Links inside code blocks of a list stay as written.** A code block that
  opens a list item (Logseq writes every code block that way) was not
  recognised as code, so a link in it was rewritten and the links after it
  were left unchanged. (#847)
- **A Markdown link with a file extension reaches that file.**
  `[Goal](a.markdown)` next to `a.md` linked to `a.md`; it now links to
  `a.markdown`. (#766)
- **A Dendron link to another vault reaches that vault.**
  `[[dendron://vaultB/root]]` in vault A linked to vault A's `root`; it now
  resolves in vault B, and a vault the import does not have leaves the link
  as written. (#766)
- **A Gemini CLI memory over several lines comes in whole.** A saved memory
  whose text went on in an indented line lost that line without a word;
  now the line belongs to the memory. (#766)
- **A Logseq block reference in code stays as written.** `((id))` inside
  inline code or a code block was rewritten into a link. (#766)
- **Two chat memories that start alike are both imported.** In a pasted
  ChatGPT, Claude or Gemini memory, "Lives in / Leipzig" and "Lives in /
  Dresden" over two lines each counted as one memory, and "Dresden." came
  in on its own. Memories are now compared whole. (#767)
- **A Notion database page is not written without its rows.** When the
  database's CSV could not be read, its page came in as "0 rows" and a
  later import with a readable CSV skipped it; now both are reported and
  nothing is written. (#767)
- **A MemPalace note waits for every one of its facts.** With `--as note`, a
  listing with an unreadable entry still wrote the notes it might belong to,
  incomplete for good; those notes are now held back with the reason. (#767)
- **Roam `#tags` link to their page.** A plain `#Page` stayed as written
  although the import promised a link like `#[[Page]]`. (#767)
- **A reference to a Roam heading below the top level works.** The anchor
  sat inside the bold heading text (`**Section ^id**`), so the reference
  did not find the block. (#767)
- **A block reference to the same page shows the block.** A Roam block
  referring to a block of its own page, the usual case, showed "cycle"
  instead of the block when read through recall; any note that embeds one
  of its own blocks or sections now shows it. (#767)
- **Evernote text that looks like markup stays text.** A note showing
  `<em>` as text came in as an HTML tag; `*`, `[`, `_` and the like are now
  escaped where Markdown would read them, as the Obsidian importer does. (#767)
- **Evernote keeps the space before a styled word.** `Hello` followed by a
  styled ` world`, or `see` before a link starting with a space, lost that
  space. (#767)

### AI tools on your server

- **An AI tool whose sign-in couldn't be checked no longer shows as "not
  signed in".** When the check of a tool's sign-in times out or fails, Settings
  › AI tools and the model choice now say palaia couldn't check it just now and
  point to **Check again**, instead of suggesting you sign in again. (#835)
- **Settings › Model opens even when palaia can't read what the API key
  has spent.** It used to show an empty page then. Now it says that palaia
  makes no runs with the API key until it can read that again, and you can
  still choose an AI tool or no model. (#808)
- **"No model" switches tidying up off.** On a palaia whose config turned
  the curator on, choosing "No model – don't tidy up" now stops it, instead
  of palaia going on trying a command that isn't there. Where no model was
  ever chosen, a curator turned on in the config keeps running as
  before. (#808)
- **A sign-in on the palaia server can't fill its memory.** If an AI tool's
  sign-in prints faster than your browser shows it, palaia now waits for the
  browser instead of holding everything in memory, and stops a sign-in that
  prints far more than any sign-in does, with a message to start it again.
  (#808)
- **Grok counts as signed out only when Grok says so.** A network problem or
  a check that took too long no longer reads as an expired Grok sign-in, so
  tidying up no longer stops for the wrong reason, and a run that really
  failed counts as failed. (#808)

### Let your AI manage palaia

- **An access key that may manage palaia always asks first.** An AI app
  creating such a key now gets the plain description to check with you
  first, also when it asks for the permission by its technical name
  instead of the "manage palaia" choice. (#806)
- **Outside servers' headers and settings stay out of Activity.** When an
  AI app connects an outside server, the values of its extra headers and
  environment settings are shown as `[hidden]` in Settings › Activity and
  in the `admin.action` event your webhooks receive, in case a key was put
  there. The app is told to keep keys in palaia's secret store. (#806)
- **A Telegram rule can move to another bot or chat.** An AI app can now
  change a rule's bot and chat too, as the dashboard can, instead of
  failing to find the rule. (#806)

### Add-ons

- **The marketplace offers palaia's own add-ons and the tools you add, no
  longer the public MCP registry.** Browse lists palaia's official
  add-ons, such as the managed browser, and the tools you added by hand; a
  server set up to follow a reviewed add-on list shows that list instead.
  The public MCP registry holds tens of thousands of entries that nobody
  can find their way through, and most are not worth installing, so palaia
  no longer lists or installs servers from it, neither in the dashboard nor
  when an AI app asks. Such a server can still be added by hand: give its
  address to an AI app you allowed to manage palaia. Browse says what it
  offers and how to add a tool by hand.
- **A tool you added from the public MCP registry under rc15 no longer
  breaks the Add-ons page.** Browse and search show everything else again;
  that one entry is answered like any add-on palaia does not offer, and you
  can add the server again by its address under the same name. A reviewed
  add-on list this server follows is taken over only once all its entries
  can be read; until then the last list that worked stays. (#946)
- **A second official add-on: Finance.** Add-ons › Browse offers it. It
  gives your AI apps prices, history and indicators for stocks, ETFs,
  currencies and crypto from market data services you choose, and keeps your
  portfolio and watchlists on your server. Services that need an account key
  have a field for it; the key is stored encrypted and not shown again.
  (#902)
- **The Add-ons page speaks German** when your browser asks for German,
  like the other pages that already do.
- **The dashboard installs only the add-on it showed you.** If an add-on's
  listing, container build, address, version, access or which of its
  settings are kept secret changed while its install panel was open,
  palaia installs nothing, stores nothing, not even the key you typed,
  shows the new details and asks you to agree and to type keys in again;
  an install that fails puts back what it changed. The update dialog
  shows the access the new version gets and lists which settings it
  keeps, which it no longer uses (palaia deletes them) and which it would
  keep differently, in which case you reinstall instead. If an update
  does not start, the previous version runs again with exactly the rights
  and ports you approved for it. Removing an add-on also deletes the keys
  you entered for it. (#768, #946, #961)
- **An add-on install or update that fails halfway leaves nothing
  half-done.** A full disk, a stopped request or a stored key palaia
  cannot read no longer leaves a new version running that palaia still
  lists as the old one, or a container nobody installed; the previous
  version comes back with exactly the settings it ran with. An update
  that could not bring the running version back exactly (because one of
  its keys was changed since it started) is refused before anything
  changes. A key that an add-on installed by an earlier release candidate
  keeps is never overwritten or deleted by installing or removing
  another add-on. (#972)

### Fixed

- **Creating a tool set works with sign-in on.** With sign-in turned on
  (Cloud mode), creating a tool set in the dashboard or through your AI
  failed with an error. Now an AI app can sign in to a new tool set right
  away, and to the first memory's tool set without restarting palaia; a
  deleted tool set can no longer be signed in to. (#971)
- **A deleted tool set takes every key and sign-in with it, on every
  path.** Access keys, sign-ins and sign-in codes now belong to one tool
  set as it was created, not to its name: deleted in the dashboard, by
  your AI, or removed from `config.yaml`, and later created again under
  the same name, the new tool set accepts none of what was issued to the
  old one, even in the same second. Creating or deleting a tool set when
  the disk is full now says so and changes nothing, instead of leaving a
  tool set that is listed but cannot be reached. If palaia's record of
  tool sets is damaged, every app connection stays closed and the log says
  how to fix it. (#969)
- **palaia starts again after a power cut right after it was set up.** The
  keys and settings palaia writes once (the key that encrypts your saved
  passwords, the sign-in key, the default settings, the list of installed
  add-ons) are now on the disk before palaia uses them, and the installer
  writes everything it changed to the disk before it says it is done. A key
  file an earlier version left empty after such a power cut no longer keeps
  palaia from starting: palaia makes a new one, as long as nothing was saved
  with the old one. (#829)
- **A power cut right after a backup no longer costs you your backups.** A
  backup into a folder, by schedule or by `palaia backup`, is now fully on
  the disk before palaia deletes older backups to keep the number you set.
  Before, a power cut shortly after a backup could bring the new backup back
  empty while the older ones were already deleted. `palaia update
  --channel` also writes your compose file to the disk in one step, so a
  power cut can no longer leave it cut off. (#840)
- **Nobody else can read a backup while it is written.** A backup into a
  folder, by schedule or by `palaia backup`, holds every key of your palaia
  and is now readable only by you from its first byte. Before, other users
  on the machine could open it until it was complete. (#862)
- **Starting fresh keeps its backup through a power cut.** With
  `PALAIA_FRESH=1` the installer now puts the backup on the disk before it
  deletes palaia's data, and deletes nothing if that fails. Before, a power
  cut right after could leave neither palaia's data nor its backup. (#861)
- **palaia no longer uses more memory after every change to a tool set.**
  Each time a tool set was set up again (when you change it in the
  dashboard, install an add-on, or an outside server you connected goes
  offline or comes back), palaia kept the old copy of its tools in memory,
  and with **Search for tools instead of listing them** switched on, the
  whole old tool set. A palaia that runs for weeks no longer grows from
  this. (#850)
- **Adding your key no longer breaks your provider's key.** When the
  server's list of SSH keys had no line break at its end, your key was
  joined onto the last key in it, often your provider's, and that key
  stopped working. The installer and the key helpers for Mac, Linux and
  Windows now start your key on a line of its own. (#827)
- **A restart during the setup page no longer leaves port 8420 open.**
  The firewall opening for the setup page stayed for good when the server
  restarted while the page was open. The installer's next run now takes it
  out (unless a setup page is open right then), and the server check names
  it while it is there. A rule of your own for that port stays. (#828)
- **A Tailscale login can no longer join the server after the setup page
  closed.** A login started on the page and finished after the page had
  closed still added the server to that Tailscale network. Closing the page
  now ends a login that is still waiting at Tailscale. (#751)
- **The setup-key password window on KDE closes by itself after five minutes**
  on computers that have neither `zenity` nor `timeout`, and where it cannot be
  limited the password is asked in the terminal instead. (#768)

### Under the hood

- **The release build no longer hangs on the dashboard.** The dashboard is
  now built once, on the build machine, instead of a second time under
  arm64 emulation, where one release build stopped for an hour. The image
  build also fails after 30 minutes instead of running on. (#821)

## 3.0.0-rc15 — 2026-12-09 (release candidate)

Choose between releases and test versions and update palaia with one click
from the dashboard; palaia uses the AI tools on your server as its model;
an AI app you allow can manage palaia for you; and add-ons run in their own
containers, starting with a browser your AI can use. Still a pre-release —
the `:beta` channel.

### Install and update

- **Choose which updates you get.** Settings › Updates is a new area of the
  dashboard: it shows the version you're running and lets you choose
  "Releases only" (the default) or "Test versions too". With test versions,
  palaia offers whichever is newer, the newest release or the newest test
  version. The choice takes effect right away, without a restart, and
  "Check now" asks at once. Before the first release, "Releases only" says
  that there is no release yet. (#783)
- **Update with one click.** Where palaia has its small updater (servers
  set up with the `get.palaia.ai` line and the Raspberry Pi image, once the
  updater is installed), Settings › Updates shows "Update now" and follows
  the update to the end, through palaia's restart; a failed update says why
  and the old version keeps running. Other installs keep the step-by-step
  instructions. The "Update available" notice at the top of the dashboard
  links to the new page. (#783)
- **`:beta` gets releases too.** A release that is newer than the last
  test version is now also published as `:beta`, so `docker pull
  ghcr.io/byte5ai/palaia:beta` always gets the newest. (#783)
- **An update helper on your server, for the dashboard's update button.**
  The installer (`curl -fsSL https://get.palaia.ai | sh`) and the Raspberry
  Pi image now set up a small helper that installs an update when palaia's
  dashboard asks for one. It only installs a newer, published version of
  palaia, keeps your data, ports, name and cloud access, goes back to the
  version before if the new one does not start, and opens no port. A
  server set up with the installer before this release gets it when you
  run `curl -fsSL https://get.palaia.ai | sh` on it once more. A Raspberry
  Pi flashed from an earlier image does not get it that way; it comes with
  this release's Pi image. (#783)
- **"Keep it private" stays private.** Once you choose "Keep it private" on
  the setup page or install with `PALAIA_CLOUD=0`, running the installer
  again and the dashboard's update button no longer turn cloud access on;
  only `PALAIA_CLOUD=1` does. The same holds for `PALAIA_NO_AI_TOOLS=1` and
  for the user the AI tools' helper runs as. On a server installed before
  this, running the installer again keeps cloud access as it is, on or off.
  (#785)
- **The installer installs the newest release.** Without options it
  installs the newest release of palaia; while there is none yet, the
  newest test version, and it says so. `PALAIA_CHANNEL=beta` installs
  whichever is newer, the newest release or the newest test version, and
  `PALAIA_CHECK=1` names the version it would install. (#783)
- **A second container for add-ons.** Every way of installing palaia — the
  `get.palaia.ai` line, the `docker run` commands, Docker Compose,
  Synology, the Raspberry Pi image and the CasaOS, Runtipi, TrueNAS and
  Umbrel packages — now also starts `palaia-addons`, the add-on helper. It
  runs from the same image, has no network, and only starts and stops
  palaia's add-on containers when palaia asks; palaia itself still has no
  access to Docker. If you start palaia with `docker run`, that is now two
  commands (see the install guide). On Umbrel the package brings its own
  Docker for add-ons. (#784)
- **No Home Assistant package any more.** palaia's Home Assistant add-on
  package is removed. (#784)

### AI tools on your server

- **The AI tools on your server become palaia's model.** palaia can use
  Claude Code, Codex, Antigravity and Grok Build on your palaia server,
  signed in with your own plan, to file and tidy up your memory. Install
  them and sign in from **Settings › AI tools**: the dashboard runs each
  tool's official installer and its own sign-in in a terminal, with the
  link as a button and the code ready to copy. palaia never sees or stores
  those sign-ins; it only starts the signed-in tool, and checks each tool
  version before use so it can only reach your memory. A tool that cannot
  be limited this way is not offered. The installer and the Raspberry Pi
  image set up the small helper this needs (`PALAIA_NO_AI_TOOLS=1` skips
  it). (#785)
- **Or an API key, with a monthly limit.** **Settings › Model** and a new
  setup step choose the model: a signed-in tool on your server, an API key
  (Anthropic, OpenAI, Google Gemini, xAI or any OpenAI-compatible service)
  with a monthly spending limit, or no model. (#785)
- **Your inbox gets filed.** With a model chosen, the curator runs: it
  files what your AI apps captured and what an import left in the inbox,
  such as memories from chat apps, MemPalace or Mem0, with no model runner
  needed inside palaia's container. An expired sign-in or a rejected API
  key ends its pass without touching the captures. (#785)
- **Your AI app can set it up too.** An AI app allowed to manage palaia can
  install a tool, sign it in (it hands you the link and the code), sign it
  out and choose the model. Grok Build signs in from the dashboard only.
  (#785)

### Let your AI manage palaia

- **Ask your AI to run palaia.** An AI app you allow can now do what the
  dashboard does, over the connection it already uses: check for and
  install an update, switch to test versions, run a backup, change a
  setting, restart palaia, create a memory, connect a tool or an add-on,
  create or revoke an access key. Changes that are hard to undo or
  interrupt palaia come back first as a plain description of what would
  happen, so the app can check with you; a change that would cut off the
  app's own connection says so. (#792)
- **Off until you allow it, per app.** Tick *Let this app manage palaia*
  on the page where an app signs in with your account, or under *More
  options* when you create an access key, or later under AI apps › Manage
  palaia, where you also take it back. It is never ticked for you. (#792)
- **See what it did.** Settings › Activity lists every call: which app,
  what it did, with which values (secrets hidden), and how it ended.
  Guide: "Let your AI manage palaia" in the docs. (#792)

### Add-ons: a browser for your AI

- **The first official add-on: Browser.** Add-ons › Browse offers it. It
  gives your AI apps a real browser that stays signed in to your websites.
  You sign in once yourself: *Open screen* on the installed add-on shows
  the browser's screen in the dashboard, behind your dashboard sign-in, and
  you use it like any browser. A message from the screen larger than
  4 MiB closes it with a message saying why, so the screen cannot use up
  the server's memory. (#493, #807)
- **You choose which websites it may open.** All websites, or only the
  ones you list. With a list, the browser itself refuses every other site,
  also when a page tries to send data elsewhere, and this holds for you on
  the screen too. Sites that load pictures or sign-ins from other domains
  need those domains on the list. (#493)
- **What it reads is marked as somebody else's words.** Everything an
  add-on with internet access hands your AI arrives labelled as content
  written by third parties, to be treated as data and not as instructions.
  The browser does not offer the one tool that would let a page make it
  run code. (#493)
- **Add-ons that come as a container run in their own container.**
  Installing one pins it to the exact build you agreed to; it gets its own
  network and storage, publishes no port, and reaches the internet only
  with the `network` permission. Updating shows the new version and asks
  first; removing it deletes its container, network and storage. Before an
  update or removal it gets ten seconds to shut down, so the browser saves
  its sign-ins; if an update does not come up, palaia starts the previous
  version again and says so. Two add-ons can never share one storage: an
  install whose name would clash with an installed add-on is refused before
  anything starts. The network for add-ons with internet access is removed
  with the last add-on that uses it. (#784, #807, #813)
- **An add-on keeps your AI app's session.** A container add-on keeps one
  session per AI app connection, so the browser keeps its page from one
  call to the next; after the add-on restarts, the next call opens a new
  session by itself. (#797)
- **The install form explains each setting.** The line an add-on gives
  to explain a setting is now shown under it, and a setting with a
  default starts with it, so the browser's website choice is set to all
  websites until you change it. (#493)

### Fixed

- **A refused add-on setting no longer repeats your secret.** The message
  for a setting palaia could not use listed every value entered, keys and
  passwords too; it now names only the setting and what is wrong. (#807)

## 3.0.0-rc14 — 2026-12-09 (release candidate)

Bring the memory you already have into palaia, from about 25 tools and
apps, through your AI tool, the dashboard or the command line; the server
password goes into a password window; and fixes for setup, add-ons and
notes whose YAML could use up the server's memory. Still a pre-release —
the `:beta` channel.

### Import

- **Ask your AI to bring your old memory along.** Say "bring my old memory
  into palaia" (or "Hol mein altes Gedächtnis nach palaia") to any
  connected AI tool: it asks which tools held your memory, where it is and
  which palaia memory it goes into, says how to get each one out, and shows
  the preview before importing. Each memory serves this guide as the
  `import_guide` tool and the `migration_guide` resource; the new
  `palaia-migrate` skill carries the same text. The docs page "Bring your
  existing memory" lists every source with its status. (#744)
- **Setup asks about the memory you already have.** At its end, once an AI
  app has saved and found a note and your apps are connected, the setup
  guide asks once whether you keep notes or an AI memory somewhere else
  (Claude, ChatGPT, Obsidian, another memory tool). Yes: it brings it in
  with you, first a preview, then the import on your go. Not now: it tells
  you how to start it any time, by telling any AI app connected to palaia
  "bring my old memory into palaia" (German: "Hol mein altes Gedächtnis
  nach palaia"). The setup's last page in the dashboard says the same, in
  English and German. Nothing in the old tool is changed. (#745)
- **Import in the dashboard.** Memories › Import takes a zip of up to
  16 MB from another tool, lets you pick the memory and say where the files
  come from (or let palaia recognise it), and first shows what would be
  created and every file it cannot take, with the reason. Only your go
  imports; a progress count runs while it does. In English and German.
  (#739)
- **Your AI tool can import for you.** Each memory has two new tools for a
  connected AI tool: one previews an import, the other imports, in batches
  of up to 200 files and 4 MB. Both need a connection that may write; the
  preview says which memory it would write into. Sending a batch twice
  imports nothing twice. (#739)
- **`palaia import` tells where your files come from.** `palaia import
  auto` recognises which of the 25 sources a folder, a .zip or a single
  export file comes from; when the files fit two equally well, it asks you
  to name the source instead of guessing. `palaia import <source>`
  names it yourself. (#739, #743)
- **`palaia import` in the Docker install.** The deploy guide shows how to
  copy an export into the container and run the import there, for exports
  too big for the dashboard. (#739)
- **Zips with bzip2 or LZMA compression.** An import reads the files of a
  zip packed with standard compression. A file packed with bzip2 or LZMA
  is listed in the report with the fix (zip it again with standard
  compression) instead of being unpacked: a few KB of such a file could
  use up the server's memory. (#776)
- **Memories from 14 more tools.** The import reads the memory files of
  Claude Code, Codex, Gemini CLI, Cline, Cursor, OpenClaw, Hermes Agent,
  Letta and MemPalace exports, the notes of Obsidian, Logseq, Foam,
  Dendron and Joplin, and any folder of Markdown files. It knows each
  tool's layout: titles, tags, aliases and the original dates land in the
  note, links between the imported notes keep working, instruction files
  such as `CLAUDE.md` or Cursor rules become rules, Hermes and MemPalace
  files become one note per entry, and settings, persona and generated
  files are reported instead of imported. `auto` recognises the tool and
  asks when a folder fits two. (#740)
- **Bring along what claude.ai, ChatGPT and Gemini remember about you.**
  These apps give no file of their memory, so palaia gives you a prompt for
  each: paste it into a chat there and import the answer through your AI
  tool, the dashboard or `palaia import claude-ai|chatgpt|gemini-app` (or
  `auto`). Every memory lands in the inbox for the curator, with the app,
  its category and the date it was saved. Lines that are no memory are
  listed with the reason, and importing the same answer again adds
  nothing. The prompts are in the migration guide and in
  `docs/import-mappings.md`, which also says plainly that Copilot and
  Windsurf memories have no way out. (#741)
- **Bring your MemPalace knowledge graph and your Mem0 memories.**
  `palaia import mempalace` reads the facts MemPalace's own
  `mempalace_kg_timeline` tool lists; `palaia import mem0` reads what Mem0's
  own listing returns (the Python library, the platform, or `mem0 list
  --output json`). Each fact or memory lands in the inbox for the curator,
  or as notes with `--as note`; facts that are no longer true come along as
  history, and memories Mem0 replaced or let expire are left out unless you
  ask for them. Your Mem0 API key stays on your computer. Running the
  import again brings only what is new. (#742)
- **Import from Evernote, Roam Research and Notion.** `palaia import
  evernote|roam|notion` (or `auto`, or Memories › Import) reads Evernote
  `.enex` files, a Roam "Export All → JSON" and a Notion "Markdown & CSV"
  export. Notes keep their created and edited times, tags, checklists,
  tables and code; links between notes, Roam block references and Notion
  relations point at the imported notes, and Notion database properties
  become searchable fields. Attachments are not imported yet: the report
  names each one, and an Evernote note also says where one sat. For
  Bear and Apple Notes, which have no importer of their own, and for
  Logseq DB graphs and Joplin, `docs/import-mappings.md` says what to
  export. (#743)
- **Imported v2 tasks reach the curator.** A v2 task lands in the inbox as
  a capture; it now carries the capture id the curator needs, so the
  curator files it instead of skipping it. Running the import again never
  brings back a capture the curator has already filed. (#739)
- **No import into a memory palaia cannot write.** A memory made by a newer
  palaia is refused already at the preview, with what to do, instead of
  failing at the first note. (#739)

### Install

- **The server password goes into a password window.** For a server you
  log in to with a password, the setup guide starts the key step itself
  and your computer shows a palaia password window (macOS, Windows with
  Git Bash, a Linux desktop): no terminal, no Run button. If your app first
  asks whether the guide may run a command, the guide tells you to allow
  it. Cancel stops it and changes nothing. The password is used once and
  saved nowhere. Where no window can be shown, or none showed, the step
  asks in the terminal as before (`PALAIA_KEY_TERMINAL=1` skips the
  window). Windows without Git Bash still types the password at ssh's own
  prompt. (#700)
- **The password window speaks your computer's language.** When your
  computer is set to German, the key step's window, its terminal question
  and every message it prints are in German, matching the window's own
  buttons; English otherwise. (#700)
- **The setup page's address and code right away.** The setup guide no
  longer waits for the installer, which ends only once setup on that page
  is done: it tells you the address and code as soon as they appear. It
  says only what the installer reports, such as since when the page is
  ready and how long it stays open, and never "finished" before it is.
  (#733)
- **A name you gave is used.** When you already named palaia's server, for
  example as its hostname, the guide uses that name and does not ask
  again. (#733)
- **Plain words in your language.** Every message is in your language, also
  right after the guide read an English page, and asks you to click
  something without technical reasons or terms such as "fallback mode".
  (#733)
- **The final test comes back as one block.** The guide says why the test
  runs in a new chat; the test prompt ends with a short block (result,
  memory, the text saved and read back, any error) that you copy back, so
  the guide never takes it for your own words. Afterwards it offers only
  apps not connected yet: the Claude connector already covers claude.ai,
  the desktop app and the phone. (#733)
- **The setup page no longer closes on you while you use it.** It used to
  close 30 minutes after it opened, even in the middle of the Tailscale
  login, and the installer then reported a failure although the server had
  joined your private network. Now each step on the page (entering the
  code, clicking "Connect with Tailscale" or "Allow in Tailscale") gives it
  another 30 minutes, the page shows how long it stays open and warns in
  its last five minutes, and the installer checks whether the server is on
  your private network before it reports a failure: a login that finished
  just as the page closed carries on with the install. (#732)

### Add-ons

- **Browse leaves out add-ons palaia cannot run.** The public MCP registry
  lists thousands of servers, and many need something palaia cannot
  supply yet: a key in a header, or a program your server does not have.
  Browse now leaves those out, judged from the listing alone, so browsing
  contacts none of the listed servers. Whether a server wants a sign-in
  palaia cannot do yet is checked when you open it: palaia asks that one
  server (never an address inside your network), says so, and offers no
  install. A search reads further registry pages, so the list stays full.
  (#735)

### Fixed

- **The cloud check in setup speaks German too.** In the German setup,
  step 4 named each check in German, but the result under it ("sign-in
  details found for …") was still English. Each result, also the reason a
  check failed, is now in the setup's language. (#734)
- **The connect step says which app card is yours.** Every app card in
  setup step 5 says in one sentence when to pick it. With cloud access on,
  Claude says it covers the web, Claude Desktop and your phone, and the
  Claude Desktop extension says it is only needed without cloud access. The
  AI apps page says the same. (#734)
- **The connect address explains its "default".** The address for Claude
  and ChatGPT ends in `/default`, which read like the name of a memory. A
  line under it now says that "default" is palaia's default tool set, not
  a memory, and that it includes all your memories unless you change that
  under Settings › Advanced. (#734)
- **Add-ons from the public registry install again.** Their names contain
  a `/`, so opening, consenting to and installing one answered "not found";
  palaia also asked the registry for a listing at an address it no longer
  serves, and read its package fields in a spelling it does not use, so
  every npm, PyPI or NuGet listing was refused and container images were
  never recognized. (#735)
- **A note's YAML can no longer use up the server's memory.** Frontmatter
  whose YAML aliases repeat each other (`b: [*a, *a]`, `c: [*b, *b]`, …)
  unfolds from a few hundred bytes into billions of values; indexing such
  a note, or importing it, used up the server's memory. palaia now treats
  such frontmatter as broken: the note is flagged and left untouched like
  any note with broken frontmatter, and an import lists the file with the
  reason. Aliases that repeat a little still work. (#776)
- **A file-locking library the hub uses (`filelock`) is updated to 4.3.0**,
  which closes 30 security advisories published against 4.2.7.

## 3.0.0-rc13 — 2026-11-30 (release candidate)

Setup in German, palaia next to the services already on a server, and the
Claude apps and ChatGPT connect with their default settings. Still a
pre-release — the `:beta` channel.

### Install

- **palaia installs next to services that must keep running.** On a server
  that already runs other things, palaia moves aside, never they: it shares
  Docker and the server's Tailscale connection and name, adds only its own
  Serve and Funnel entries and firewall rules, and never stops, resets or
  deletes anything else. An active firewall gets palaia's own rule and no
  other change. When palaia's port is taken, the installer stops before the
  hub starts and names a free port to use (`PALAIA_INSTALL_PORT`); a rerun
  keeps the ports palaia was installed with. At the end it says whether
  the other services are as before. (#706)
- **A check before the install.** `curl -fsSL https://get.palaia.ai |
  PALAIA_CHECK=1 sh` only looks: it says what runs on the server and what
  palaia would share or change. The setup guide runs it first. (#706)
- **Update or start fresh.** When palaia is already there, the guide asks
  whether to update (keeps everything) or start fresh. `PALAIA_FRESH=1`
  backs palaia's data up to `/var/backups/palaia/` first and deletes it only
  when the backup worked. (#706)
- **You name palaia.** The guide asks once what palaia should be called in
  your network (default: palaia) and passes it as `PALAIA_TS_HOSTNAME`; the
  setup file has a line for it too. A server already on a tailnet keeps its
  name, and the guide says so instead of asking. The deploy notes say how to
  rename a server palaia joined itself, before setup has finished. (#701)
- **No more "reset Tailscale".** When Tailscale on a server has settings of
  its own, the installer and the setup page no longer suggest resetting
  them; whoever set Tailscale up connects it again with them. When port 443
  of the server's Tailscale name is taken, the cloud address ends in its
  port (`:8443`) and the installer says why. (#706)
- **The setup guide prepares the screen.** The assistant writes in your
  language in every message, asks for one action at a time, opens and
  brings to the front what you need before asking, reads the page you have
  open before describing it, and asks before anything on your server or
  tailnet goes. It checks Tailscale on your computer itself, types the
  setup code into the page's field, keeps to one address, suggests your
  usual browser with its password manager for the account step, and
  connects the Claude app with the prefilled **Add to Claude** button or
  the exact address palaia shows. (#699, #702, #704, #705)

### Fixed

- **The skill upload steps for the Claude apps name today's menu.** The
  dashboard and the docs sent you to Settings → Capabilities → Skills,
  which Claude no longer has. They now say Customize → Skills, then
  + → Create skill → Upload a skill.
- **Searching by meaning works in the Docker install.** The model palaia
  needs for it could not be downloaded in the container, because the
  download wrote to a folder the container does not allow writes to. Every
  search found notes by their words only and said so. The model now
  downloads once into palaia's data volume (`/data/models`) and loads from
  there after a restart. Outside Docker it goes to palaia's data folder
  too, instead of a temporary folder; such a hub downloads it once more.
  Backups leave the model out, since a restored hub downloads it again.
  (#698)
- **Setup speaks German.** The setup page that joins your server to your
  private network and palaia's first-run setup, up to connecting your first
  AI app, now show German or English, whichever your browser prefers
  (English for any other language). (#704)
- **The setup guide names the buttons you see in German too.** The setup
  page and palaia's setup follow your browser's language, but the
  assistant guiding you still named their buttons and steps in English. It
  now names each one as your page shows it, for example "Mit Tailscale
  verbinden" instead of "Connect with Tailscale". (#713)
- **The steps for adding palaia to Claude by hand match Claude again.**
  They sent you to Settings → Connectors, which Claude no longer has. They
  now say Customize → Connectors, then Add and Add custom connector (or
  Custom → Web), as Anthropic's help pages describe it today, and in German
  Claude's German menu names (Anpassen → Connectors, Hinzufügen). The Add
  to Claude button works as before. (#714)
- **palaia suggests a password for your account.** For browsers without a
  password manager of their own, "Create your account" has a "Suggest a
  password" button: it puts a long, easy-to-read password into both password
  fields and shows it, with a Copy button next to it. (#704)
- **Copy buttons work on the private dashboard.** Opened at its private
  address (`http://palaia/`), the dashboard said "Couldn't copy" or did
  nothing, because browsers only offer their clipboard to HTTPS pages. Every
  copy button now copies there too; where a browser refuses, the text is
  selected for you to copy. (#703, #704)
- **The Claude app and claude.ai connect with their default settings.**
  The connection address palaia shows, `…/mcp/<profile>`, answered with a
  redirect to the same address with a slash at the end. Claude's check
  stopped there ("Not found · 307"), and the Claude Desktop extension, which
  uses the same address, got no answer at all. Every MCP address now answers
  directly, with or without the slash, and the extension now reports a
  redirect instead of waiting for an answer. Signing in with Claude's
  published identity (the default) also failed, with
  `invalid_client_metadata`: Claude's identity lists one more sign-in method
  than palaia allows. palaia now accepts such an app with the two methods it
  allows and never grants it more. (#705)
- **An app stays signed in only if it asked to.** palaia let every app
  renew its sign-in, also one that registered without asking for that. It
  now does so only for an app that asks for it or names no sign-in methods
  at all. Claude, Claude Code and Codex ask for it, and the Claude Desktop
  extension names none, so they stay signed in as before; an app that did
  not ask signs in again when its access runs out (after 15 minutes by
  default). (#717)
- **Apps find palaia's sign-in details at the standard address.** An app
  that looks them up at the standard address for its connection address
  (`/.well-known/oauth-protected-resource/mcp/<profile>`), as Claude Code
  does when it starts a sign-in without palaia's first answer at hand, found
  nothing there. It then asked to sign in without saying which tool set it
  wanted, and a hub with more than one tool set refused. palaia now answers
  at that address too. (#717)
- **Claude Code connects for all your folders, and a new key works the
  first time.** The command on the connect page added palaia only for the
  folder it ran in, and running it again with a new key failed because
  palaia was already there. It now adds palaia for every folder, first
  removes an earlier palaia entry, and ends by checking the connection.
  Where palaia was added before for one folder only, the page says to paste
  the lines there once too. (#703)
- **Claude Code can sign in with your palaia account.** With cloud access
  on, the connect page offers Claude Code a browser sign-in first: paste the
  lines into a terminal, sign in and allow it, with no key to copy. The page
  says "Connected" once the sign-in is done. When Claude Code is already
  signed in, the page says since when and offers "Connect again" (for
  another computer, or after removing palaia from Claude Code) and "Sign
  out". Access keys stay the way in without cloud access. (#703)
- **One step at a time on the connect page.** Each app shows only its next
  step and one status line, "Waiting for Claude Code …" until it is
  connected. Permissions, the request to paste to the app itself, and
  replacing or revoking a key are under "More options". After you replace a
  key, the page waits for the new key instead of still calling the app
  connected. (#703)
- **ChatGPT signs in with its default settings.** Adding palaia as an app
  in ChatGPT ended at sign-in with `invalid_client_metadata`. ChatGPT's
  published identity names two ways to sign in: with a key of its own,
  which it prefers, or without one, with PKCE, the way palaia signs in
  every app. palaia looked only at the preference. It now signs ChatGPT in
  the way both support, and ChatGPT stays signed in. An app that offers
  only a key or a secret is still refused, and a sign-in request that
  sends one anyway gets `invalid_client`. Not yet checked with ChatGPT
  itself. (#726)

## 3.0.0-rc12 — 2026-11-28 (release candidate)

A shorter setup conversation with the AI assistant, a Raspberry Pi image
that starts during a release candidate, and note links that read as links.
Still a pre-release — the `:beta` channel.

### Install

- **The setup guide asks less before it installs.** It no longer asks which
  AI app you use, which ChatGPT plan you have, or Claude app versus Claude
  Code. One question is left: whether your AI apps on the internet should
  reach palaia (recommended: yes). The app the assistant runs in is
  connected first, the others are offered afterwards, and the ChatGPT plan
  is asked only when ChatGPT is connected. (#684)
- **Logging in to an existing server with a password is one line.** The
  guide shows `curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>`
  instead of several lines of shell code. It runs on your computer, asks
  for the server password once with a star per character, and saves
  nothing. The guide asks for the user name as a plain question, with
  `root` as the default, and no longer assumes `root` in its login lines.
  (#685, #686)
- **The Raspberry Pi image starts palaia during a release candidate.** The
  image ran the `stable` channel, which does not exist before 3.0.0, so a
  release candidate's image never started palaia. It now runs the channel
  of its own release, like the installer. Not yet checked on Pi hardware.
  (#668)

### Fixed

- **ChatGPT can connect from your computer over your private network.**
  The dashboard shows the shared ChatGPT desktop and Codex settings, plus a
  test prompt that keeps your access key out of chat. The ChatGPT web setup
  explains which plans can save notes. (#693)
- **A link to another note reads as a link.** In Memories, a note's text
  showed a link as it is typed, `[[Staging server]]`. It now shows the name,
  or the text the author gave it, and opens that note. A link to a note
  that does not exist yet reads as plain words. (#683)

## 3.0.0-rc11 — 2026-11-26 (release candidate)

The dashboard in a new, denser design with a command palette, and a setup
guide that does more of the install itself. Still a pre-release — the
`:beta` channel.

### Install

- **The setup guide moves the server part to an app that can run it.** A
  chat app without a shell used to leave only the provider's web console,
  where the assistant cannot follow the installer. The guide now first
  offers the Claude app's Code tab (Pro plan or higher) or Codex in the
  ChatGPT app (every plan, Free included). Both run commands on the
  person's own computer, so the assistant logs in to the server and runs
  the installer itself. The web console stays the fallback. On Windows,
  where these apps use PowerShell, the person types the server password at
  ssh's own prompt in the app's terminal. The guide also asks one question
  at a time throughout. (#653)

- **The install no longer stops when the session that started it ends.**
  It now runs on the server on its own, so a dropped connection, a closed
  window, a laptop going to sleep or an AI assistant's command timing out
  no longer leaves a half-done server. Its progress is also written to
  `/var/log/palaia-install.log`. Running the install command again while
  one is still running shows that one's progress instead of starting a
  second; a setup page left open by an earlier, stopped run is closed for a
  fresh one, and a port taken by another program is named instead of
  ending in a Python error. (#646)

- **A failed join to the private network says why.** When Tailscale cannot
  join the server, the installer now shows Tailscale's own words (any key
  masked) and names the likely cause: a server without the tun device
  Tailscale needs (common on container-based server types), Tailscale
  settings of its own that palaia leaves alone, or Tailscale's service not
  running. Before, the setup page said only that it ended without joining,
  and the key path always blamed the key. (#647)

- **A missed setup page is one restart away.** The setup guide now asks
  for the Tailscale account and app before the server is created, so the
  setup page's 30 minutes are spent on the page, not on signing up. A
  server made with the setup file runs its setup again at every start until
  it has finished once: if the page closed before anyone used it,
  restarting the server from the provider's control panel opens a fresh
  page with the same code — no terminal needed. Afterwards a restart leaves
  the server alone. (#650)

- **The assistant opens the setup pages itself when it can.** If the
  assistant can work a browser on the person's computer (the Claude app's
  built-in browser or Claude in Chrome, the ChatGPT app's built-in browser
  or its browser extension), it opens the setup page and palaia's own
  setup, reads them and fills in what is not secret: the setup code, the
  memory's name and purpose. It stops at every sign-in and password
  (Tailscale's login, palaia's password, the sign-in after the restart),
  and the person types those. It never uses a browser that runs in the
  vendor's cloud, which cannot reach the private network. Without such a
  browser it asks what the page shows, as before. (#654)

### Dashboard

- **Search and jump from the keyboard.** Ctrl+K (⌘K on a Mac) or `/` opens a
  command palette on every page: type to reach any page or Settings area,
  to connect an AI app or switch the appearance, and to find a note in any
  of your memories. The sidebar has a search field for it, the phone's top
  bar a search button. Before, the shortcut only jumped to the search box
  of one memory. A note now has its own address, so a link can open it.
  (#680)
- **A denser, calmer look.** Inter replaces Nunito Sans on every surface:
  the dashboard, setup, the installer's setup page, the sign-in page, the
  docs and the panels inside a chat. Text is 14 px, controls are 36 px
  high (44 px on a phone), and buttons have 8 px corners instead of the
  pill shape. (#642)
- **AI apps is a table.** One row per app with its state, how it connects
  and when it was last used, grouped into "In use" and "Available". A
  row opens a panel on the right with the steps to connect that app; the
  panel has its own address. Tool sets, live sessions and the memory-use
  list are tables as well. (#642, #672)
- **Settings has its own navigation.** General, Access & sign-in, Backups,
  Telegram, Advanced and About & updates sit beside the open area instead
  of in one long page. (#642)
- **The activity feed and a note's history say which AI app saved it.**
  "Claude Code CLI updated Billing service" instead of "Saved Billing
  service", and "Created by Claude Code CLI" in the history. An app that
  signs in with the owner's account instead of an access key is still
  shown without a name. (#677)
- **One click to add palaia to the Claude app.** When cloud access is on,
  the **Connect an AI app** step and the AI apps page show an **Add to
  Claude** button. It opens Claude's Add custom connector dialog with the
  name and palaia's public address already filled in; you check them and
  confirm. Copying the address by hand still works. The link carries only
  that public address, never your dashboard's.

### Fixed

- **An empty memory says it is empty.** A new memory showed "1 note"
  because its own description file was counted. The count now holds only
  your notes, and an empty memory explains how it fills. (#642)
- **A captured note reads as text.** A note an AI app captured in passing
  showed its internal markers (`[entity]`, `[raw]`, a hash). It now shows
  what was said, what it is about, why it was kept and where it came from.
  The ready-made automation for such notes is named in plain words too.
  (#677)
- **Checkboxes, radio buttons and switches can be tapped on a phone.** Each
  takes a tap in a 44 px area around it. (#642)
- **The edges of fields and buttons are easier to see.** Their border now
  reaches a contrast of 3:1 against the page in both appearances. (#642)
- **The setup guide says which ChatGPT plans can save notes.** On a ChatGPT
  plan that can only look things up, the install guide let people pick
  ChatGPT and then fail its last check. It now asks for the plan first and
  says what OpenAI's help center lists (checked 2026-11-26): Business,
  Enterprise and Edu can save; Pro can only look things up; Plus, Go and
  Free are not listed. On a look-up-only plan the last check is a lookup.
  The dashboard and the docs say the same, cite the same page, and the
  ChatGPT steps follow OpenAI's current way to add palaia (Plugins, no
  developer mode). (#648)
- **Cloud access can be turned on without a terminal on the server.** When
  the setup page did not turn on cloud access, the setup guide and the
  dashboard's cloud step offered only a command to run on the server. Both
  now also say to paste palaia's installer line into the provider's web
  console again: it keeps the data, opens only the AI connection, and fills
  in the address. If Tailscale asks for permission with a link that cannot
  be opened there, they name the two switches in Tailscale's admin console
  instead. (#649)
- **Every place the setup guide sends you to exists for this release.**
  Mac and Windows: the guide now points to the Docker Desktop command, which
  is a single line that pastes into PowerShell too. Both quick start
  commands, and the `get.palaia.ai/docker` script, pull the image channel
  that exists for the release (`beta` for a release candidate). Before, they
  pulled `stable`, which is not published before 3.0.0. NAS: the guide says
  plainly that no NAS app store lists palaia yet and recommends a rented
  server. Raspberry Pi: during a release candidate it says the Pi image does
  not work yet. From 3.0.0 on it names the image on that release's own page;
  GitHub's "latest release" is still a v2 release. (#651)

## 3.0.0-rc10 — 2026-11-14 (release candidate)

Two libraries updated for newly published advisories. Still a pre-release —
the `:beta` channel.

### Security

- **The signing library behind the Claude Desktop extension is updated.**
  `node-forge`, which palaia's image uses to sign the extension download,
  had four new published advisories. They affect parts palaia does not use
  (TLS, HTTP helpers and Ed25519 checks), so palaia was not exposed; the
  library is still updated to the fixed release 1.4.3.
- **The docs site's framework is updated.** Astro had two new published
  advisories. The docs site is plain static pages and was exposed to
  neither; it now builds with Astro 7.4.12.

## 3.0.0-rc9 — 2026-11-14 (release candidate)

Setting palaia up on an existing server without saving its password, the
whole setup guide for Claude Code, a quieter log and updated libraries.
Still a pre-release — the `:beta` channel.

### Security

- **The library behind `palaia.local` is checked like every other one.**
  The image installed python-zeroconf (and its dependency `ifaddr`)
  separately, in whatever version was newest at build time, so the release
  check's security audit never covered them. Both are now pinned in the
  lockfile and audited before every release. No known security holes were
  found in either. (#626)
- **A DNS library with a known security hole is updated.** `dnspython`,
  which arrives with the MCP library, could use up memory and CPU when
  reading a crafted DNS zone file. palaia never reads zone files, so it was
  not exposed; the library is still updated to the fixed release 2.9.2.
- **The MCP library palaia builds on is at its latest 3.x release.**
  `fastmcp` moves from 3.4.7 to 3.4.11, which closes a known security hole
  and brings the 3.x security fixes released since. The hole needed a
  feature palaia does not use, so palaia was not exposed.

### Fixed

- **The setup prompt gets the whole install guide into Claude Code.** In
  Claude Code, the prompt on the "Get palaia running" page only gave the
  assistant a summary of get.palaia.ai/skill, because its web fetch
  summarises pages; it then explained the first memory's "What it's for"
  field wrongly and asked several questions at once. The prompt now asks an
  assistant that can run commands to read the guide in full with curl. Chat
  apps without commands read it as before. (#615)

- **Setting palaia up on an existing server no longer saves its password.**
  When an AI assistant sets palaia up on a server you log in to with a
  password, the install guide now uses that password only once, to let in a
  key made just for this install, and saves it nowhere; the key is removed
  from the server when setup is done. The assistant first checks whether its
  commands really run on your computer: if it works in a sandbox, it no longer
  concludes you have no key and no longer sends you to the Terminal, but
  offers recreating an empty server with the setup file or one line for your
  provider's web console. It also asks how you log in before trying any login,
  and never guesses a user name. (#631)

- **No error in the log when an AI app ends its session.** Every time a
  connected app ended its session normally, the hub's log showed "Error in
  standalone SSE writer" with a stack trace, which made real errors harder
  to spot. That report came from the MCP library and meant nothing was
  wrong; the hub now leaves it out. (#627)

## 3.0.0-rc8 — 2026-11-02 (release candidate)

palaia opens by name, like other boxes at home do. Still a pre-release —
the `:beta` channel.

### Install

- **Open palaia by its name on your tailnet.** The installer and the setup
  page now give `http://palaia/` — the server's name on your Tailscale
  network — instead of a number like `http://100.64.0.2:8420/`, and palaia's
  first-run setup and its sign-in use that name from the start. This needs
  MagicDNS, which Tailscale turns on for new networks; without it palaia
  gives the number and says how to turn MagicDNS on. (#619)
- **One name: `palaia`.** The server joins the tailnet as `palaia`, the
  container is called `palaia`, the image is `ghcr.io/byte5ai/palaia`
  (`:beta` during the release candidates) and the command inside it is
  `palaia` — for example `docker exec palaia palaia token create`. (#619)
- **No port number on the tailnet.** Port 80 on the server's tailnet
  address now leads to palaia as well, so `http://palaia/` needs no
  `:8420`. If another program already uses port 80 there, palaia leaves it
  alone and keeps `:8420`, and says so. (#620)
- **`palaia.local` on your home network with Docker on Linux.** The
  Docker command and the Compose file run the container on the machine's
  own network, so its name announcement reaches your other devices:
  `http://palaia.local:8420/`. The announcement now uses only the machine's
  home-network addresses and picks up a network that comes up late. Docker
  Desktop on macOS and Windows keeps its own command with the published
  port; a name cannot leave its virtual machine. (#619)
- **The Raspberry Pi image answers at `http://palaia.local/`**, without a
  port, through a redirect on the Pi itself; the container is unchanged.
  If another program already uses port 80, the Pi leaves it alone and
  palaia stays on `:8420`. (#620)
- The docs give every `palaia.local` address with the port it really needs,
  and show both Docker commands. (#619)

### Security

- On the machine's own network the cloud entry stays on the machine's
  loopback address, as it already did on the tailnet path. (#619)
- Port 80 on the Pi keeps each device's own address, so the limit on
  failed sign-ins still counts per device there.
- **Every device on your tailnet keeps its own address.** After a restart or
  update of Tailscale on the server, palaia saw all tailnet devices under one
  address, so with cloud access on, ten failed sign-ins from one device locked
  every device out for up to a minute. The installer now adds a firewall rule
  of its own that keeps each device's address for palaia's ports, and loads
  it at every boot; Tailscale's own settings stay as they are. Earlier
  candidates had this too. (#621)
- **Libraries with known security holes updated.** The image shipped
  versions of `authlib`, `pyjwt`, `certifi`, `pillow`, `joserfc`,
  `dnspython`, `filelock` and `urllib3` with published high and critical
  advisories. palaia checks its tokens with `joserfc`, whose two advisories
  let a crafted token cost a lot of CPU; the forged-signature advisories are
  in `authlib` and `pyjwt`, which come with the MCP libraries. All are on
  fixed versions now, and the release check audits what the image really
  installs: before, it checked an empty list. `3.0.0-rc7` and earlier
  shipped with these versions. (#625)

## 3.0.0-rc7 — 2026-11-02 (release candidate)

The fixes from a pre-test of `rc6` (an AI assistant guiding a fresh install,
real reboots) and from an independent pre-build review. Still a
pre-release — the `:beta` channel.

### Security

- **AI apps can finish connecting.** After you signed in and clicked
  **Allow**, the browser stayed on palaia's page instead of returning to the
  Claude app, claude.ai or ChatGPT: the sign-in pages' security policy
  blocked the step back to the app. The pages now allow exactly that step,
  to the app address palaia has checked against the app's registration, and
  nothing else. (#613)
- **The curator session gets only palaia's curator tools** — no built-in
  tools, none of your Claude Code settings, no other MCP servers, a fresh
  working directory and none of the hub's `PALAIA_*` variables. A
  `config.yaml` that still spells out the old default command gets the new
  one automatically. Needs Claude Code 2.1.248 or later. (#604)
- **The curator's guards judge the note a change really lands on.** Any name
  for an inbox capture or a pending review proposal (title, alias, path,
  `memory://`, `./inbox`) is refused, and a curator edit can only add tags,
  never remove them. (#603)
- **Bad tokens no longer stall the hub.** Invalid or malformed tokens on the
  AI connection are checked off the main loop on a small bounded pool;
  strings that are not shaped like a palaia token cost no password hashing,
  and a connected app is no longer queued behind a flood of bad tokens.
  Revoking a token still applies to the very next request. (#608)
- **Only one first owner.** Two simultaneous first-run requests can no
  longer both create the owner account; one succeeds, the other gets a
  conflict, and the first owner cannot be silently replaced. (#607)
- palaia no longer reads or writes a note through a symbolic link inside a
  memory; such a path is refused before anything changes, inside or outside
  the memory. (#606)
- Node dependency advisories resolved: Astro 7.4.4 on the docs site,
  node-forge 1.4.2 in the extension tooling shipped in the image, current
  Vite, Vitest, undici and zod in the dashboard toolchain; the two
  advisories without an upstream fix are documented with their exposure in
  `docs/security/dependencies.md`. (#610)

### Install

- **palaia comes back after a reboot even when the tailnet address is
  late.** If Tailscale's control server was slow at boot, Docker could not
  start the hub and never tried again. A small boot unit now waits for the
  address, reattaches the container's network and starts it; a hub you
  stopped on purpose stays stopped. (#614)
- **The installer no longer tells you to run `tailscale up`.** Tailscale's
  own install messages stay off the screen unless that install fails; then
  its last lines are shown. A failed download of Tailscale's installer now
  stops the install with a message. (#616)

### Memories and backups

- **A backup taken while palaia writes restores a working history.** Each
  memory's git repository is archived with its references before its
  objects, and git's own maintenance lock is held while the backup reads
  it. (#605)
- **Closing a temporary memory whose files cannot be moved into the archive
  no longer drops it:** it stays registered and keeps working (tools,
  search index, file watcher) until the move succeeds. (#609)
- **A new capture about the same subject gets its own identity.** It no
  longer reuses a retired capture's name and id, so an old curated note can
  no longer pass as proof that new content was saved. (#602)

### Dashboard

- **Overview no longer reports a working search as unfinished:** the pill
  says "Search works · search index N% built", uses the right unit, and
  updates by itself until the index is built. (#612)

## 3.0.0-rc6 — 2026-10-24 (release candidate)

The fixes from an independent code review of `rc5` and from a full
installation run on a fresh server before this build. Still a pre-release —
the `:beta` channel.

### Security

- **Another site can no longer change anything in palaia through your
  browser.** Every change to the dashboard's API now has to come as JSON
  from the dashboard's own page, in every mode, also on a private hub
  without sign-in. Scripts that post to a route without a body now need
  `Content-Type: application/json`.
- **No memory no longer means no sign-in.** A hub with sign-in turned on but
  no memory yet (or after the last one was removed) still asks for the
  owner's password.
- **The cloud self-test only checks public https addresses.** It refuses
  plain http and anything that leads into a private network (except the
  Tailscale range Funnel uses), reads answers only up to a limit and stops
  after 20 seconds.
- **"Admin stays private" means it.** The self-test counts only a refusal
  as private; a redirect, a sign-in prompt or an error now fails the check.
- **Restart from the browser** accepts only the dashboard's own request.
- The session cookie keeps `Secure` behind a TLS tunnel in front of the
  private door.
- Failed sign-ins through a tunnel are counted per caller, not for everyone
  at once.

### Install

- With a key file, the installer removes the key afterwards also when run
  with `sudo` by a normal user.
- Cloud access during install is skipped, with a message, when another
  program already uses the cloud entry's port.
- Running the installer again keeps a custom data volume or folder instead
  of switching to the default.
- A firewall rule that only allows the tailnet or one address no longer
  counts as "port open" for the setup page.
- The server-creation file writes the Tailscale key only after the
  installer has downloaded, and is about 4 KB.
- The setup guide for AI assistants runs the key handoff on the server
  (`ssh root@<address> '…'`), not on your own computer.

### Dashboard and setup

- **Opening the dashboard before signing in no longer locks you out for a
  minute** in Cloud or Public mode. Only real guesses at a session count as
  failed attempts now.
- **Switch to Private keeps the dashboard sign-in** and moves signing in to
  the dashboard's private address, in Settings and in the first-run setup.
  Choosing "private" in setup after turning cloud access on turns it off.
- **The Claude Desktop extension download works in the container image**;
  it used to fail every time. On a private hub the extension connects to
  the private address. The image grows by about 167 MB for the Node runtime
  the extension builder needs.
- A private account step stays open until sign-in is really on, through the
  restart.
- Tunnel commands are always for the mode you are setting up.
- Revoking an AI app's access also stops an extension downloaded after the
  page loaded; a replaced key stays on screen if removing the old one fails.
- Backups names any memory whose folder is outside palaia's data folder and
  therefore not in the backup file.
- "Connect another AI app" and "Finish" at the end of setup work; links to a
  setup step open that step, also on a phone.
- Overview counts an AI app that signs in (no access key) as connected.
- The in-chat panels link the dashboard only where the public address
  serves it; unknown `/.well-known/` addresses answer 404.
- A cloud self-test result and a setup choice saved at the same time are
  both kept, and a self-test no longer marks an installed hub as "not set
  up".

## 3.0.0-rc5 — 2026-10-23 (release candidate)

The fixes from the first supervised installation test of `rc4`: a browser-first
install that works with the published command, cloud access for ChatGPT and
Claude with the dashboard kept private, a first-run setup that resumes and ends
at a working AI connection, and a new, simpler look. Still a pre-release — the
`:beta` channel.

### Install

- **`curl -fsSL https://get.palaia.ai | sh` works on Ubuntu again.** The
  installer is plain `sh`; under Ubuntu's `dash` it used to stop at its first
  line.
- **Join your private network in the browser.** Without a key, the installer
  starts a one-time setup page you open in your browser (protected by a
  code) and log in to Tailscale there. The page closes itself and the port
  with it.
- **Cloud access during install.** The same page offers to let ChatGPT and
  Claude reach palaia over HTTPS through Tailscale Funnel — only palaia's AI
  connection, never the dashboard. Keep it private if you prefer.
- **Keys stay out of command lines.** A Tailscale key goes in as a root-only
  file (`PALAIA_TSKEY_FILE`) that Tailscale reads itself; the installer deletes
  it afterwards.
- **"Done" means ready.** The installer and the container report success only
  when the hub's own health check answers, not when the page loads.
- Works on a server that already runs Docker or is already on your tailnet,
  and keeps an existing firewall as it is.
- The server-creation file runs the same installer.

### Cloud access

- **A separate door for the internet.** Tunnels point at palaia's cloud entry,
  which answers only the AI connection and its sign-in; the dashboard and its
  API stay on your private network. The hub keeps that door shut until you
  turn cloud access on.
- **An honest self-test.** palaia checks its own public address the way ChatGPT
  and Claude do and reports each result; a wrong tunnel, an unrelated page or
  an open dashboard fails with the fix named. A new address that does not
  answer yet is checked again by itself for a few minutes.
- **Sign-in from an empty hub works.** Turning on sign-in before your first
  memory is refused with a reason instead of stopping the hub; signing in to
  the private dashboard in Cloud mode no longer loops.
- **Restart from the browser** where palaia runs in its container.

### First-run setup

- Opens by itself until it is finished, resumes where it stands after a reload
  or restart, and ticks only what palaia really has.
- One forward order: how you'll use palaia, your first memory, your account,
  cloud access, your first AI app — no trip back to an earlier step.
- Required and optional fields are marked, with what an empty value does; the
  example text no longer names a company.
- The Claude app, claude.ai and ChatGPT are offered as cloud connectors next to
  Claude Desktop and the command-line tools.

### Look and words

- **A new, calmer design** across the dashboard, the first-run setup, the
  installer's setup page, the sign-in pages, the docs site and the panels
  palaia shows inside Claude and ChatGPT: one set of colours and type for
  light and dark, larger click targets, a visible focus ring, and status
  always as a word, never colour alone.
- **Five places in the menu.** Overview, Memories, AI apps, Add-ons
  and Automations, with everything about the server under Settings. Old
  addresses and bookmarks still lead to the right page.
- **Plain words everywhere.** Memory instead of vault, AI app instead of
  client, access key instead of token, Private / Cloud / Public with what
  each one means. Long explanations moved behind "What's included?" and
  "Advanced"; every page has one obvious next step.
- **AI apps** shows each app's status ("Connected — last request 2 min
  ago" also after a restart), lets you revoke or replace an app's access
  key, and walks you through connecting one.
- **Access & sign-in** splits the old switch in two: "Require sign-in for
  this dashboard" and "AI apps need an access key".
- **Backups** has one Download button, says plainly what the file
  contains, and shows the setting that unblocks it.

### Fixes

- **A restored backup starts again.** The databases in a backup were
  stored as owned by root; restored the documented way, palaia could not
  open them and never became ready. New backups keep the right owner, and
  the restore steps fix the owner for older ones.
- Opening the Telegram settings by their address works again: only
  `/telegram/webhook` goes to the hub, not every `/telegram` page.

### Documentation

- The setup guide for AI assistants follows the new install and setup,
  including a key handoff that never touches the chat, and the save-and-find
  check before calling setup done.
- The install page lists the first-run steps in their real order; restoring
  a backup on a server set up with `get.palaia.ai` re-runs the installer
  instead of a hand-written `docker run`.

## 3.0.0-rc4 — 2026-10-03 (release candidate)

A small release candidate on top of `rc3`: one new hint for AI tools, and
documentation that matches decisions made since. Still a pre-release — the
`:beta` channel.

### Memory & search

- **A heads-up when a note has a known problem.** The hub checks your
  memory once each time it starts. When an AI tool then reads a note that
  links to a renamed note by its old name, shares its address with another
  note, or cannot be edited because of its text encoding, the answer says so
  and names the next step. The hint is checked against the memory as it is
  now before it is shown.

### Documentation

- palaia v2 is described as retired everywhere: no new features, only
  critical fixes, v3 replaces it.
- The release checklist no longer lists an external security review or a
  recruited usability session before 3.0.0; neither was ever planned.
  Private vulnerability reporting, the channel `SECURITY.md` names, is now
  switched on.
- The Telegram connector has its own page on the docs site, and the feature
  overview covers what `rc3` added.

## 3.0.0-rc3 — 2026-09-28 (release candidate)

The third release candidate, and the first meant for a live test end to
end. Everything below is new relative to `rc2`. Still a pre-release — the
`:beta` channel, same caveats as before.

### Memory & search

- **Temporary memories for one task**: create a memory for a trip, a report
  or a migration from the Explorer, copy the notes worth keeping into an
  everyday memory when you are done, then close it. Closing archives its
  folder; nothing is deleted. The health check lists one that is overdue.
- **`memory_status`** on every connection: an AI tool can check which
  memories it may read and write, how many notes they hold and whether
  search is hybrid or full-text only, instead of guessing that its memory
  is unavailable.
- **Is your AI tool actually using it?** The Clients page shows, per tool,
  how often it looked something up and saved something over the last
  seven days, and how many of its sessions saved before looking anything
  up. Only counts are kept, and they survive a restart.
- Saving a note that closely resembles an existing one now names that note,
  so a tool can update it instead of keeping two versions.
- Notes that get recalled often rank a little higher, and that boost fades
  again when they stop being asked for.
- Every memory tool now says what it returns and how it fails.
- Home's activity list shows what changed before you opened the page, not
  only what happens afterwards.

### Backups

- **Back up on a schedule**: set `interval_hours`, and the hub writes its
  backup into every configured folder by itself. The new **Backups** screen
  lists the folders, how each last backup went, and a "Back up now" button.
- **Push a memory to a git repository** you own, for example a private
  GitHub repository: set it up on the Backups screen with an access token,
  which is stored encrypted. Only the notes go there, never keys, and the
  hub never overwrites commits it did not make.

### Telegram

- The Telegram connector now runs in the hub, and a **Telegram** screen shows
  each bot's status, where its messages go, and recent messages. Bots,
  routing rules and send permissions are set up and changed from that
  screen; changes apply without a restart.

### Installing

- A one-command installer for an existing server (`get-palaia.sh`), and a
  guided setup an AI assistant can walk you through, grounded in what this
  release actually ships.
- The unattended cloud setup file pins the `:beta` image during the release
  candidates, so pasting it no longer fails on a missing image.

### Marketplace

- Add-ons that could not be installed are no longer offered: the two
  bundled entries pointed at images that were never published.
- Servers from the official MCP registry are listed once, not once per
  published version.

### Fixes

- The hub image now contains `git`. Creating a memory failed in the
  published image without it.
- The hub image now ships the embedding backend, so search in the image
  combines keywords and meaning instead of keywords only.
- Embeddings kept working when the default model's files changed upstream
  on 2026-09-27; the vectors are unchanged.
- The running hub picks up tokens created or revoked with `palaia-hub token`
  on the command line; a revoked token used to keep working until a restart.
- Behind the image's web server, redirects and the Claude Desktop bundle's
  address keep the published port (8420).
- A token id never starts with a dash, which broke `palaia-hub token revoke`.

### Under the hood

- The web toolchain moved to Node 26, Python formatting is enforced in CI,
  and the checks `main` requires now always report.

## 3.0.0-rc2 — 2026-09-20 (release candidate)

The second release candidate. Everything below is new relative to `rc1`;
nothing already listed under `rc1` is repeated. Still a pre-release for
testing — the `:beta` channel, same caveats as `rc1`.

### Memory & search

- Search now tells you *how* it found each hit: every result carries its
  provenance (full-text / vector, or both) and a per-result `degraded` signal
  when semantic search was unavailable and the query fell back to text-only —
  so an agent can weigh the hits instead of trusting them blindly.
- Smart Nudges: short, deterministic, rule-based guidance is attached to the
  output of a successful memory tool (no extra model call) — for example, a
  note when a search ran degraded. Error results stay untouched.

### Operations

- `palaia doctor`: a whole-hub diagnose command — a check framework with real
  checks across the hub, run from the CLI, reporting problems in one place.
- Backup targets: a backup-destination abstraction with a built-in
  secret-safety invariant (a destination that isn't secret-safe is refused
  before a byte is written), plus a local-directory target end-to-end — CLI
  (`palaia-hub backup`), REST (`/api/backup/targets`), and
  `backup.target.succeeded` / `backup.target.failed` events. External and
  per-vault git-remote targets, scheduling and a dashboard panel are tracked
  as follow-ups (#438).

### Fixes

- `claude mcp get` / `claude mcp list` no longer reports "Failed to connect"
  against a working OAuth profile: the protected-resource metadata now
  advertises the gateway mount URL as its RFC 9728 `resource`, which is what
  MCP clients validate against (the `aud` audience is unchanged).
- Docs corrected: the nonexistent "recall" hook-event claim in how-it-works,
  and the plugin README's `memoryInject` default and search description.

### Under the hood

- Supply chain: v3 workflow actions pinned by commit SHA, base images pinned
  by digest, and Dependabot added to keep both current; store manifests
  (TrueNAS template library, Umbrel gallery shape) corrected.
- A preview **Telegram connector** landed in the codebase (inbound routing per
  bot/chat, outbound send tools, message-text redaction). It is **not yet
  wired into the running hub** — daemon wiring and a dashboard panel are the
  remaining work (#439) — so it does nothing in this image yet; it ships early
  so its shape can be reviewed.

## 3.0.0-rc1 — 2026-09-01 (release candidate)

The first v3 release. Everything below is new relative to v2, since this is
v3's first release candidate rather than a diff against an earlier v3 version.

### Memory

- A local-first memory vault: plain Markdown notes in a folder you own, with
  file locking, atomic writes, a live file watcher, and automatic git commits
  — every change is a real commit you can read with `git log`.
- Full-text and hybrid (text + vector) search over your notes, with an
  optional local embeddings model; search degrades cleanly to text-only if
  you skip the embeddings extra.
- A knowledge-graph layer (wikilinks, backlinks, tags) with a conformance
  test suite pinning the vault file format.
- `recall` and `write` tools any connected AI tool can call, plus graph
  traversal and assembled context for a query.
- An inbox for quick capture, and a curator that turns loose inbox notes into
  organized memory (two-tier: auto-file the obvious, ask about the rest).
- Skills that teach a connected AI tool to save and look things up on its own
  — you stop having to ask for it every time.
- Importers for existing palaia v2 vaults and basic-memory notes, so
  switching over doesn't mean starting from zero.

### Connecting your AI tools

- One MCP endpoint your AI tools connect to — Claude Code, Claude Desktop,
  Codex, Gemini/Antigravity CLI, LM Studio, claude.ai, ChatGPT, Grok, and any
  MCP-compatible tool, each with its own connect instructions.
- Sign-in with GitHub, Google, or any OIDC provider, plus a full OAuth 2.1
  authorization server (dynamic client registration, PKCE, token rotation) —
  and per-client tokens for tools that don't do OAuth.
- Three operating modes (Locked, Cloud, Open) with a setup wizard, so how far
  your memory reaches is a deliberate choice, not a default you didn't make.
- Per-client tool profiles: give your phone's AI a narrower set of tools than
  your desktop's, from one hub, no client-side config.
- A one-click Claude Desktop bundle (MCPB) — download, click, connected, no
  typing an address or pasting a token.
- A validated client integration matrix, with real bugs found and fixed along
  the way (an OAuth loopback-redirect mismatch, a scope ceiling that silently
  capped what a token could be granted).
- A scope picker when issuing a client token, so a token can be limited to
  exactly the vaults and actions that client needs, and pre-declared OAuth
  vault scopes in the hub's config so a signing-in client is offered only
  those.
- Clients that connect through sign-in now show up as connected on the
  connect page the same way token clients do.

### Marketplace & add-ons

- A one-click marketplace inside the dashboard — install a tool once, and
  every connected AI tool has it, with no per-client reconfiguration. For
  3.0.0 it browses the official MCP registry, anything you add by hand, and
  the add-ons bundled with this release; palaia publishes no curated index of
  its own yet, and the marketplace page says so rather than implying a list
  that isn't there. An operator who publishes their own signed index can
  point a hub at it (`v3/tools/README.md`).
- Support for external MCP servers and an encrypted secret store for their
  credentials.
- An SDK for third-party add-on authors, with local testing and a submission
  flow.
- An automations editor for hooking events (a new note, a recall, a message)
  to actions.

### Team: session directory & messenger

- A session directory so one AI session can discover another one already
  working on something related — by what it's doing, never a hardcoded name.
- Structured messaging between sessions, including a `handoff` message type
  that carries a reference into memory instead of duplicating the text.
- Skills that make an AI tool check its inbox and hand off work on its own,
  plus push adapters and a team observability screen showing who's doing
  what.
- Dashboard sign-in, so the admin surface itself is no longer wide open by
  default.

### Dashboard

- A setup wizard (sign-in, exposure mode, first vault), a memory explorer, a
  connect page per client, a profile editor, and three in-chat MCP Apps (hub
  status, recall explorer, review queue) so some of this never needs the
  dashboard tab open at all.

### Install & distribution

- A single Docker image (compose file, one-line `docker run`, and a
  convenience install script), advertised on the local network as
  `palaia.local`.
- Ready-to-submit packages for Umbrel, CasaOS, Runtipi, TrueNAS SCALE, and a
  Home Assistant add-on evaluation.
- A Synology walkthrough that never needs a terminal, a cloud-init file for a
  VPS install with Tailscale in front, and a Raspberry Pi appliance image
  (`.img.xz` plus checksum, built reproducibly) attached to every release.
- One-click backup from the dashboard — an archive of your vaults and
  settings — with a documented restore path.
- Release channels (`stable`/`beta`/`edge`) and an in-dashboard "update
  available" check.
- A hardening pass (non-root container, dropped capabilities, read-only
  filesystem) and an external security review brief.
- A documentation site with an onboarding page, a "your first shared memory"
  walkthrough, and a per-client connect guide, served at
  `palaia.byte5.ai/docs`.
- A migration guide and sunset timeline for palaia v2.

### Known gaps in this release candidate

See `v3/docs/client-matrix-results.md` for exactly what has and hasn't been
exercised with a real vendor account/binary — most notably: no phone/claude.ai
account, no `codex` binary, and no public tunnel in the environment these
gates were run from. None of these are protocol gaps; they're sandbox
limits, and `v3/RELEASING.md` names the owner actions that close them before
a final tag.
