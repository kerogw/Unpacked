# Unpacked

**See your Discord data without giving it to anyone.** Unpacked opens the data package Discord sends you
and shows your messages, a year in review and what Discord logged about you. It runs on your own computer:
nothing is uploaded, there is no account, and it never asks for your Discord login.

> Unofficial. Unpacked is not made by or affiliated with Discord.

![Year in review, with made-up demo data](docs/img/year-in-review.png)

## Download

- **Windows 10 / 11**: download **`Unpacked-…-windows.zip`** from [Releases](../../releases/latest), unzip it,
  and double-click **`start.bat`**. Python is included, so there is nothing else to install.
- **Mac / Linux**: download **`Unpacked-…-source.zip`** from [Releases](../../releases/latest) (or *Code → Download ZIP*).
  You need Python 3.10 or newer. Double-click `start.command` (Mac) or run `./start.sh` (Linux).

A page opens in your browser. It finds your package on the Desktop or in Downloads and imports it.
No package yet? Click **Try the demo** to look around with made-up data while you wait for Discord's e-mail.
**[`START HERE.txt`](START%20HERE.txt)** is the short guide for friends.

Only download Unpacked from this page. Each release lists SHA-256 checksums of its files.

## Why Unpacked

- **Discord's Checkpoint showed you nothing?** Discord only makes its yearly recap if
  *Use data to personalize my Discord experience* was on. Your messages are in your data package either way,
  so Unpacked's **Year in review** works for every year, whatever your settings were. It also tells you which
  activity logs Discord left out and why, instead of showing a misleading 0.
- **No website to trust.** Unpacked runs from files on your disk. You can read every line, and it works with the
  internet unplugged. The page itself blocks every connection except to your own computer.
- **Built for big packages.** It imports the package once into a local database (a few minutes for a
  multi-GB package), and after that every page is instant: a full chat reader, full-text search,
  stats, every activity log, and *What Discord knows*.
- **Safe to share.** Year-in-review pictures leave out names of people and chats unless you tick the box.
  The program can make a copy of itself for a friend that never contains your data.

### How it compares

There are other good tools for Discord data packages. This is how the approaches differ:

| | Unpacked | Browser-based viewers | Server-based services |
|---|---|---|---|
| Where your data is processed | On your computer, by a program you downloaded | In your browser, by code the website serves on each visit | On the service's server (uploaded, usually encrypted) |
| Works with the internet off | Yes | Depends on the site | No |
| You need to trust | This code, which you can read | The site, every time you open it | The service and its servers |
| Setup | Download and unzip | None | An app or account |
| Large packages | Imported once into a database | Limited by browser memory | Handled by the server |

## Check it yourself

You don't have to take this page's word for any of it:

1. **Unplug the internet** (or turn off Wi-Fi) after starting Unpacked. Everything keeps working.
2. **Look at the rules the page runs under.** Every response carries the header
   `Content-Security-Policy: default-src 'self'; connect-src 'self'; …`, so the page can only talk to your own computer.
   You can see it in your browser's developer tools (F12 → Network).
3. **No dependencies.** It uses only Python's standard library: [`requirements.txt`](requirements.txt) is empty on
   purpose, and [`static/`](static/) contains no third-party code. The whole program is about 10,000 lines.
4. **No login or token.** Search the code: nothing asks for, reads or stores a Discord token, and nothing
   connects to Discord. The only link to Discord's servers is an attachment you click yourself.
5. **The server only listens on `127.0.0.1`**, rejects requests from other websites, and opens your data read-only.
   See [SECURITY.md](SECURITY.md).
6. **The tests run in public.** For every change, GitHub runs them on Windows, macOS and Linux with made-up demo data
   ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)); the results are in the *Actions* tab.

## FAQ

**Can this get my account banned, or steal it?** Unpacked never asks for your password or token and never
talks to Discord. It only reads the file Discord sent you.

**Why did Discord's Checkpoint show me no recap?** It needs *Use data to personalize my Discord experience* to
have been on during the year. When it's off, your package has no `Activity/modelling` folder, and Discord kept no
data to build a recap from. Turning it on now only affects the future. Your messages are always in the package.

**Why do some numbers say "not in your package"?** Turning off *Use data to improve Discord* or the
personalisation setting makes Discord leave those logs out. Unpacked uses what's there (the Reporting and
Trust & Safety logs Discord keeps anyway) and tells you what's missing.

**Where is my data stored? How do I delete it?** In the `data` folder inside the Unpacked folder. *Setup & data →
Delete imported data* removes it. Your package ZIP is never changed.

