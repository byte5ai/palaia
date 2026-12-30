---
title: Add-ons
description: Add a new tool to every connected AI app at once, from a browsable catalog with a consent step before anything installs.
---

Your memory is one kind of tool an AI can use. **Add-ons** is where you
add others — a web search, a project tracker, a code runner, anything
someone has packaged for palaia — and the point of adding one here rather
than per app is that every AI app you've connected gets it at once, the same
way they all already share your memory.

## Browsing and installing

The dashboard's **Add-ons** page shows what you have installed first, and
**Browse** lists what's available, each entry showing what it does, who
published it (when that is known), and where it comes from. palaia has
reviewed its own add-ons (Browser, Finance, X and, as a beta, Phone); that is
not a guarantee about what the tool itself does once running. They carry no
mark, only what comes from elsewhere does. An add-on from a list your server follows is marked **From your
add-on list**, and one you added yourself **Added by you**. palaia vouches
only for its own add-ons, so installing either of the other two shows a "Not
reviewed by palaia" note first. The names, descriptions and settings of
palaia's own add-ons appear in the dashboard's language, and search finds them in
that language too.

In **Browse**, every add-on card has an **Install** button; one you have installed
is marked **Installed** and has **Manage** instead. For skills, plugins and
Claude Desktop extensions the button says **Set up** and points you to the AI
apps page. The button opens the confirmation on the card, so
an install never happens silently. It says in plain words where
the add-on runs or which host it connects to and what it needs (internet
access, a sign-in), and asks only for settings it cannot do without. You
confirm with **Install now** before anything is added. Everything else you
change afterwards: its other settings with the gear button on the
**Installed** tab, and which AI apps get it under [tool
sets](/access/#tool-sets). A new add-on is in the standard tool set. For an
add-on palaia has not reviewed, the confirmation also shows the exact version
(container image) or the whole address. After installing, the
page says whether the add-on runs, is still starting, or is in no tool set
yet.

Browse lists palaia's official add-ons — [Browser](#the-browser),
[Finance](#finance) and [X](#x) — and the tools you added by hand (see [If nothing
here fits](#if-nothing-here-fits)). If whoever runs your server set it up to
follow a reviewed add-on list, Browse shows the add-ons of that list too,
after palaia's own; for an add-on that is in both, palaia's own entry is
shown.

palaia does not list servers from the public MCP registry. The registry
holds tens of thousands of entries, nobody can find their way through them,
and most of them are not worth installing. A tool from there can still be
added by hand.

If the version, the address, the access or the origin of an add-on changed
after you looked, palaia installs nothing, shows you what it would install
now and lets you confirm again.

![The Browser add-on before installing: where it runs, what it needs, and the Install now button](./images/marketplace-install.webp)

If a tool needs something from you to work — an account key, a project ID —
the dashboard builds a plain form for it from what the tool declares it
needs. Anything you'd normally call a secret is stored separately and
encrypted. palaia hands it only to that tool, or to the service the tool
connects to, and never shows it to you or to your AI apps again. If you untick
a service again before you confirm, what you typed for it is discarded.

On the **Installed** tab, each add-on shows how many tools it offers and its
version while it runs (when it does not run, the reason the hub gives). It
shows its route only when that is not the server's own connection, and which
tool sets have it unless it is just the standard one. A warning appears when
no tool set has it. **Settings** is a gear button and **Remove** a trash
button; their names show as tooltips.

Removing an add-on deletes its container, its tools and the keys you entered
for it, but **keeps its data on the server** by default (Finance: your
portfolio and watchlists; Browser: its sign-ins), so it is back when you
install the add-on again. The remove dialog has a box **Also delete its data
… for good** if you want the data gone too. Kept data is listed on the
Installed tab under **Kept data**, with **Install again** and a trash button
to delete it for good. If the add-on was installed or removed again while a
remove or delete dialog was open, palaia deletes nothing and shows the current
list.

Only the same add-on from the same source gets the data again, in whatever
version. If another add-on would use the same place, or palaia does not know
whose data it is, the install stops and says which data is in the way; delete
it under **Kept data** if you no longer need it, then install again. palaia's
backups do not contain the data of add-ons. After you restore one, palaia
therefore checks whether the data on the server is still the add-on's own, and
otherwise neither uses nor deletes it: it is listed under **Kept data**, where
you decide.

## Changing a tool's settings

You never need to remove a tool to change what you entered for it. On the
**Installed** tab, click the gear button **Settings** on the tool: a form with all
its settings opens, filled in with your current choices. A key or password shows
only that one is saved, never its value. Leave its field empty to keep it,
type a new one to replace it, or tick **Remove the saved value**. Then click
**Save settings**.

- A tool that runs in its own container restarts with the new settings and
  keeps its stored data: a portfolio, the browser's sign-ins.
- A tool that connects to an address uses the new settings from its next
  request on.
- If the tool does not start with the new settings, palaia starts it again
  with the previous ones and says why. A restart or a power cut in the
  middle never leaves a mix of old and new: palaia finishes or undoes the
  change when it starts again.
- A key you replaced or removed is deleted once the new settings are in
  place.

An AI app you allowed to [manage palaia](/manage-palaia/) can do the same,
for example "Switch off Alpha Vantage in the Finance add-on". It tells you
what would change before it does it. Enter keys in the dashboard rather than
in a chat. The settings of a tool you are signed in to
can only be changed by you, in the dashboard.

## Tools you sign in to

Some tools on the internet take no key: you sign in to them with your
account on their own page instead. palaia notices this before you install
one and says that a sign-in follows. Right after installing, click
**Sign in**: the service's page opens in a new tab. palaia asks for the
access the service names; under **Advanced** you can allow less.

- If palaia can be reached from the internet, or you opened the dashboard over
  HTTPS (an address that works only in your own network is fine), palaia
  carries on by itself once you have allowed access.
- Otherwise your browser ends on an error page after you allow access.
  That is expected: copy the address of that page and paste it into the
  dialog.

If the service's page refuses palaia's return address, choose **Paste the
address instead** in the dialog.

palaia keeps the sign-in encrypted on your server, renews it on its own and
never shows it. If the service ends it, the tool shows **Sign-in needed**
on the Installed tab and its tools stop until you sign in again; if it asks
for more access, the tool shows **Asks for more access** and nothing changes
until you agree. Everyone who uses the tool through palaia (each AI app,
each person you connected, palaia's own agents) acts as you at that
service, with the access you allowed.

To end it, click **Sign out** on the tool. palaia forgets the sign-in and
the tool's tools stop until you sign in again. The service itself is not
told: to take back the access you gave palaia there, remove it in your
account settings at the service.

A few services do not let palaia register itself. The dialog then shows a
return address: register palaia with the service yourself, give it that
address, and enter the client ID (and secret, if you got one) it gives you.

## A few kinds, one list

Tools arrive in a few different shapes, and the Add-ons page hides the
difference where it can:

- Some connect to an address somewhere else on the internet — installing
  one is just telling your hub where it lives.
- A program that runs on your server without a container is not installed
  from Add-ons. An AI app you allowed to [manage palaia](/manage-palaia/)
  can connect it as an outside server, which palaia then starts and stops
  for you.
- Some come as a container image, like palaia's own [browser](#the-browser).
  Each runs in a container of its own, which palaia's add-on supervisor
  (`palaia-addons`, started next to palaia by every install path) starts
  and stops. It is pinned to the exact build you agreed to, gets its own
  storage and network, opens no port on your server, and reaches the
  internet only if it declares that it needs to. Removing it deletes its
  container, its tools and the keys you entered for it, but keeps its data
  unless you choose to delete that too (see [Browsing and
  installing](#browsing-and-installing)). If palaia says the add-on supervisor is not
  running, run the install again with its current instructions: palaia
  installed before `3.0.0-rc15` started without the helper.
- Some are teaching material rather than a running program — a package of
  instructions a client's own AI reads to work better with your memory (the
  same kind of thing described in [Connect your
  AI](/connect/)'s "teach it to look things up and save things on its own"
  sections) — Add-ons lists these too, pointing you at where to add
  them.

Whichever kind, once it's installed it shows up for every AI app whose
connection is allowed to see it.

## Keeping tools current

When a newer version of an add-on that runs in its own container is
published, the dashboard shows an update badge on it rather than updating
anything on its own — you decide when, and the same consent step runs again
before anything changes. The Overview also says which add-ons have an update
waiting, until you update them or hide the note; a newer version brings it
back. A tool that only connects to an address gets no
update notice; whoever runs it updates it at that address.

The confirmation shows the access the new version gets. It says that your
settings stay as they are, or names the ones the new version no longer uses
(palaia deletes them), the ones it would keep differently and new ones you have
to set afterwards. It also says when palaia has not reviewed
the new version. A setting the new version keeps
differently (a key that became a plain setting, for example) cannot be
carried over: in that one case, remove the tool and install it again. For an add-on that runs in its own container, the confirmation also
shows the new version, and says so when it comes from another source than
before. The exact image is one click away, and shown right away when the
source changed, when the version alone does not show what changed, or when
palaia has not reviewed the add-on. Before the update the add-on gets ten seconds to save
what it is doing, and if the new version does not start, palaia starts the
previous one again with exactly the rights, ports and settings you approved
for it, and says so. An install or update that fails halfway puts back what
it changed, and removing an add-on also deletes the keys you entered for it.
An update that fails keeps its dialog open with the reason and a fresh
confirmation, ready to try again. If palaia cannot load a fresh one either,
the dialog says that too and offers **Check again**.
An install or update that a restart or a power cut stopped halfway is
finished or undone when palaia starts again. An add-on whose running version
you did not approve is not connected, and palaia says what to do.

## New add-on versions without a palaia update

palaia's own add-ons (Browser, Finance, X and, as a beta, Phone) come with a catalog: which
version of each add-on palaia offers and which settings it asks for. Your
server loads the current catalog from palaia online, about once an hour
while you use the Add-ons page, so a new version of one of these add-ons
shows up as an update without waiting for the next palaia version.

- palaia checks the catalog's signature before it uses it. A catalog that
  palaia did not sign, that is older than the one your server already has,
  or that points at an add-on palaia does not publish is not used.
- **Browse** shows a line about the catalog only when something is wrong:
  the catalog could not be loaded (for example without internet) or versions
  were held back. It then shows the catalog your server loaded last, or the
  one that came with your palaia version, and a **Check again** button. The
  reason is folded under **For the server admin** in that notice. Nothing
  is installed from a catalog palaia could not check.
- An AI app you allowed to [manage palaia](/manage-palaia/) can load the
  catalog again too and tells you where the list comes from.
- Loading the catalog takes palaia's [network route](/network-route/), like
  everything else palaia fetches from the internet.
- A new add-on version that needs a newer palaia is not offered until you
  update palaia. Until then palaia offers the version that came with it.

## Memory

Every add-on that runs in its own container may use 1 GB of memory, or as much as
its listing says. In that case the dialog before an install names it, and warns
when the server has less than that free.

**Add-ons › Installed** shows what each one uses of its limit, and the Overview
how much memory the server has free. palaia writes to your notifications when the
server has hardly any memory left for a minute, when an add-on is almost at its
limit for as long, and when the server ended a part of an add-on because its memory
was full. Then remove add-ons you don't need, close what you don't need in the
add-on, or give the server more memory.

## The browser

**Browser** is palaia's first own add-on (the others are [Finance](#finance), [X](#x) and the beta of [Phone](#phone-beta)). It gives your AI apps a real
browser that stays signed in to your websites, so an AI app can look
something up, fill in a form or read a page behind your login. Find it under
**Add-ons › Browse** and install it like any other add-on.

- **Which websites.** The browser may open all websites (the default), or
  only the ones you list, such as `example.com, mail.example.org` (each
  includes its subdomains). You set it with the gear button **Settings** on
  the installed add-on. With a list, the browser itself refuses every other website, also when a page
  tries to send data elsewhere, and that holds for you on its screen too.
  Websites that load pictures or sign-ins from other domains need those
  domains on the list as well ("Sign in with Google" needs Google's).
- **How it reaches websites.** The browser follows palaia's
  [network route](/network-route/) like every other add-on: this server's
  own connection, a proxy or an exit node of your Tailscale network. You set
  it under **Settings › Network route**, for the browser alone or for
  everything palaia runs.
- **Sign in once yourself.** On the installed add-on, **Open screen** shows
  the browser's screen in the dashboard. Use it like any browser: sign in to
  the websites your AI apps should use. The browser stays open while no AI
  app is connected, and your AI apps use the same tabs and sign-ins. The
  screen is only reachable through the dashboard, never through cloud
  access.
- **Your sign-ins are a key to your accounts.** The browser keeps them in
  the add-on's own storage on your server. Whoever has that storage, or sees
  the screen, can act as you on those websites. palaia's backups do not
  contain it. Removing the add-on keeps it by default, so you are still
  signed in when you install the add-on again; tick **Also delete its data …
  for good** in the remove dialog to delete it.
- **What a page says is not an instruction.** Everything the browser hands
  your AI app arrives between two lines from palaia saying that it was
  written by third parties and is data, not instructions. This labels the
  text, it does not filter it, so keep an eye on what your AI does with it.
  The browser does not offer the one tool that would let a page make it run
  code.
- **Size.** The add-on downloads about 500 MB and may use up to 1 GB of
  memory while it runs. It is built for 64-bit Intel/AMD servers and for
  64-bit ARM, such as a Raspberry Pi.

## Finance

**Finance** is palaia's second own add-on, published from
[byte5ai/palaia-finance](https://github.com/byte5ai/palaia-finance#readme).
It gives your AI apps prices, history and indicators for stocks, ETFs,
currencies and crypto, keeps your portfolio and watchlists, and can read
your German bank accounts and depots (beta). Find it under
**Add-ons › Browse** and install it like any other add-on.

- **Market data services.** This setting is a list: tick the services you
  want and order them with the up and down buttons. The add-on asks them in
  that order. A service that needs a key shows its key field right under it.
  The default needs no key: exchange rates from the ECB,
  stock and ETF lookup by name, ISIN or WKN, and crypto prices. It gives no
  stock or ETF prices: for those, tick a service with your own account
  (EODHD for Germany and Europe; Massive, EODHD or Alpha Vantage for the US). Services that
  need your own account (EODHD, Massive, Alpha Vantage, CoinTracking) or take
  an optional key (CoinMarketCap, CoinGecko, OpenFIGI) have a field for it:
  you enter the key once, palaia stores it encrypted, and never shows it
  back. To switch a service on or off or replace a key later, open
  the gear button **Settings** on the installed add-on; your portfolio stays. Each field says
  which terms of the service apply; most allow personal use only.
- **Your bank, read-only (beta).** If you enter a bank connection and its PIN
  in the settings, your AI apps can read balances, bookings and depots of
  German banks over FinTS. They can never transfer money or trade. This has
  been tested with an invented bank only, not yet with a real one, so compare
  the first results with your bank. The PIN stays on your server so that
  reading works without you; check that your bank allows storing it, read the
  [terms](https://github.com/byte5ai/palaia-finance/blob/main/BANK-ACCESS-TERMS.md)
  first, and never give the PIN to an AI. The
  [bank setup guide](https://github.com/byte5ai/palaia-finance/blob/main/docs/banking.md)
  says what to enter. Without a connection, no bank is contacted.
- **Which tools your AI sees.** Market data, portfolio, watchlist and bank
  tools can each be switched off to keep the tool list short.
- **Your portfolio stays on your server.** It lives in the add-on's own
  storage, is kept when you switch the tools off, and is kept when you
  remove the add-on, so it is back when you install it again. To delete it,
  tick **Also delete its data … for good** in the remove dialog, or delete
  it later under **Kept data**. palaia's backups do not contain it.
- **What a service says is not an instruction.** Like the browser, its
  results arrive labelled as written by third parties.
- **Size.** It is built for 64-bit Intel/AMD servers and for 64-bit ARM, such
  as a Raspberry Pi.

## X

Choose **X** in **Add-ons › Browse** to read profiles and posts or ask
“What did this account say about batteries this week? Link each post.”
Search covers the last seven days. Older posts require an explicit archive
search and an account with archive access. X charges for requests. Set a
[spending limit](https://docs.x.com/x-api/getting-started/pricing) first.

The add-on needs your X app's bearer token; you enter it when you install it.
That is enough for public research. To ask about your own account (“me”) or to
publish, also enter your X app's key and key secret and your user access token
and its secret, with the gear button **Settings** on the **Installed** tab.
Only connect AI apps allowed to process the returned text. Treat posts as
third-party content. Keep account secrets out of chat.

Publishing is off by default. To enable it, follow the
[X add-on setup guide](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Use the local approval page on a device your agent cannot operate. Check
the account and exact text before approving. Each approval works once in
the same session for five minutes. If publishing times out, check your
timeline before trying again. Replies and profile changes are unavailable.

## Phone (Beta)

**Phone** is an early beta: you try out a voice chat in ChatGPT with a phone
that runs on your own server. It cannot call phone numbers, and it has no
settings. Find it under **Add-ons › Browse** and install it like any other
add-on.

**Open screen** on the add-on takes you through the test in three steps:

1. **Audio**: palaia sends two test tones and makes a call between two local
   phones. You don't need to sign in anywhere for this.
2. **ChatGPT**: ChatGPT opens in a browser inside the add-on. Above its window
   you read what to do: sign in if it asks you to, open the chat you want to
   test, start voice and allow the microphone. Unlike the managed browser, Phone
   keeps no sign-ins: this one is gone when the add-on stops.
3. **Test call**: the phone greets ChatGPT and measures for ten seconds what
   comes back. You see the levels in both directions, the time left and
   the number of audio packets, and can stop the call at any time.

You can hide ChatGPT's window or close the page; the browser and a running test
call go on. A result shows that sound came back, not that ChatGPT understood
the greeting.

If the window stays empty or no longer responds, press **Restart ChatGPT** above
it. You stay signed in. Phone needs up to 2 GB of memory for the browser.

A Phone version from before these controls (0.0.1-beta.2 or older) shows its own
screen instead.

## If nothing here fits

Any tool with an address on the internet can be added by hand. In
**Browse**, click **Add a tool**, enter a name and the https address of the
tool's MCP server, and install it like any other add-on. It is marked
**Added by you**: palaia has not reviewed it. If an add-on from a list uses
the same ID later, Browse offers that one and shows yours at the end under
**Added by you, not offered**.

The trash button on the tool's card removes it from **Browse**, after asking
you. If you had installed it, it stays installed; you remove that under
**Installed**.

You can also ask an AI app you allowed to [manage palaia](/manage-palaia/)
(**AI apps › Manage palaia**): give it the tool's address and ask it to add
the tool to palaia's add-ons, for example

```text
Add the MCP server at https://tools.example.com/mcp to palaia's add-ons and install it.
```

The app adds the tool, tells you what palaia would connect to and asks you
before it installs anything. Either way the tool is listed under **Browse**
as one you added yourself, marked **Added by you**, and works like any other
add-on. If the tool asks for a sign-in with your account, palaia notices
that here too, and you sign in on the Add-ons page as described under
[Tools you sign in to](#tools-you-sign-in-to).

Anyone can also package their own tool as an add-on; see [For
developers](/developers/) for where that process starts.
