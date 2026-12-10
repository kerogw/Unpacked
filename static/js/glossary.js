// Hover explanations for Discord terms that are not obvious. Wording follows Discord's own help
// center and developer docs (researched December 2026); each entry names its source. Entries marked
// "viewer" explain how this app reads the package, where Discord publishes no definition.
// Text only: these strings are shown with textContent, never as HTML.

export const SOURCES = {
  package: ['Discord Help Center: Your Discord Data Package', 'https://support.discord.com/hc/en-us/articles/360004957991'],
  improve: ['Discord Help Center: Data Used to Improve Discord', 'https://support.discord.com/hc/en-us/articles/21864805694999'],
  personalize: ['Discord Help Center: Data Used to Personalize Discord', 'https://support.discord.com/hc/en-us/articles/21865322754327'],
  sponsored: ['Discord Help Center: Data Used for Sponsored Content', 'https://support.discord.com/hc/en-us/articles/22225542459415'],
  privacy: ['Discord Privacy Policy', 'https://discord.com/privacy'],
  user: ['Discord Developer Docs: User resource', 'https://docs.discord.com/developers/resources/user'],
  guild: ['Discord Developer Docs: Guild resource', 'https://docs.discord.com/developers/resources/guild'],
  reference: ['Discord Developer Docs: API Reference', 'https://docs.discord.com/developers/reference'],
  relations: ['Discord Developer Docs: Managing Relationships', 'https://docs.discord.com/developers/discord-social-sdk/development-guides/managing-relationships'],
  entitlement: ['Discord Developer Docs: Entitlement resource', 'https://docs.discord.com/developers/resources/entitlement'],
  stage: ['Discord Developer Docs: Stage Instance resource', 'https://docs.discord.com/developers/resources/stage-instance'],
  activitiesdev: ['Discord Developer Docs: Activities overview', 'https://docs.discord.com/developers/activities/overview'],
  badges: ['Discord Help Center: Profile Badges 101', 'https://support.discord.com/hc/en-us/articles/360035962891'],
  orbs: ['Discord Help Center: Discord Orbs FAQ', 'https://support.discord.com/hc/en-us/articles/30593690165783'],
  quests: ['Discord: Quests FAQ', 'https://discord.com/ads/quests-faq'],
  nitro: ['Discord: Nitro', 'https://discord.com/nitro'],
  boost: ['Discord Help Center: Server Boosting FAQ', 'https://support.discord.com/hc/en-us/articles/360028038352'],
  mfa: ['Discord Help Center: Setting up Multi-Factor Authentication', 'https://support.discord.com/hc/en-us/articles/219576828'],
  ids: ['Discord Help Center: Where can I find my User/Server/Message ID?', 'https://support.discord.com/hc/en-us/articles/206346498'],
  spotify: ['Discord Help Center: Listening Along with Spotify', 'https://support.discord.com/hc/en-us/articles/115003966072'],
  usernames: ['Discord Help Center: New Usernames & Display Names', 'https://support.discord.com/hc/en-us/articles/12620128861463'],
  sharing: ['Discord Help Center: Activity Sharing on Discord FAQ', 'https://support.discord.com/hc/en-us/articles/7931156448919'],
  apps: ['Discord Help Center: Using Apps on Discord', 'https://support.discord.com/hc/en-us/articles/21334461140375'],
  golive: ['Discord Help Center: Go Live and Screen Share', 'https://support.discord.com/hc/en-us/articles/360040816151'],
  caps: ['Discord Help Center: Account Caps, Server Caps, and More', 'https://support.discord.com/hc/en-us/articles/33694251638295'],
  viewer: ['How this viewer reads your package (not a Discord definition)', null],
  adind: ['Advertising-industry term; Discord does not define it', null],
};

