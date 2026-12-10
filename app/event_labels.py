"""Readable labels and categories for Discord activity event types.

Every event_type gets a label: explicit ones below for names that are cryptic,
otherwise an automatic one ("guild_joined" -> "Server joined"). Categories come
from explicit entries first, then from name rules, so event types that appear in
future packages are still grouped sensibly.
"""
from __future__ import annotations

import re

CATEGORIES = [
    "Messaging", "Voice & video", "App & sessions", "Navigation & UI", "Servers & invites",
    "Social", "Games & Activities", "Ads & Quests", "Trust & Safety", "Account & security",
    "Payments & Nitro", "Experiments", "Notifications", "Performance & telemetry", "Other",
]

# event_type -> (label, category, description)
EXPLICIT: dict[str, tuple[str, str, str]] = {
    "send_message": ("Message sent", "Messaging", "You sent a message (includes messages you later deleted)."),
    "message_edited": ("Message edited", "Messaging", "You edited one of your messages."),
    "message_deleted": ("Message deleted", "Messaging", "You deleted one of your messages."),
    "add_reaction": ("Reaction added", "Messaging", "You reacted to a message."),
    "remove_reaction": ("Reaction removed", "Messaging", "You removed a reaction."),
    "ack_messages": ("Messages marked read", "Messaging", "A channel was marked as read (you saw new messages)."),
    "ack_community_messages": ("Community messages marked read", "Messaging", ""),
    "channel_opened": ("Channel opened", "Navigation & UI", "You opened a text channel or DM."),
    "guild_viewed": ("Server viewed", "Navigation & UI", "You switched to a server."),
    "open_popout": ("Popout opened", "Navigation & UI", "A popout (profile, emoji picker, pins…) was opened."),
    "close_popout": ("Popout closed", "Navigation & UI", ""),
    "open_modal": ("Dialog opened", "Navigation & UI", "A modal dialog was opened (media viewer, profile, invite…)."),
    "modal_dismissed": ("Dialog dismissed", "Navigation & UI", ""),
    "settings_pane_viewed": ("Settings page viewed", "Navigation & UI", ""),
    "app_ui_viewed": ("App screen viewed", "Navigation & UI", ""),
    "app_ui_viewed2": ("App screen viewed (v2)", "Navigation & UI", ""),
    "tooltip_viewed": ("Tooltip shown", "Navigation & UI", ""),
    "friends_list_viewed": ("Friends list viewed", "Social", ""),
    "friends_list_clicked": ("Friends list clicked", "Social", ""),
    "af_viewed": ("Activity Feed viewed", "Navigation & UI", "The old 'Activity' home tab (2018–2020)."),
    "af_loaded": ("Activity Feed loaded", "Navigation & UI", ""),
    "af_exited": ("Activity Feed exited", "Navigation & UI", ""),
    "session_start": ("Session started", "App & sessions", "The app connected and started a session."),
    "session_end": ("Session ended", "App & sessions", "A session ended (paired with its start by the 'session' id)."),
    "session_start_success": ("Session start succeeded", "App & sessions", ""),
    "app_opened": ("App opened", "App & sessions", "The Discord app was opened (launcher, notification or link)."),
    "app_background": ("App backgrounded", "App & sessions", ""),
    "app_closed": ("App closed", "App & sessions", ""),
    "client_heartbeat": ("Client heartbeat", "App & sessions", "Periodic ping while the app runs; includes the game being played, if any."),
    "time_spent": ("Time spent", "App & sessions", "Foreground time report."),
    "time_spent_wip": ("Time spent (experimental)", "App & sessions", ""),
    "ready_payload_received": ("Connected (ready payload)", "App & sessions", "The client received its initial state from the gateway."),
    "gateway_connected": ("Gateway connected", "App & sessions", ""),
    "gateway_connect_skipped": ("Gateway connect skipped", "App & sessions", ""),
    "post_gateway_connect_skipped": ("Post-gateway connect skipped", "App & sessions", ""),
    "connection_resumed": ("Connection resumed", "App & sessions", ""),
    "background_sync_completed": ("Background sync completed", "App & sessions", ""),
    "gateway_bridge_timeout": ("Gateway bridge timeout", "App & sessions", ""),
    "join_voice_channel": ("Joined voice channel", "Voice & video", ""),
    "leave_voice_channel": ("Left voice channel", "Voice & video", "Includes how long you were in the channel."),
    "voice_disconnect": ("Voice disconnected", "Voice & video", "Call-quality telemetry at the end of a voice connection."),
    "voice_connection_success": ("Voice connected", "Voice & video", ""),
    "media_session_joined": ("Media session joined", "Voice & video", ""),
    "start_speaking": ("Started speaking", "Voice & video", "First time you spoke in a voice session."),
    "start_listening": ("Started listening", "Voice & video", "First time you heard audio in a voice session."),
    "start_call": ("Call started", "Voice & video", "You started a DM / group call."),
    "join_call": ("Call joined", "Voice & video", ""),
    "video_stream_started": ("Stream started (watching/sharing)", "Voice & video", ""),
    "video_stream_ended": ("Stream ended", "Voice & video", ""),
    "video_input_toggled": ("Camera toggled", "Voice & video", ""),
    "video_toggled": ("Video toggled", "Voice & video", ""),
    "video_event_times": ("Video timing", "Voice & video", ""),
    "voice_codec_detected": ("Voice codec detected", "Voice & video", ""),
    "stream_settings_update": ("Stream settings changed", "Voice & video", ""),
    "view_voice_channel": ("Voice channel previewed", "Voice & video", ""),
    "voice_message_playback_ended": ("Voice message played", "Voice & video", ""),
    "voice_channel_effect_sent": ("Voice channel effect sent", "Voice & video", ""),
    "voice_bottom_sheet_expanded": ("Voice panel expanded", "Voice & video", ""),
    "media_attachment_playback_ended": ("Media attachment played", "Messaging", ""),
    "application_opened": ("Game launched", "Games & Activities", "A game/app launched from Discord."),
    "application_closed": ("Game closed", "Games & Activities", "A detected game stopped running (with session length)."),
    "launch_game": ("Game launched", "Games & Activities", ""),
    "game_opened": ("Game opened", "Games & Activities", ""),
    "now_playing_card_hovered": ("Now-playing card hovered", "Games & Activities", "Shows the games friends were playing."),
    "activity_session_joined": ("Activity session joined", "Games & Activities", "You joined an embedded Activity."),
    "activity_session_left": ("Activity session left", "Games & Activities", ""),
    "spotify_button_clicked": ("Spotify button clicked", "Social", ""),
    "spotify_listen_along_started": ("Spotify listen-along started", "Social", ""),
    "spotify_listen_along_ended": ("Spotify listen-along ended", "Social", ""),
    "spotify_auto_paused": ("Spotify auto-paused", "Social", ""),
    "guild_joined": ("Server joined", "Servers & invites", ""),
    "guild_joined_pending": ("Server join pending", "Servers & invites", ""),
    "leave_guild": ("Server left", "Servers & invites", ""),
    "create_guild": ("Server created", "Servers & invites", ""),
    "delete_guild": ("Server deleted", "Servers & invites", ""),
    "accepted_instant_invite": ("Invite accepted", "Servers & invites", ""),
    "create_instant_invite": ("Invite created", "Servers & invites", ""),
    "resolve_invite": ("Invite looked up", "Servers & invites", ""),
    "invite_sent": ("Invite sent", "Servers & invites", ""),
    "guild_lurk_started": ("Started lurking in a server", "Servers & invites", ""),
    "update_relationship": ("Friend/block changed", "Social", ""),
    "update_connected_account": ("Connected account updated", "Account & security", ""),
    "user_fingerprinted": ("Browser fingerprinted", "Account & security", "A device fingerprint was assigned (pre-registration)."),
    "register": ("Account registered", "Account & security", ""),
    "verify_account": ("Account verified", "Account & security", ""),
    "claim_account": ("Account claimed", "Account & security", ""),
    "login_successful": ("Logged in", "Account & security", ""),
    "login_attempted": ("Login attempted", "Account & security", ""),
    "captcha_served": ("Captcha shown", "Account & security", ""),
    "data_request_initiated": ("Data package requested", "Account & security", ""),
    "data_request_completed": ("Data package ready", "Account & security", ""),
    "email_sent": ("Email sent to you", "Notifications", ""),
    "notification_sent": ("Push notification sent", "Notifications", ""),
    "notification_permission_status": ("Notification permission checked", "Notifications", ""),
    "client_ad_heartbeat": ("Ad client heartbeat", "Ads & Quests", ""),
    "client_ad_heartbeat_termination": ("Ad client heartbeat ended", "Ads & Quests", ""),
    "ad_request_user_traits": ("Ad request: your traits sent", "Ads & Quests", "The ad-targeting profile attached to an ad request."),
    "ads_auction_participant": ("Ad auction participant", "Ads & Quests", ""),
    "advertiser_experiments_exposed": ("Advertiser experiment exposure", "Ads & Quests", ""),
    "slayer_storefront_marketing_filter_stage_decision": ("Storefront marketing filter decision", "Ads & Quests", ""),
    "slayer_storefront_marketing_pipeline_decision": ("Storefront marketing pipeline decision", "Ads & Quests", ""),
    "earned_decision_event": ("Earned-media decision", "Ads & Quests", ""),
    "hide_suspended_user_content": ("Content hidden (suspended user)", "Trust & Safety", "Safety systems hid content; includes classifications."),
    "message_scanned": ("Message scanned", "Trust & Safety", "Automated safety scan of a message."),
    "image_scanned": ("Image scanned", "Trust & Safety", ""),
    "explicit_media_retroactive_scan_complete": ("Explicit-media rescan complete", "Trust & Safety", ""),
    "explicit_media_redactable_messages_loaded": ("Redactable explicit media loaded", "Trust & Safety", ""),
    "redactable_message_loaded": ("Redactable message loaded", "Trust & Safety", ""),
    "message_reported": ("Message reported", "Trust & Safety", ""),
    "user_remediation_action": ("Safety remediation action", "Trust & Safety", ""),
    "iar_feedback_submitted": ("In-app report feedback submitted", "Trust & Safety", ""),
    "iar_feedback_modal_viewed": ("In-app report feedback viewed", "Trust & Safety", ""),
    "moderation_action": ("Moderation action (you as mod)", "Servers & invites", ""),
    "permissions_acked": ("Permissions acknowledged", "Servers & invites", ""),
    "ranking_items_seen": ("Ranked items shown", "Performance & telemetry", "Recommendation/ranking impressions."),
    "ranking_item_interacted": ("Ranked item clicked", "Performance & telemetry", ""),
    "app_network_usage": ("App network usage", "Performance & telemetry", ""),
    "client_telemetry": ("Client telemetry", "Performance & telemetry", ""),
    "activity_device_thermal_state_changed": ("Device thermal state changed", "Performance & telemetry", ""),
    "vc_tile_activities_entry_point_viewed": ("Voice tile Activities button shown", "Games & Activities", ""),
    "vc_tile_activities_entry_point_closed": ("Voice tile Activities button closed", "Games & Activities", ""),
    "swp_message_promotion_default_applied": ("Message promotion default applied", "Other", ""),
    "burst_credit_balance_changed": ("Super-reaction credits changed", "Payments & Nitro", ""),
    "burst_credit_changed": ("Super-reaction credits changed", "Payments & Nitro", ""),
    "subscription_lazy_sync_user_perks": ("Nitro perks synced", "Payments & Nitro", ""),
    "sku_entitlement_created": ("Entitlement granted", "Payments & Nitro", ""),
    "sku_entitlement_updated": ("Entitlement updated", "Payments & Nitro", ""),
    "transaction_completed": ("Transaction completed", "Payments & Nitro", ""),
    "paypal_notification_received": ("PayPal notification received", "Payments & Nitro", ""),
    "scheduled_reward_granted": ("Scheduled reward granted", "Payments & Nitro", ""),
    "patch_me_request": ("Profile update request", "Account & security", ""),
    "user_account_updated": ("Account updated", "Account & security", ""),
    "user_avatar_updated": ("Avatar changed", "Account & security", ""),
    "custom_status_updated": ("Custom status changed", "Social", ""),
    "family_center_viewed": ("Family Center viewed", "Account & security", ""),
    "family_center_action": ("Family Center action", "Account & security", ""),
    "referral_window_created": ("Referral window created", "Payments & Nitro", ""),
    "user_attribution_received": ("Install attribution received", "Ads & Quests", "Which campaign/source brought you to Discord."),
    "external_dynamic_link_received": ("Deep link opened", "Navigation & UI", ""),
    "external_share_opened": ("Shared into Discord", "Navigation & UI", ""),
    "network_action_user_accept_agreements": ("Accepted Terms/Privacy", "Account & security", ""),
}

