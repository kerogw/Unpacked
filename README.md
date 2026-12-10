# Discord Data Viewer

> **Just want to use it?** Click **Code → Download ZIP** above, unzip it, and open **`START HERE.txt`**.
> It runs on Windows 10 or 11; that file explains the rest.
>
> This is an unofficial tool. It is not made by or affiliated with Discord.

An offline app for exploring the data package Discord sends you when you request your data
(*User Settings → Data & Privacy → Request all of my data*). It imports the ZIP once into a local
SQLite database, then opens a Discord-style web app in your browser on `127.0.0.1`.

- **100 % offline.** There are no CDNs, web fonts, analytics or telemetry. Every script and style is in `static/`,
  and the app only talks to `127.0.0.1`. The page's Content-Security-Policy blocks any other connection.
- **Read-only.** The original ZIP is never modified, moved or deleted. It is read directly and is not
  extracted. Everything the app creates lives in this folder under `data/`.
- **Standard library only.** It needs Python 3.10+ and nothing else, so there is nothing to `pip install`.

For a field-by-field description of every file in a data package, see **[SCHEMA.md](SCHEMA.md)**.

---

## Running it

1. Put your `package.zip` on the Desktop or in Downloads, or anywhere else and pick it with **Browse**.
2. Double-click **`start.bat`**.

A small window opens. It lists the packages it finds on the Desktop, in Downloads, in Documents (including
OneDrive) and in the folder above this one, together with unzipped package folders. Pick one, click **Import**,
and the viewer opens in your browser when the import is done. Next time, click **Open viewer**. Keep the window
open while you use the viewer, because closing it stops the viewer. The window also has:

- **How do I get my data?**: a short guide to requesting the package from Discord.
- **Show details**: the import log, and the reason if something went wrong.
- **Make a copy to share…**: a clean ZIP of the program to give to friends (see *Sharing the program*).
- **Delete imported data…**: removes `data/` contents (database, your names, settings). The ZIP stays as it is.

What `start.bat` does:

1. Finds Python (`py -3`, then `python`). If there is none, it offers to install Python 3.12 with `winget` and
   asks first. Otherwise it points to python.org.
2. Creates a private virtual environment in `.venv` on the first run. If the folder was copied from another PC,
   the environment is rebuilt.
3. Installs `requirements.txt`. The file is empty on purpose, so this step works offline and finishes instantly.
4. Opens the launcher window (`app/launcher.py`, Tkinter, part of the standard library). The import and the
   local server run as hidden child processes of that window.

If Tkinter is missing, which happens only if it was unticked in the Python installer, `start.bat` falls back to the
console version: it imports when needed, starts the server and opens the browser. You can also ask for the console
version with `start.bat --console`. There, close the console window or press `Ctrl+C` to stop.

The first import of a large package takes a few minutes. A package with hundreds of thousands of messages and
millions of activity events takes a few minutes and produces a database of a few GB. Later starts are instant.

### Sharing the program

Use **Make a copy to share…** in the window, or `py -m app.share [DEST.zip]`. The copy is built from an allow-list
(`app/*.py`, `static/`, the `.bat` files, the `.md` and `.txt` docs, `requirements.txt`), so it never contains
`data/` with your messages or `.venv`. Do not zip this folder by hand once you have imported something. **`START HERE.txt`** is the short guide for the people you share it with.

### Other ways to run

```bat
start.bat --console                  :: console version, no window
start.bat "D:\exports\package.zip"   :: console version with a specific package
reingest.bat                         :: rebuild the database from scratch
reingest.bat "D:\new\package.zip"    :: import a newer package
```

From a terminal in this folder:

```bat
py -m app.ingest [PACKAGE.zip | extracted-folder] [--force] [--if-needed] [--yes]
py -m app.server [--port 8765] [--no-browser]
py -m app.launcher
py -m app.share [DEST.zip]
```

### Re-importing a newer package

Pick the new package in the window and click **Import this package**, or run `reingest.bat` with the new
ZIP. The window shows when the imported data is older than the program, so you know to import again. The new database is built next to the old one
(`data/discord.db.building`) and swapped in only when it is complete. If the import fails or is cancelled,
the old data stays intact. Stop the running app before re-importing, because Windows can't replace a file that
is in use.

---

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

Your most-used reactions of the year are listed next to your words and emoji.

**Download share card** saves a PNG summary. **Story cards** draws phone-sized cards (1080 × 1920): a cover, when you
write, your words, emoji and reactions, and beyond messages. Each card can be downloaded separately. Conversation names
are left off the cards unless you tick the box. Ticking it adds a "Who I talked to most" card.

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

- **"Python was not found"**: install Python 3.10 or newer from python.org and tick *Add python.exe to PATH*.
  The Microsoft Store `python` placeholder doesn't count.
- **The window doesn't open**: run `start.bat --console`. If `data\launcher-error.log` exists, it says why.
- **The browser didn't open**: click **Open in browser**, or go to the address shown in the window, for example `http://127.0.0.1:8765/`.
  If port 8765 is busy, the next free port is used.
- **"The database is in use"**: another copy of the viewer is still running (for example a console started with
  `--console`). Close it and import again.
- **Strange characters in the console**: the launchers switch the console to UTF-8. Run them with a
  double-click rather than from an old `cmd` window that uses a different code page.

## Project layout

```
START HERE.txt             short guide for friends you share the program with
start.bat / reingest.bat   start the launcher window / re-import from the console
requirements.txt           intentionally empty: standard library only
SCHEMA.md                  what every file in the data package contains
app/
  ingest.py                ZIP → SQLite (streaming, FTS5 index, rollups, progress bar)
  server.py                local JSON API + static files (127.0.0.1 only, read-only DB)
  pkgreader.py             read a package from a ZIP or a folder, read-only
  event_labels.py          readable names and categories for event types
  textstats.py             word / emoji / phrase / link extraction
  tz.py                    the time zones you sent from (offset timeline, Windows ICU or zoneinfo)
  launcher.py              the start window: find a package, import it, open/stop the viewer
  share.py                 build a clean copy of the program to share (allow-list, never data/)
  common.py                paths, time parsing, snowflakes
static/                    the web app (plain HTML/CSS/JS, no third-party code)
data/                      created on first run: discord.db, config.json, names.json (your own names; safe to delete to start over)
```

Deleting `data/` removes everything the app has stored. The next `start.bat` imports again from the ZIP.
