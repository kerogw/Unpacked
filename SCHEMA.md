# Discord Data Package: schema reference

This file describes the file types found in a Discord data package (`package.zip`). Field lists come from parsing every file of real packages, not from guesses, plus community notes on older formats. For the large Activity files, every line was streamed.

All example values below are made-up placeholders. Which files exist and how many records they hold differ from account to account.

Conventions used below:

* **snowflake**: a Discord 64-bit ID, as a string or an integer. The creation time is encoded in the ID: `unix_ms = (id >> 22) + 1420070400000`. The viewer uses this to work out your account creation date from your user ID.
* IDs are 64-bit and exceed JavaScript's safe integer range. The viewer stores them as TEXT and never sends them to the browser as numbers.

---

## 1. Top-level layout

| Path | Notes |
|---|---|
| `README.txt` | Plain text, **cp1252-encoded** (not UTF-8): curly quotes break a UTF-8 decode |
| `Account/` | Profile, settings, relationships, avatars, billing exports |
| `Activities/` | Embedded-app (Activities) user records |
| `Activity/` | Event logs, by far the largest folder (often several GB unpacked; it compresses about 10:1). One subfolder per data use you did not opt out of |
| `Ads/` | Ad-targeting traits and quest enrolment |
| `Messages/` | One folder per DM, group DM or server channel you wrote in, plus `index.json` |
| `Servers/` | One folder per server you were in when the package was generated, plus `index.json` |
| `Support_Tickets/` | Support ticket transcripts; often only the empty folder |

According to `README.txt`, a package can also contain `Activity/analytics/` and `Activity/modelling/`. They are absent when you opted out of those data uses. Any folder may be missing if you have no data of that type.

### Variations in older packages (from community parsers)

* Folder names may be lowercase: `account/`, `activity/`, `messages/`, `servers/`, `programs/`. The viewer matches names case-insensitively.
* Channel folders may lack the `c` prefix (`messages/123456789/`). The viewer accepts `c?<digits>`.
* Messages may be in `messages.csv` instead of `messages.json` (see §4.3).
* Old `activity/analytics` files can contain lines without `event_type`, such as `predicted_gender` and `predicted_age` records. The viewer stores these under the pseudo-type `(no event_type)` instead of dropping them.

---

## 2. Account/

### 2.1 `Account/user.json`: your account (one object)

| Field | Type | Meaning |
|---|---|---|
| `id` | snowflake | Your user ID (its embedded timestamp is your account creation time) |
| `username` | str | Current unique username, for example `someuser` |
| `global_name` | str | Display name |
| `email`, `verified`, `needs_email_verification` | str, bool, bool | Account email and its verification state |
| `phone` | str | Phone number on file (E.164) |
| `has_mobile` | bool | Has used a mobile client |
| `avatar_hash` | str | Hash of the current avatar (the file itself is `avatar.png`) |
| `premium_until` | ISO-8601 | Nitro paid-through date |
| `temp_banned_until` | ISO-8601 or null | Temporary ban expiry |
| `ip` | str | **Registration or last-known IP address** |
| `flags` | str[] | Account flags: public badges (`HYPESQUAD_ONLINE_HOUSE_1`…`_3`, `PREMIUM_EARLY_SUPPORTER`, …), which clients were used (`USED_DESKTOP_CLIENT`, `USED_WEB_CLIENT`, `USED_MOBILE_CLIENT`) and security state such as SMS two-factor backup |
| `agreements_history.terms[]`, `.privacy[]` | `{accepted_at, version}` | Each time you accepted the ToS or Privacy Policy |
| `date_of_birth` | str | Date of birth on file |
| `predicted_age`, `predicted_gender` | null or value | Discord's inferred demographics (often null) |
| `age_assurance` | `{method, vendor, verified_at, estimated_age_group, inferred_age_group}` | Age-verification state |
| `connections[]` | `{type, id, name, visibility, friend_sync, show_activity, verified, two_way_link, metadata_visibility, revoked}` | Linked third-party accounts (for example Spotify, Steam, Xbox, Twitch) |
| `relationships[]` | `{id, type, nickname, user_ignored, is_spam_request, user:{id, username, global_name, avatar, discriminator, public_flags, …}}` | Friends and blocks. `type` is `FRIEND`, `BLOCKED`, `PENDING_OUTGOING`, `PENDING_INCOMING` or `NONE`. **Used to resolve DM recipient names.** |
| `notes` | `{userId: text}` | Private notes you wrote on other users |
| `user_sessions[]` | `{id_hash, is_soft_deleted, user_data:{version, creation_time, expiration_time, approx_last_used_time, is_mfa, is_bot, client_info:{ip, os, platform}, extra_tokens}}` | Logged-in sessions (devices) |
| `guild_settings[]` | `{guild_id, muted, message_notifications, suppress_everyone, suppress_roles, mobile_push, channel_overrides[], …}` | Per-server notification settings |
| `user_activity_application_statistics[]` | `{application_id, first_played_at, last_played_at, total_duration, total_discord_sku_duration}` | **Per-game playtime totals.** `total_duration` is in seconds |
| `user_profile_metadata` | `{boosting_started_at, premium_started_at, legacy_username, widgets[], owned_badges[], …}` | Profile extras. `legacy_username` is the old `name#1234` |
| `settings.settings` | object | Client settings: `status`, `appearance` (theme, developerMode), `localization` (locale, `timezoneOffset` in minutes), `privacy`, `notifications`, `textAndImages`, `voiceAndVideo`, `guildFolders`, `audioContextSettings` (per-user volume), and more |
| `settings.frecency` | object | "Frequently/recently used" lists: favourite GIFs and stickers, `emojiFrecency`, `applicationCommandFrecency`, `guildAndChannelFrecency`, and so on |
| `current_orbs_balance` | int | Orbs (virtual currency) balance |
| `play_install_ids`, `external_friends_lists`, `friend_suggestions`, `library_applications`, `lobby_members`, `user_achievements`, `application_user_role_connections` | arrays | Usually empty |