/** key -> [text, source key or keys] */
export const GLOSSARY = {
  // ---- package folders -------------------------------------------------------------------------
  'folder.Account': ['Your account record: profile, connected accounts, active sessions with IP addresses, friends and block list, and account settings.', 'package'],
  'folder.Activity': ['Logs of actions you took on Discord, split into up to four folders that Discord keeps for different purposes.', 'package'],
  'folder.Messages': ['Every message you sent, per channel: when it was sent, the text, and a CDN link to any files. Messages you deleted, and messages from other people, are not included.', 'package'],
  'folder.Servers': ['Servers you were a member of when you requested the package. Servers you own come with a full export (channels, emoji, settings).', 'package'],
  'folder.Activities': ['Data saved by Activities, the apps and games you ran inside Discord.', ['apps', 'viewer']],
  'folder.Ads': ['Your ad-targeting profile (traits Discord computed about you) and your Quests history.', ['sponsored', 'viewer']],
  'folder.Support_Tickets': ['Tickets you opened with Discord support.', 'viewer'],

  // ---- Activity sub-folders ----------------------------------------------------------------------
  'src.all': ['Events from every Activity folder together. Discord stores many events in more than one folder; this view counts each one once.', 'viewer'],
  'src.analytics': ['A record of your actions within Discord, used to improve it (for example search relevance). Controlled by "Use data to improve Discord" in Data & Privacy settings; turning it off stops new collection.', ['package', 'improve']],
  'src.modelling': ['Data used to tailor parts of Discord to you, like the Games tab. Controlled by "Use data to personalize my Discord experience" in Data & Privacy settings.', ['package', 'personalize']],
  'src.reporting': ['Data Discord uses to operate its business, such as messages sent or your Nitro subscription.', 'package'],
  'src.tns': ['Trust & Safety: data used for safety purposes. Discord keeps it for up to 2 years.', 'package'],

  // ---- profile and account -----------------------------------------------------------------------
  'nitro': ['Discord\'s paid membership. It unlocks perks across Discord that end when the subscription ends. Tiers: Nitro, Nitro Basic, and the retired Nitro Classic.', ['nitro', 'user']],
  'boost': ['Boosting supports a server: enough boosts unlock perks for all its members, such as better stream quality. A Nitro subscription includes 2 boosts, kept while it is active.', ['boost', 'nitro']],
  'orbs': ['Virtual rewards you earn mainly by completing Quests, spent in the Orbs Shop (for example on Nitro credit or cosmetics). They have no cash value and cannot be bought, gifted or transferred.', 'orbs'],
  'quests': ['A sponsored ad format: complete a task, such as playing or streaming a game or watching a video, to earn a reward like an in-game item, an avatar decoration or Orbs.', ['quests', 'orbs']],
  'legacy_username': ['Your old Name#1234 username from before Discord moved to unique usernames. The Legacy Username badge shows it on your profile; you can turn the badge off in Profiles settings.', 'usernames'],
  'display_name': ['Your display name (global_name) is what people see; your username is your unique @handle. By default the display name was your old username without the #number.', ['usernames', 'user']],
  'user_id': ['Your permanent account number, a "snowflake". It never changes, is unique across Discord, and encodes the moment the account was created.', ['reference', 'ids']],
  'devmode': ['An Advanced setting that adds "Copy ID" to menus, so you can copy user, server, channel and message IDs.', 'ids'],
  'badges_owned': ['Collectible badges in your profile metadata (for example Quest or Orbs badges). The package stores only a type number for each, not its name.', ['badges', 'viewer']],
  'notes': ['Private notes you wrote on other people\'s profiles. Only you can see them.', 'viewer'],
  'guild_settings': ['Your preferences for each server, such as notification and mute settings.', 'viewer'],
  'agreements': ['The versions of Discord\'s Terms of Service and Privacy Policy you accepted, and when.', 'viewer'],
  'status': ['The online status you picked: online, idle, do not disturb or invisible.', 'viewer'],

  // ---- public profile badges (user flags) --------------------------------------------------------
  'flag.STAFF': ['Discord Staff: a Discord employee.', ['user', 'badges']],
  'flag.PARTNER': ['Partnered Server Owner: owner of a server in Discord\'s Partner Program, which is closed to new applications. Legacy badge.', ['user', 'badges']],
  'flag.HYPESQUAD': ['HypeSquad Events member. Legacy badge.', ['user', 'badges']],
  'flag.HYPESQUAD_ONLINE_HOUSE_1': ['Member of HypeSquad House Bravery, one of three houses picked through the HypeSquad quiz. Legacy badge.', ['user', 'badges']],
  'flag.HYPESQUAD_ONLINE_HOUSE_2': ['Member of HypeSquad House Brilliance, one of three houses picked through the HypeSquad quiz. Legacy badge.', ['user', 'badges']],
  'flag.HYPESQUAD_ONLINE_HOUSE_3': ['Member of HypeSquad House Balance, one of three houses picked through the HypeSquad quiz. Legacy badge.', ['user', 'badges']],
  'flag.BUG_HUNTER_LEVEL_1': ['Bug Hunter: an active member of Discord\'s Bug Hunter community.', ['user', 'badges']],
  'flag.BUG_HUNTER_LEVEL_2': ['Golden Bug Hunter: the highest Bug Hunter level.', ['user', 'badges']],
  'flag.PREMIUM_EARLY_SUPPORTER': ['Early Supporter: bought Nitro before 10 October 2018. It can no longer be earned.', ['user', 'badges']],
  'flag.VERIFIED_DEVELOPER': ['Early Verified Bot Developer: verified a bot early on in Discord\'s bot verification.', 'user'],
  'flag.CERTIFIED_MODERATOR': ['Moderator Programs Alumni: took part in Discord\'s moderator programs before 1 December 2022. It can no longer be earned.', ['user', 'badges']],
  'flag.ACTIVE_DEVELOPER': ['Active Developer: owned an app with recently used commands. Discord has retired this badge.', 'badges'],

  // ---- security and stored facts (What Discord knows) --------------------------------------------
  'sec.mfa_sms': ['SMS backup lets you receive a two-factor login code by text message. It can only be turned on after two-factor (MFA) is set up. Security note (not from Discord): text messages can be hijacked by SIM swapping, so keep this private.', 'mfa'],
  'sec.verified': ['Whether you confirmed your e-mail address. Servers with verification level Low or higher require it.', 'guild'],
  'sec.phone': ['Whether a phone number is on the account. Servers with the highest verification level require a verified phone.', 'guild'],
  'sec.session_mfa': ['Whether this login was completed with a two-factor code.', 'viewer'],
  'sec.banned': ['If set, the date until which the account was temporarily banned.', 'viewer'],
  'facts.flags': ['Internal account flags. Most are housekeeping (which apps you used, Nitro eligibility). MFA_SMS means SMS backup for two-factor is on.', ['user', 'viewer']],
  'facts.email': ['The e-mail address on your account. Discord sends the data package there.', 'package'],
  'facts.ip': ['The IP address stored on your account record. Discord uses your IP address and limited device information to work out which region you are in.', 'privacy'],
  'facts.inferred': ['Discord\'s estimate, not something you entered. Discord may also receive general demographic information about you from third parties.', ['privacy', 'sponsored']],
  'facts.age_assurance': ['Results of age checks. Discord uses age signals, such as your age or age category, to decide which experiences apply to you.', 'privacy'],
  'facts.maid': ['MAID is the mobile advertising ID your phone gives to apps. This trait records whether Discord has one for you.', 'adind'],
  'facts.ivt': ['Invalid traffic (IVT): ad activity that looks automated or fraudulent. Discord uses data to prevent ad fraud.', ['adind', 'privacy']],
  'facts.timezone': ['The time zone your Discord app reported, synced to your account. It hints at where you live.', 'viewer'],
  'facts.locale': ['The language your Discord app uses.', 'viewer'],
  'session.expires': ['When this login expires unless the device uses it again.', 'viewer'],
  'conn.visibility': ['Whether the connection is visible to everyone on your profile, or only to you.', 'user'],
  'conn.show_activity': ['Whether activities from this connection (for example what you are playing or listening to) appear in your status.', 'user'],
  'conn.verified': ['Whether the connection is verified.', 'user'],
  'conn.revoked': ['Whether the connection has been revoked.', 'user'],

  // ---- privacy dimensions --------------------------------------------------------------------------
  'dim.ip': ['IP addresses recorded with your activity events. Discord uses IP addresses and limited device information to work out which region you are in.', 'privacy'],
  'dim.geo': ['Estimated from the IP address of each event, not from GPS.', ['privacy', 'viewer']],
  'dim.isp': ['Your internet provider, looked up from the IP address.', 'viewer'],
  'dim.device': ['Discord\'s internal code for the device model, mostly phones and tablets.', 'viewer'],
  'dim.release_channel': ['Which build of the app sent the event: stable, PTB (public test build) or Canary (early test build).', 'viewer'],
  'dim.client_version': ['The Discord app version that sent the event.', 'viewer'],

  // ---- conversations -------------------------------------------------------------------------------
  'dm': ['Direct message: a private one-to-one conversation.', 'viewer'],
  'group_dm': ['A private group chat outside any server, for up to 10 people including you.', 'caps'],
  'unknown_dm': ['The package has no name for this person: their name appears nowhere in your data (they may have deleted their account).', 'viewer'],
  'attachments': ['Attachments are not in the package. Each one is a link to Discord\'s CDN, so files that were deleted will not open.', ['package', 'viewer']],

  // ---- servers ---------------------------------------------------------------------------------------
  'server.former': ['Servers you have left. The package lists only servers you were in when you requested it, so former servers are known from your old messages and keep only a name.', ['package', 'viewer']],
  'server.owner': ['Servers you own. Discord exports their channels, emoji and settings in full.', 'package'],
  'guild.verification_level': ['What members must have before they can talk: 0 nothing, 1 a verified e-mail, 2 an account older than 5 minutes, 3 membership longer than 10 minutes, 4 a verified phone number.', 'guild'],
  'guild.explicit_content_filter': ['Whose media Discord scans for explicit content: 0 nobody, 1 members without roles, 2 all members.', 'guild'],
  'guild.mfa_level': ['1 means moderators must have two-factor authentication turned on to take moderation actions.', 'guild'],
  'guild.vanity_url_code': ['The server\'s custom invite code (discord.gg/…).', 'guild'],
  'guild.premium_tier': ['Server Boost level, 0 to 3. Each level unlocks more perks.', ['guild', 'boost']],
  'guild.default_message_notifications': ['Default notifications for members: 0 all messages, 1 only @mentions.', 'guild'],
  'guild.features': ['Features turned on for the server. COMMUNITY enables the welcome screen, membership screening, stage channels and discovery; DISCOVERABLE means it is listed in Server Discovery.', 'guild'],

  // ---- relationships -------------------------------------------------------------------------------
  'rel.FRIEND': ['People who accepted your friend request, or whose request you accepted. Discord allows up to 1,000 friends.', 'relations'],
  'rel.BLOCKED': ['People you blocked. Blocking removes any friendship and cancels pending friend requests in both directions.', 'relations'],
  'rel.PENDING_INCOMING': ['Friend requests sent to you that you have not answered.', 'relations'],
  'rel.PENDING_OUTGOING': ['Friend requests you sent that are still waiting.', 'relations'],
  'rel.NONE': ['People Discord links to your account without a friend request ("implicit" relationships). Discord does not document how they are chosen.', 'viewer'],

  // ---- activity ----------------------------------------------------------------------------------------
  'time.sender': ['Hours and days are counted in the time zone your device was set to when you sent each message or used Discord, as Discord logged it with your activity events. Travel and daylight saving are handled: a message you sent at 9 pm abroad counts as 9 pm. Where nothing was logged, the nearest logged time zone is used.', 'viewer'],
  'time.pc': ['Your package has no time zones in its activity logs (or this PC has no time-zone rules), so times use this PC\'s current time zone.', 'viewer'],
  'act.unique': ['Discord stores many events in more than one Activity folder. This count includes each event once.', 'viewer'],
  'act.event_type': ['Discord\'s internal name for the event. The readable labels and categories are this viewer\'s.', 'viewer'],
  'voice.time': ['Added up from voice-disconnect events, which record how long you were connected.', 'viewer'],
  'golive': ['Go Live streams a game or your screen to a voice channel or call. Up to 50 people can share video or their screen at once.', 'golive'],
  'stage': ['Stage channels host live audio events with speakers and an audience.', 'stage'],
  'spotify': ['Listen Along lets friends with Spotify Premium listen to what you are playing, in sync.', 'spotify'],
  'games.detected': ['Games Discord\'s game detection saw running on your computer. You can turn detection off per game under User Settings > Games & Apps > Registered Games.', 'sharing'],
  'games.lifetime': ['Lifetime playtime per game, stored on your account record (user_activity_application_statistics).', 'viewer'],
  'links': ['Links that opened Discord, invites and referring sites. Discord does not log clicks on ordinary links.', 'viewer'],
  'activities': ['Activities are interactive apps (games, quizzes, whiteboards) that open in a window inside Discord, in chats or voice calls. Using one is like visiting a website outside Discord.', ['apps', 'activitiesdev']],

  // ---- ads -------------------------------------------------------------------------------------------
  'ads.traits': ['Discord computed this profile to choose ads and Quests for you. You can turn off personalization from your Discord activity and from third-party data in Sponsored Content settings; you will still see sponsored content, just not personalized.', 'sponsored'],
  'ads.audience': ['Advertiser audiences your account was matched to.', 'viewer'],

  // ---- billing -------------------------------------------------------------------------------------
  'billing.spent': ['Completed payments minus refunds, per currency.', 'viewer'],
  'billing.status': ['Payment status codes: 0 pending, 1 completed, 2 failed, 3 reversed, 4 refunded, 5 canceled.', 'viewer'],
  'billing.entitlement': ['An entitlement means you or a server has access to a premium offering, such as Nitro, a gift or an in-app purchase.', 'entitlement'],
};