WORDS = {
    "guild": "server", "guilds": "servers", "ack": "mark read", "acked": "acknowledged",
    "af": "activity feed", "vc": "voice channel", "dm": "DM", "dms": "DMs", "ui": "UI", "id": "ID",
    "url": "URL", "nsfw": "NSFW", "sku": "SKU", "oauth2": "OAuth2", "rtc": "RTC", "iar": "in-app report",
    "tns": "T&S", "mod": "mod", "pts": "PTS", "v2": "(v2)", "api": "API", "cta": "call-to-action",
}

RULES = [
    (r"^(ad_|ads_|advertiser|client_ad|quest|slayer|bounty|earned_|drops?_|promotion|premium_promotion)", "Ads & Quests"),
    (r"(payment|subscription|nitro|premium|gift|sku|billing|collectibles|orb|coin|burst_credit|storefront|store_)", "Payments & Nitro"),
    (r"^experiment|experiments?_", "Experiments"),
    (r"(safety|explicit|report|scan|remediation|block_user|ignore_user|suspended|nsfw|captcha|spam|harm|warning)", "Trust & Safety"),
    (r"(voice|video|stream|call|speaking|listening|media_session|soundboard|rtc|krisp|noise)", "Voice & video"),
    (r"(message|reaction|emoji|sticker|attachment|thread|pin)", "Messaging"),
    (r"(guild|invite|channel_(created|deleted|updated|position)|create_channel|role|server_guide|onboarding|mod_dash|moderation|integration|bot_added|scheduled_event|webhook)", "Servers & invites"),
    (r"(relationship|friend|spotify|profile|status|hang_|clan|note)", "Social"),
    (r"(activity|activities|application|game|launcher|library)", "Games & Activities"),
    (r"(login|register|account|password|mfa|email|verify|data_request|user_settings|privacy|agreement|age_)", "Account & security"),
    (r"(notification|notif|push|inbox)", "Notifications"),
    (r"(session|app_open|heartbeat|gateway|ready_payload|connection|launch|time_spent|sync)", "App & sessions"),
    (r"(viewed|opened|clicked|popout|modal|tooltip|hover|tab_|pane|sheet|dismiss|shelf|banner|upsell|tooltip)", "Navigation & UI"),
    (r"(performance|telemetry|memory|thermal|network|latency|ranking|resync|crash|error)", "Performance & telemetry"),
]
_RULES = [(re.compile(p), c) for p, c in RULES]


def auto_label(event_type: str) -> str:
    words = [WORDS.get(w, w) for w in event_type.split("_") if w]
    text = " ".join(words).strip() or event_type
    return text[:1].upper() + text[1:]


def categorize(event_type: str) -> str:
    if event_type in EXPLICIT:
        return EXPLICIT[event_type][1]
    for rx, cat in _RULES:
        if rx.search(event_type):
            return cat
    return "Other"


def describe(event_type: str) -> tuple[str, str, str]:
    """Return (label, category, description) for any event type."""
    if event_type in EXPLICIT:
        return EXPLICIT[event_type]
    if event_type == "(no event_type)":
        return ("Record without event_type", "Other",
                "Lines without an event_type, e.g. predicted_age / predicted_gender records in old analytics files.")
    return (auto_label(event_type), categorize(event_type), "")