### 2.2 Images

| File | Meaning |
|---|---|
| `Account/avatar.png` | Current avatar |
| `Account/recent_avatars/<snowflake>.png\|.jpeg` | Previously used avatars; the snowflake encodes when each was uploaded |

### 2.3 `Account/user_data_exports/<schema>/<table>.json`: self-describing tables

All of these files share one envelope:

```json
{
  "section": "Payments",
  "generated_at": "<ISO-8601 time>",
  "record_count": 3,
  "metadata": {
    "name": "Payments", "schema_name": "discord_billing",
    "schema_description": "Billing schema", "description": "table for payments",
    "columns": [ { "name": "Payment ID", "description": "" }, … ]
  },
  "records": [ { "id": "…", "created_at": "…", … } ]
}
```

`metadata.columns` gives a readable name and description for each record field, in the same order as the record keys. The viewer renders every file of this shape generically, so new tables in future packages display without code changes. Files seen so far (any of them can be missing or empty):

| File | Fields |
|---|---|
| `discord_billing/billing_profile.json` | `payment_gateways`, `payout_gateways`, `payout_gateway_statuses`, `default_payout_gateway`, `payout_account_status`, `payout_address` |
| `discord_billing/entitlements.json` | `sku_id`, `application_id`, `gifter_user_id`, `type`, `starts_at`, `ends_at`, `payment_id`, `consumed`, `subscription_id`, `subscription_plan_id`, `consumed_at`, `gifted_at`, `created_at`, `deleted_at`, `delete_reason`, `flags` |
| `discord_billing/payments.json` | `id`, `created_at`, `currency`, `sku_id`, `sku_subscription_plan_id`, `sku_price`, `payment_gateway`, `payment_gateway_payment_id`, `tax`, `tax_inclusive`, `amount` (minor units, for example 9999 = 99.99), `amount_refunded`, `status`, `payment_source{…}`, `description`, `invoice_id` |
| `discord_billing/payment_sources.json` | `id`, `type`, `user_ip`, `payment_gateway`, `payment_gateway_source_id`, `payment_gateway_customer_id`, `card_brand`, `card_last_4`, `card_expires_month/year`, `email`, `billing_address{country, name, line_1, line_2, city, state, postal_code, latitude, longitude}`, `country`, `deleted_at` |
| `discord_harvests/data_subject_access_requests.json` | `id`, `user_id`, `email`, `created_at`: every data-package request you made |
| `discord_promotions/drops_reward_codes.json` | Drops reward codes |
| `discord_promotions/quests_reward_codes.json` | Quest reward codes |
| `discord_store/wishlist_items.json` | Shop wishlist |
| `discord_virtual_currency/coin_accounts.json` | `id`, `created_at`, `owner_type`, `owner_id` (Orbs wallet) |
| `discord_virtual_currency/coin_transactions.json` | `id`, `group_id`, `account_id`, `created_at`, `event_date`, `accounting_date`, `quantity` (negative = spend), `transaction_type`, `source_coin_transaction_id`, `source_type` |