**Can I post my year in review?** Yes: *Download share card* and *Story cards* make pictures on your computer.
Names of people and chats are left out unless you tick the box; check your top words before you post.

**Windows says "Windows protected your PC".** That appears for any downloaded script. Click *More info → Run anyway*,
but only for a copy you downloaded from this page.

**My package is in another language.** That works: translated folder names (like `Compte/` for `Account/`) are recognised.

## Screenshots

All screenshots show made-up demo data.

| | |
|---|---|
| ![Overview](docs/img/overview.png) | ![Chat reader](docs/img/chat-reader.png) |
| ![What Discord knows](docs/img/what-discord-knows.png) | ![Setup](docs/img/setup.png) |

---

## Running it

`start.bat` (Windows), `start.command` (Mac) or `start.sh` (Linux) starts a small local web server and opens
`http://127.0.0.1:8765/` in your browser. Keep the window open while you use Unpacked; closing it (or *Setup & data →
Stop Unpacked*) stops it. Starting it again while it runs just opens the browser again.

What `start.bat` does:

1. Uses the Python in `runtime\` if the download has one (the Windows release does). Otherwise it looks for an installed
   Python 3.10+ (`py -3`, then `python`), and if there is none it offers to install Python 3.12 with `winget`, asking first.
2. Runs `python -m app.server`. With nothing imported, the page opens on **Setup & data**.

The setup page lists the packages it finds on the Desktop, in Downloads, in Documents (including OneDrive) and in the
folder above Unpacked, together with unzipped package folders. You can also paste a path. It checks there is enough
disk space and warns if Unpacked sits in a folder that OneDrive, Dropbox or Google Drive syncs, because the imported
copy of your messages would then be uploaded.

The first import of a large package takes a few minutes. A package with hundreds of thousands of messages and millions of
activity events produces a database of a few GB. The new database is built next to the old one
(`data/discord.db.building`) and swapped in only when it is complete, so a failed or cancelled import leaves your
earlier import as it was.

### From a terminal

```bat
py -m app.server [--port 8765] [--no-browser]          :: the app
py -m app.ingest [PACKAGE.zip | folder] [--force]       :: import in the console
py -m app.demo [OUT.zip]                                :: write the made-up demo package
py -m app.share [DEST.zip]                              :: a copy of the program for a friend (never your data)
start.bat "D:\exports\package.zip"                      :: import that package first, then start
```

### Sharing the program

Use *Setup & data → Download a copy to share*, or `py -m app.share`. The copy is built from an allow-list
(`app/*.py`, `static/`, the start scripts and the docs), so it never contains `data/` with your messages. Do not zip
the folder by hand once you have imported something.

## What each view shows

Every chart has **Table**, **CSV** and **PNG** buttons, and every table has a **CSV** button. Most numbers are links:
click a bar, a day or a row to see the messages or events behind it.

**Blurred values.** Personal values are blurred wherever they appear, so screenshots are safe to share. That covers
e-mail, phone, birthday, account flags, IP addresses, cities, card details and addresses. Click a value, or tab to it
and press Enter, to reveal it; click again to blur it. Pages with blurred values have an **Unblur all** button at the
top right. Leaving the page blurs everything again. CSV exports always contain the real values.

**Times are shown as you saw them.** Discord logs the time zone of your device with most activity events, including
every message you send. Hours, days, streaks, heatmaps and the calendar use the time zone each message was sent from,
with daylight saving, so a message you sent at 9 pm while travelling counts as 9 pm. Most messages match their own log
entry. The rest use the nearest logged time zone. The rules come from Windows' built-in ICU (Windows 10 version 1903 or
newer), so nothing is installed. Without time zones in the package, the app uses this PC's time zone. The sidebar of
**Overview** shows which one is in use.

**Focus mode.** Press **F** to hide the sidebars, and press F or Esc to show them again.

**Hover help.** Terms that aren't obvious have a small ⓘ icon, or a dotted underline on chips and tabs. Hover one,
tab to it with the keyboard, or click it to see a short explanation and where it comes from. Examples include the
Analytics, Modelling, Reporting and Trust & Safety folders, badges, Orbs, Quests, Nitro, boosting, two-factor,
connections, ad traits and server settings. The explanations live in `static/js/glossary.js` and follow these
official Discord pages (December 2026). They are stored in the app; nothing is fetched while you use it.

- Discord Help Center: [Your Discord Data Package](https://support.discord.com/hc/en-us/articles/360004957991),
  [Data Used to Improve Discord](https://support.discord.com/hc/en-us/articles/21864805694999),
  [Data Used to Personalize Discord](https://support.discord.com/hc/en-us/articles/21865322754327),
  [Data Used for Sponsored Content](https://support.discord.com/hc/en-us/articles/22225542459415),
  [Profile Badges 101](https://support.discord.com/hc/en-us/articles/360035962891),
  [Discord Orbs FAQ](https://support.discord.com/hc/en-us/articles/30593690165783),
  [Server Boosting FAQ](https://support.discord.com/hc/en-us/articles/360028038352),
  [Setting up Multi-Factor Authentication](https://support.discord.com/hc/en-us/articles/219576828),
  [Where can I find my User/Server/Message ID?](https://support.discord.com/hc/en-us/articles/206346498),
  [Listening Along with Spotify](https://support.discord.com/hc/en-us/articles/115003966072),
  [New Usernames & Display Names](https://support.discord.com/hc/en-us/articles/12620128861463),
  [Activity Sharing on Discord FAQ](https://support.discord.com/hc/en-us/articles/7931156448919),
  [Using Apps on Discord](https://support.discord.com/hc/en-us/articles/21334461140375),
  [Go Live and Screen Share](https://support.discord.com/hc/en-us/articles/360040816151),
  [Account Caps, Server Caps, and More](https://support.discord.com/hc/en-us/articles/33694251638295)
- Discord Developer Docs: [User](https://docs.discord.com/developers/resources/user),
  [Guild](https://docs.discord.com/developers/resources/guild),
  [Entitlement](https://docs.discord.com/developers/resources/entitlement),
  [Stage Instance](https://docs.discord.com/developers/resources/stage-instance),
  [Activities](https://docs.discord.com/developers/activities/overview),
  [Managing Relationships](https://docs.discord.com/developers/discord-social-sdk/development-guides/managing-relationships)
- Discord: [Privacy Policy](https://discord.com/privacy), [Nitro](https://discord.com/nitro), [Quests FAQ](https://discord.com/ads/quests-faq)

Discord doesn't document some fields, such as "implicit" relationships, the payment status codes and some ad traits.
For those, the tooltip says the explanation comes from this viewer, not from Discord.

### Overview
- Your profile, account creation date and account age. The profile card is safe to screenshot: it shows only the
  badges Discord shows publicly (HypeSquad house, Early Supporter…). Security details such as your two-factor
  method, phone or e-mail status and time zone are only on **What Discord knows**, blurred.
- Totals: messages, DMs, group DMs, servers (current and former), first and last message, average length.
- **Highlights**, detected automatically. Each one opens the matching messages:
  - your busiest day and month, and unusually busy months
  - your longest streak and your longest break
  - the most intense conversation day, your first and longest message
  - your night-owl score, your top word and your top emoji
- **Habits**: facts with ratios, each linked to its messages or events. For example, the share of your messages you
  edited or deleted, one emoji every N messages, your go-to reaction, mentions and @everyone pings, and DMs to friends
  versus everyone else. It also shows messages per day with your closest DM, slash commands, notifications clicked,
  images saved, Nitro promotions shown and app crashes.
- Messages per month, your top conversations, and package size by folder.
- **Parsing report**: anything the import could not read, plus missing folders.

### Messages
- **Sidebar**: every DM, group DM and server channel, with real names. It has a filter box.
- **Reader**: a chat-style view with infinite scrolling in both directions.
  - Messages are grouped by day and time, with basic Discord formatting: code, bold, italic, spoilers, quotes.
  - Mentions are resolved to names.
  - You can jump to a date, or to your first or latest message.
  - **TXT** and **HTML** download the whole conversation as a readable text file, or as one HTML file that opens offline
    in any browser. The HTML file has no scripts and loads nothing.
  - **Rename** (DMs and group DMs) gives a person or group a name of your own, which helps with "Unknown user". Names are
    saved in `data/names.json` on this PC, and the app uses them everywhere.
  - Attachments are shown as links. See [Limitations](#limitations).
- **Search**: full-text search over all your messages (SQLite FTS5).
  - Filters: where (DM, group DM or server), one server, one conversation, a date range, and with or without attachments.
  - Query syntax: words, `"exact phrase"`, `prefix*`, `OR` and `NOT`.
  - Filters typed into the box, as in Discord: `in:general`, `in:"a long name"`, `server:name`, `mentions:name`,
    `has:image|video|audio|file|link|mention|emoji`, `before:2024-05-01`, `after:2024`, `during:2023-07`, and
    `is:dm|group|server`. Click the box or type `in:` for suggestions. Arrow keys and Tab pick one.
  - **Matches over time** and **Where you said it**: how often your search matched, per month and per conversation.
  - Click a result to open it in context.
  - **CSV** exports every match.
- **Stats** (all filters apply):
  - Totals: active days, average and median length, words, attachments and links.
  - Your longest and current streaks, and your busiest day.
  - Messages over time by day, week, month or year, plus an hour × weekday heatmap.
  - An **activity calendar** with one square per day. Click a day to read it.
  - Top conversations, DMs, servers and group DMs.
  - Top words, emoji, and 2- and 3-word phrases, the websites you linked, and the message-length distribution.
  - Nothing is censored: swear words and slurs are counted and shown like any other word, here, in search and in
    the reader. The only words left out of the top-words list are grammar fillers ("the", "and", "it's"…), links,
    mentions and code.
- **Attachments**: every file you uploaded, grouped by type (images, videos, audio, documents…), with a filter by name.
  Each file links to its message.
- **Compare periods**: two date ranges side by side. It shows messages, active days, average length, attachments,
  streaks and the top conversations for each range.

### Year in review
A "Wrapped"-style recap for each calendar year. It covers:
- messages and the change from the year before, active days and your longest streak
- your busiest month, day, weekday and hour
- the people you talked to most, plus your words and emoji
- new conversations, servers joined and servers left
- voice hours, calls, streams, reactions and app opens, and your most-seen game
- your first message of the year

Your most-used reactions of the year are listed next to your words and emoji. It works for every year in your
package, whether or not Discord made you a Checkpoint. Numbers that need a log Discord left out of your package
show "not in your package" instead of 0, and a card explains which setting caused it.

**Download share card** saves a PNG summary. **Story cards** draws phone-sized cards (1080 × 1920): a cover, when you
write, your words, emoji and reactions, and beyond messages. Each card can be downloaded separately. Three boxes
decide what goes on them: names of people and chats (off by default; ticking it adds a "Who I talked to most" card),
your top words (on; turn it off if they're private), and a small "Made offline with Unpacked" line (on).

### Activity
These are Discord's event logs from `Activity/`. The folder tabs at the top switch between **All**, **Analytics**,
**Modelling**, **Reporting** and **Trust & Safety**. A tab is greyed out when its folder is not in your package.
**All** counts an event that appears in several folders once.

- **Overview**:
  - totals and highlights (app opens, reactions, calls, streams, Spotify listen-alongs, edits, deletions, payments…)
  - your most-used reactions
  - events over time and an hour × weekday heatmap
  - events by category and the most frequent events
  - the folders table
- **Event types**: every `event_type` with a readable label, category, count, active days and first and last date.
  Click one to see a timeline, which fields the event contains, and the most common values of each field.
- **All events**: a drill-down table, filterable by type, category, dates, server, channel, IP, device and more.
  Click a row to see the **raw JSON** of that event. CSV export covers up to 200,000 rows.
- **Voice**: time in voice, joins, typical and longest sessions, calls, hours over time, when you join, and voice
  time per server and per channel.
- **App & sessions**: app opens, how the app was opened, sessions and their length, and clients.
- **Games**:
  - games Discord detected (rich-presence heartbeats), games launched and closed sessions
  - lifetime playtime from your account
  - a timeline for each game
- **Links & invites**: links that opened Discord, deep links, invites you accepted and referring sites.
  Discord does not log a generic "link clicked" event.
- **What Discord knows**, the privacy view:
  - Facts on your account record: e-mail, phone, birthday, time zone, the inferred age or gender, every account flag,
    and a **Security** group (e-mail verified, phone on file, text-message two-factor).
    All values are blurred until you click them.
  - Logged-in sessions (IP and two-factor login blurred) and connected accounts.
  - Every IP, city, country, provider, device, OS, client and app version Discord recorded, shown as a value
    table, the top values per month and the distinct count per month. IP addresses and cities are blurred, including
    the chart of top values.
  - Click a value to list the events that were recorded with it.

### Servers
- Every server in the package: owned, current and former. For each server it shows your messages, the channels you
  posted in, join and leave dates and the join method (from the activity logs), voice hours and activity events.
- **Detail page** for each server:
  - your messages per month, your channels, and the join and leave history
  - for servers you own: the exported details, channels and emoji

### Activities & Ads
- **Ad targeting**: every trait in `Ads/traits.json`, grouped and explained. This covers your inferred age group,
  registration country, platform, games and genres used for targeting, interest labels and advertiser audiences.
  Game ids without a name are flagged.
- **Quests & ad events**: Quests history, and how often ads were requested, decided and shown, according to the logs.
- **Activities (apps)**: the embedded apps you used, their sessions and their saved state.

### Account
- Profile, avatars, public badges and the terms you agreed to (safe to screenshot, like the Overview card).
- **Friends & blocked**: every relationship, with your notes and how many messages you sent each person.
- Lifetime **playtime** per game.
- **Billing & records**: payments, which add up to a "spent" total by currency, entitlements, virtual currency and data requests.
- **Settings**: the raw JSON.
- **Raw files**: any JSON or text document from the package.

---

## Limitations

These come from what Discord puts in the package, not from the app.

- **Only your own messages.** The package doesn't contain what other people wrote, their reactions or reply chains.
  That rules out social graphs, reply flows and profiles of other people.
- **Attachments are links, not files.** Messages point to `cdn.discordapp.com`. Package links have no expiry date
  set, but a file that was deleted on Discord won't open. The app never loads them by itself. They open only when
  you click one.
- **Unnamed people.** A DM whose partner isn't in your relationships or in `Messages/index.json` appears as
  "Unknown user · id". Use **Rename** in the conversation to name them yourself. The app never looks names up online.
- **Packages in other languages.** Discord translates some folder names (a French package has `Compte/` for
  `Account/`). The import recognises those folders by their contents. The parsing report lists what was mapped.
- **Former servers.** After you leave a server, Discord keeps only its name for your messages. Those servers
  appear with a `former:` key and no id.
- **Opted-out logs.** If you turned off a data use, Discord omits that folder from the package, for example
  "Use data to improve Discord" omits `Activity/analytics/`. The app marks such folders as absent.
- **Event names are internal.** Readable labels for about 150 common events are in `app/event_labels.py`.
  The rest are generated from the name.

## Troubleshooting

- **"Python was not found"**: use the Windows download from [Releases](../../releases/latest), which has Python inside,
  or install Python 3.10+ from python.org and tick *Add python.exe to PATH*. The Microsoft Store `python` placeholder doesn't count.
- **The browser didn't open**: open the address shown in the window, for example `http://127.0.0.1:8765/`.
  If port 8765 is busy, the next free port is used.
- **"The database is in use"**: another program has `data\discord.db` open. Close other copies of Unpacked and import again.
- **The import stopped**: *Show details* on the setup page has the log. Your earlier import, if any, is unchanged.

## Reporting problems

Open an issue, but **never attach your package, your `data` folder, or screenshots that show your messages**.
Describe what happened, or reproduce it with the demo data. Security problems: see [SECURITY.md](SECURITY.md).

## For developers

```
START HERE.txt             short guide for friends
start.bat / .command / .sh start Unpacked (Windows / Mac / Linux)
requirements.txt           intentionally empty: standard library only
SCHEMA.md                  what every file in the data package contains
CHANGELOG.md               what changed in each version
app/
  server.py                local JSON API + static files (127.0.0.1 only, read-only DB)
  setup.py                 setup page backend: find packages, run the import, delete data, share copies
  ingest.py                ZIP → SQLite (streaming, FTS5 index, rollups, progress)
  demo.py                  the made-up demo package (also used by the tests)
  pkgreader.py             read a package from a ZIP or a folder, read-only
  event_labels.py          readable names and categories for event types
  textstats.py             word / emoji / phrase / link extraction
  tz.py                    the time zones you sent from (Windows ICU or zoneinfo)
  share.py                 copies for friends and release downloads (allow-list, never data/)
  common.py                paths, time parsing, snowflakes, versions
static/                    the web app (plain HTML/CSS/JS, no third-party code)
tests/                     unit tests on the demo data; ui_check.py clicks through every page in headless Chrome/Edge
.github/                   issue templates and the test workflow (Windows, macOS, Linux)
data/                      created on first run: your imported data (never committed)
```

```bat
py -m unittest discover -s tests -t .      :: unit tests (demo data only)
py tests\ui_check.py [--shots DIR]          :: every page in a headless browser
py -m app.share --release python-3.x.y-embed-amd64.zip   :: dist\ release ZIPs + SHA256SUMS.txt
```

The database layout has its own version (`DB_SCHEMA` in `app/common.py`). Bump it only when an older database can't be
served any more; other updates don't make people import again.

## License

MIT. See [LICENSE](LICENSE). "Discord" is a trademark of Discord Inc.; Unpacked is an independent project.