The column descriptions decode some codes:

* Payment `status`: 1 Pending, 2 Succeeded, 3 Failed, 4 Refunded, 5 Partially Refunded, 6 Voided.
* `payment_gateway`: 1 Stripe, 2 Braintree, 3 Apple, 4 Google, 5 Adyen, 6 Apple Partner, 7 Amazon, 8 Virtual Currency, 9 Apple Advanced Commerce, 10 TDS.
* Payment source `type`: 1 card, 2 paypal, 3 giropay, 4 sofort, 5 p24, 6 sepa_debit, 7 paysafecard, and so on.

The viewer applies these labels.

---

## 3. Activities/ (embedded Activities / mini-games)

| File | Shape | Meaning |
|---|---|---|
| `Activities/Activities_1/users/user.json` | `{id: uuid, username, discord_id, discriminator, avatar, premium_type, created_at: unix-seconds}` | Your user record in the Activities backend |
| `Activities/Activities_2/message.txt` | plain text | "We store an anonymous id to aid in matchmaking." |
| `Activities/Activities_2/user_data.json` | `{<activity>: {user:{state:[[op…]…], syncedState, version}, instances:{<uuid>:{guild?, channel, lastAccessed, version, state, syncedState}}}}` | Per-activity saved state, keyed by activity name. Each `instances` entry is one session, held in a voice channel (`channel`, plus `guild` when in a server). `lastAccessed` is an RFC-1123 date, for example `Mon, 06 Jan 2025 12:00:00 GMT`. `user.state` is a log of operations: `{type: "updateValue", path: "/settings/volume", value: 50}` or `{type: "pushToList", path: "/game/moves", items: ["…"]}` |

The `Activities_N` folders are numbered per backend, and their contents vary by package. The viewer walks this folder generically: a JSON file is shown as a tree or table, and text files are shown as text.

---

## 4. Messages/

### 4.1 `Messages/index.json`: channel ID to readable name

`{ "<channelId>": "<label>", … }`, one entry per channel folder. Label formats observed:

| Pattern | When |
|---|---|
| `Direct Message with <username>` | 1:1 DM, recipient still resolvable |
| `Direct Message with Unknown Participant` | 1:1 DM whose recipient is gone (deleted account) |
| `<channel name>, <server name>` | Server channel or thread you can still see. **Do not split on ", "**: thread names can contain commas, so the viewer prefers `channel.json` |
| `Unknown channel, <server name>` | Channel in a server you **left**. Only the server name survives, with no server ID |
| `Unknown channel` | Group DM with no metadata |
| `<group DM name>` | Named group DM |
| `None` (the literal string) | Unnamed group DM with metadata |

### 4.2 `Messages/c<channelId>/channel.json`

The fields present depend on how much Discord still knows about the channel:

| `type` | Keys | Notes |
|---|---|---|
| `DM` | `id, type, recipients[2]` | `recipients` = [your ID, their ID] (order varies) |
| `GROUP_DM` | `id, type, recipients[n], name?, icon_hash?` | Group DM with metadata |
| `GROUP_DM` | `id, type` | Bare: no name or recipients |
| `GUILD_TEXT` | `id, type, name, guild{id, name}` | |
| `GUILD_TEXT` | `id, type` | Bare: server left or lost access |
| `GUILD_VOICE` | `id, type, name, guild{id, name}` | Text chat inside a voice channel |
| `GUILD_VOICE` | `id, type` | Bare |
| `PUBLIC_THREAD` | `id, type, name, guild{id, name}` | Thread |

Other types the Discord API can produce, all handled generically: `GUILD_ANNOUNCEMENT`/`GUILD_NEWS`, `ANNOUNCEMENT_THREAD`, `PRIVATE_THREAD`, `GUILD_STAGE_VOICE`, `GUILD_FORUM`, `GUILD_MEDIA`.

`icon.png` or `icon.jpeg` next to `channel.json` is a group DM icon.

**Name resolution used by the viewer**, in order:

1. `channel.json` `name` and `guild.name`.
2. For DMs, the other recipient's ID looked up in `Account/user.json` relationships, else the `index.json` label (`Unknown Participant` is shown as "Unknown user · <id>").
3. For bare channels, the server name parsed from `Unknown channel, <server>`. These are grouped under **Former servers** by name, because no server ID exists.

### 4.3 `Messages/c<channelId>/messages.json` (current format)

A JSON array, **ordered newest first**:

```json
[{"ID": 1234567890123456789, "Timestamp": "2021-01-02 03:04:05",
  "Contents": "hello", "Attachments": ""}]
```

| Field | Type | Meaning |
|---|---|---|
| `ID` | **integer** snowflake | Message ID. JSON integer; Python handles it, JavaScript would round it |
| `Timestamp` | `YYYY-MM-DD HH:MM:SS` | Send time, **UTC**, second precision. Verified: it equals the snowflake time on large samples |
| `Contents` | str | Message text as sent (markdown, mentions like `<@id>`, custom emoji `<:name:id>` or `<a:name:id>`). Empty for attachment- or sticker-only messages |
| `Attachments` | str | **Space-separated** attachment URLs, or `""`. All are signed `cdn.discordapp.com/attachments/<channel>/<id>/<file>?ex=0&is=…&hm=…&uc=dp` links. `ex=0` (no expiry timestamp) and `uc=dp` (data package) mark them as package links, so unlike normal CDN links they have no expiry time. A file that was deleted on Discord still won't load. The package never contains the files themselves. |

Only messages **you** sent are included. Manually deleted messages are not.

### 4.4 `messages.csv` (older packages)

CSV with header `ID,Timestamp,Contents,Attachments`. Same meaning, but `Timestamp` includes an offset, for example `2020-05-01 12:34:56.789000+00:00` or `2020-05-01 12:34:56+00:00`. The viewer accepts both formats, plus ISO-8601 with `T`/`Z`, and normalises them to UTC.

---

## 5. Servers/

| File | Shape / meaning |
|---|---|
| `Servers/index.json` | `{ "<guildId>": "<server name>" }`: the servers you were in when the package was generated |
| `Servers/<guildId>/guild.json` | Usually just `{id, name}`. For **servers you own or manage**, the full guild object: `description, icon_hash, splash_hash, banner_hash, owner_id, region, afk_channel_id, afk_timeout, system_channel_id, verification_level, features[], default_message_notifications, mfa_level, max_members, vanity_url_code, explicit_content_filter, preferred_locale, rules_channel_id, roles{roleId:{id, name, permissions, position, color, hoist, managed, mentionable, tags?}}, data{premium_tier, profile, …}` |
| `Servers/<guildId>/audit-log.json` | Array of audit-log entries you made. Often empty (`[]`) |
| `Servers/<guildId>/channels.json` | Owned servers only. Discord channel objects: `id, type` (int: 0 text, 2 voice, 4 category, 5 announcement, 13 stage, 15 forum), `name, position, parent_id, topic, nsfw, rate_limit_per_user, permission_overwrites[], last_message_id, last_pin_timestamp, flags` |
| `Servers/<guildId>/emoji.json` | Owned servers only. `[{id, name, roles[], require_colons, managed, animated, available, user_id}]` |
| `Servers/<guildId>/emoji/<emojiId>.png\|.gif` | Custom emoji images |
| `Servers/<guildId>/webhooks.json` | Webhooks (often empty) |
| `Servers/<guildId>/icon.png` | Server icon |

**No join date is stored in `Servers/`.** The viewer takes join information from Activity events (see §7).

---

## 6. Ads/

### 6.1 `Ads/traits.json`: the ad-targeting profile (one object)

| Field | Meaning |
|---|---|
| `user_id`, `day_pt` | Whose profile, and the day it was computed (Pacific time) |
| `age_group`, `is_underage` | Inferred age bracket, such as `13-17`, `18-24` or `25-34` |
| `reg_country_code`, `reg_region`, `reg_region_code` | Registration country and region |
| `primary_platform_l30` | Platform used most in the last 30 days (`android`, `desktop`, …) |
| `settings_locale` | Client language |
| `has_active_subscription`, `subscription_premium_type`, `has_active_mobile_subscription` | Nitro status (premium type 2 = Nitro) |
| `game_ids_l30/l90/l365/l730` | Application IDs of games you played in the last 30, 90, 365 or 730 days |
| `game_names_clean_l90/l365` | Readable game names (often empty) |
| `genre_ids_l90`, `genre_names_l90`, `ml_genre_ids_v1` | Game genres, observed or ML-inferred |
| `theme_ids_l90`, `theme_names_l90` | Game themes, for example `ACTION`, `FANTASY` |
| `mobile_genre_names`, `ml_mobile_genre_names_v1` | Inferred mobile-gaming interests |
| `movie_and_tv_genre_names`, `music_and_audio_genre_names` | Inferred entertainment interests |
| `*_variant[]` | `{model_version: "lookalike_v2", traits[]}`: the same traits from an experimental look-alike model |
| `custom_audiences`, `first_party_custom_audiences`, `custom_audiences_variant` | Advertiser audience segments you are in (opaque IDs) |
| `quest_history_enrolled`, `quest_history_reward_claimed` | Quest IDs |
| `is_ivt` | Flagged as "invalid traffic" (bot-like) |
| `maid_state` | Mobile advertising ID state (for example whether a Google advertising ID is available) |
| `mobile_apps_installed`, `third_party_traits` | Third-party data (often empty) |

### 6.2 `Ads/quests_user_status.json`

Array of `{user_id, quest_id, enrolled_at, completed_at, claimed_at, claimed_tier, last_stream_heartbeat_at, stream_progress_seconds, dismissed_quest_content, progress{}, orb_quantity_claimed}`, one record per sponsored Quest shown to you. `dismissed_quest_content` is a bit-field of dismissed UI pieces.

---

## 7. Activity/ (event logs)

### 7.1 Files

`Activity/<folder>/events-YYYY-NNNNN-of-NNNNN.json`

* `<folder>` is one of `analytics`, `modelling`, `reporting` or `tns` (Trust & Safety). Analytics and Modelling are missing when you opted out of those data uses.
* `YYYY` is the **export year, not the data year**. `NNNNN-of-NNNNN` numbers the shards; large folders can have several shards, and the viewer reads all of them.
* Format: **newline-delimited JSON** (one event object per line, UTF-8). The files compress about 10:1 inside the ZIP. The ingest streams them line by line and never loads a whole file.

Each folder can be several GB unpacked for a long-lived account. Real packages parse with **no JSON errors**. A long-lived account has a few hundred distinct `event_type` values; the viewer's **Activity → Event types** page lists every type in your own package with counts and dates.

**The folders overlap.**

* Most `tns` events are the same events as in `reporting`, with the same `event_id`. Most of the overlap is `channel_opened`, `send_message`, `ack_messages` and `session_*`.
* `tns` also repeats some of its own `event_id`s.
* The viewer keeps each folder complete for its own tab, but **removes duplicates by `event_id` in every "All folders" total**. Otherwise those totals would be noticeably inflated.

Each folder serves a different purpose:

* **reporting**: long-term product reporting (whole account lifetime).
* **tns**: Trust & Safety (last 2 years, and the only folder with raw `ip`).
* **analytics**: usage analytics (opt-out).
* **modelling**: personalisation and ML features (opt-out).

### 7.2 Fields common to (almost) every event

Values are mostly **strings, even for numbers** (`"duration": "120000"`, `"channel_type": "2"`). The viewer converts them.

| Group | Fields | Meaning / notes |
|---|---|---|
| Identity | `event_type` | What happened, for example `send_message` |
| | `event_id` | Unique ID (base64) |
| | `event_source` | `client` (sent by your app) or `api` (logged server-side) |
| | `user_id` | You |
| | `domain` | Data-governance bucket: `Vault`, `Reporting`, `Tns`. **This is not the folder.** `reporting/` contains all three |
| **Time** | `timestamp` | **Double-encoded**: the value is a JSON string that itself contains quotes: `"\"2021-01-02T03:04:05Z\""`. Some values have milliseconds (`…:05.123Z`). UTC. Present on virtually every event |
| | `client_send_timestamp`, `client_track_timestamp` | Same encoding, or the literal string `"null"`. Device clock time |
| | `_ingest_ts` | `"2021-01-02 03:04:06.789 UTC"`: when Discord's pipeline received the event |
| | `_hour_utc`, `_day_utc`, `_hour_pt`, `_day_pt` | Bucketed copies (`…T12:00:00`). PT means US Pacific |
| | `day` | String counter (for example `"1500"`). **Not a calendar date**, and its epoch is undocumented. Ignored |
| **Network / location** (IP-derived) | `ip` | **Only in `tns/` events**. Absent from `reporting/` |
| | `city`, `region_code`, `country_code`, `time_zone`, `isp` | Geo-IP lookup. `city` can be the string `"null"` |
| | `dma_code` | US media-market code (rare) |
| **Device / client** | `os`, `os_version`, `os_arch`, `os_sdk_version` | `Windows`, `Mac OS X`, `Linux`, `Android`, `iOS`, `Other`, … |
| | `browser`, `browser_user_agent`, `browser_version` | `Discord Client` (desktop), `Discord Android`, `Discord iOS`, `Chrome`, `Firefox`, … |
| | `device`, `device_model`, `device_brand`, `device_manufacturer`, `device_product`, `soc_name`, `ram_size`, `max_cpu_freq`, `cpu_core_count`, `smallest_screen_width` | Hardware fingerprint (phone model codes, chipset, memory, screen size) |
| | `device_vendor_id`, `installation_id_v3`, `client_uuid`, `launch_signature` | Stable per-install or per-launch identifiers |
| | `client_version`, `client_build_number`, `native_build_number`, `release_channel` | App version and release channel (`stable`, `ptb`, `canary`, app-store builds) |
| | `client_performance_cpu`, `client_performance_memory`, `client_app_state`, `client_rtc_state`, `uptime_app`, `has_client_mods`, `theme`, `design_id` | Runtime state |
| **Locale** | `system_locale`, `detected_locale`, `chosen_locale`, `rendered_locale`, `accepted_languages[]`, `accepted_languages_weighted[]`, `primary_accepted_language` | Language settings |
| **Correlation** | `client_heartbeat_session_id`, `client_launch_id`, `load_id`, `event_sequence_number`, `cfduid`, `cfduid_signed` | Tie events of one app run or session together |
| **Context** | `guild_id`, `channel_id`, `channel_type` | Where it happened. `channel_type`: 0 text, 1 DM, 2 voice, 3 group DM, 4 category, 5 announcement, 10/11/12 threads, 13 stage, 15 forum |
| Pipeline | `freight_hostname`, `freight_id`, `_source_job_id`, `_processor_source`, `_governance_meta{analytics, personalization, reporting, safety, scoring}` | Discord-internal processing metadata |

### 7.3 Event-specific fields used by the viewer

| Area | event_type(s) | Specific fields | Viewer use |
|---|---|---|---|
| Messaging | `send_message` | `message_id, channel, channel_type, private, length, word_count, num_attachments, num_urls, ast_link_plain, ast_link_masked, mention_everyone, emoji_unicode, emoji_custom, …` | Message counts, including messages you later deleted |
| | `message_edited`, `message_deleted` | Same fields as `send_message`; `message_deleted` also has `urls[]` | Edits and deletes |
| | `add_reaction` | `message_id, emoji_name, emoji_custom, is_burst` | Reactions you added |
| | `channel_opened`, `ack_messages`, `guild_viewed` | `channel_type, channel_size_total, guild_num_channels, guild_size_total, unread_channel_ids[]` | Browsing activity |
| **Voice** | `join_voice_channel` | `channel_id, guild_id, channel_type, voice_state_count, video_enabled, game_name, game_id, rtc_connection_id` | Voice joins |
| | `leave_voice_channel` | `duration` (**milliseconds**: `1500000` is 25 minutes; sometimes missing), `max_voice_state_count, max_speaker_count, game_name, media_session_id` | **Time spent in voice** |
| | `voice_disconnect` | `duration, duration_connected_ms, duration_speaking_ms, ping_average, hostname, reason, input_device, output_device, packets_*, mos_*`, and many more | Call-quality telemetry |
| | `start_speaking`, `start_listening`, `media_session_joined`, `voice_connection_success`, `start_call`, `join_call`, `video_stream_started/_ended`, `video_input_toggled` | `share_game_name, stream_region, participant_type` | Calls and screen-shares |
| **App / sessions** | `session_start`, `session_end`, `session_start_success` | `session` (shared ID pairs a start with its end), `referrer, referring_domain, utm_*` | Session lengths |
| | `app_opened` | `opened_from` (`launcher`, …), `uri_host`, `uri_scheme`, `theme`, `load_id` | App opens |
| | `client_heartbeat` | `client_heartbeat_current_game_name/_id/_executable, is_idle, is_afk, idle_duration_ms` | **Game detected while Discord was running** |
| | `time_spent`, `time_spent_wip` | `active_minutes[], active_reasons[]` | Foreground time |
| **Games** | `application_opened` | `application_id, application_name, type` (`launch`), `location` | Game launches |
| | `application_closed` | `application_id, application_name?, activity_duration_s, total_duration_s` | **Game session length** |
| | `now_playing_card_hovered`, `open_popout`, `friends_list_*` | `games_detected[]` / `now_playing_games_detected[]` | Games **your friends** were playing when you looked |
| **Links** | (no `link_clicked` event exists) | `app_opened.uri_host`, `external_dynamic_link_received{link_type, invite_code}`, `accepted_instant_invite{invite, guild}`, `referring_domain(_current)`, `message_deleted.urls[]`, `promotion_url` | Links and referrers view |
| **Servers** | `guild_joined` | `guild_id, join_method, join_type, invite_code, guild_size, accessible_*_channels` | **Server join dates** |
| | `leave_guild`, `accepted_instant_invite`, `create_guild`, `delete_guild`, `guild_joined_pending` | `guild_id, guild_name?, invite, guild_size` | Leave and invite history |
| Social | `update_relationship` | `type` (1 friend, 2 block, 3 incoming, 4 outgoing), `is_initiator, mutual_guilds` | Friend and block changes |
| **Trust & Safety** | `message_scanned`, `image_scanned`, `explicit_media_retroactive_scan_complete`, `explicit_media_redactable_messages_loaded` | `message_id, num_of_explicit_attachments` | Automated content scanning |
| | `hide_suspended_user_content` | `message_id, message_timestamp, classifications` (JSON string list), `hidden` | Content hidden by safety systems |
| | `message_reported`, `user_remediation_action`, `block_user_confirmed`, `safety_warning_viewed`, `captcha_served`, `moderation_action` | `report_sub_type, action, captcha_service, action_type` | Reports, blocks, safety warnings |
| **Ads & quests** | `ad_request_user_traits` | `game_ids_l30…l730, genre_ids_l90, theme_ids_l90, visible_guild_ids[], custom_audiences, request_os` | **The ad-targeting profile sent with each ad request** |
| | `ad_decision_*`, `ads_auction_participant`, `client_ad_heartbeat` | `decision_stage, result` (`NO_SERVE`, …), `stage_reason` (`DROPS_OPTED_OUT`, …) | Ad decisions |
| | `quest_*` | `quest_id, result, failing_traits[]` | Quest targeting |
| Experiments | `experiment_user_triggered(_fallback/_ignored)`, `experiment_guild_triggered*` | `name, bucket, revision, population` | A/B experiments you were placed in |
| Account / billing | `login_successful`, `login_attempted`, `register`, `verify_account`, `claim_account`, `user_fingerprinted`, `payment_*`, `gift_code_*`, `data_request_*`, `email_sent` | `login_method, mfa_method, is_new_user, email_domain` | Account history |

### 7.4 Timestamp parsing rule used by the ingest

1. Take `timestamp`, strip whitespace and surrounding `"`, and parse it as ISO-8601 (with or without fractional seconds, `Z` or an offset).
2. If that is missing or equals `null`, try `client_track_timestamp`, then `client_send_timestamp`, then `_ingest_ts` (`"YYYY-MM-DD HH:MM:SS[.fff] UTC"`), then `_hour_utc`/`_day_utc`.
3. If none of these parse, store the event with an empty timestamp and count it in the ingest report.

---

## Appendix A: event types

`app/event_labels.py` has readable labels and categories for about 150 common `event_type` values and generates labels for the rest. The set of event types differs per account and changes as Discord adds features, so this file does not list them. The viewer's **Activity → Event types** page shows every type in your own package, with counts, first and last dates, and the fields each type carries.

---

## 8. Support_Tickets/

Often empty (only the directory entry). In packages that have tickets, this folder holds one folder per ticket with a JSON transcript. The viewer lists any JSON or text files it finds.
