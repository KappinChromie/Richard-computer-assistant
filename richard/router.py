"""Pick which skill groups to send the AI for a request (fewer tokens = faster replies).

A group is a skill file (skills/spotify.py -> "spotify"). Core groups are always sent;
others are added when their keywords appear in what you said (or were used earlier in
the conversation). The AI also gets a "use_more_skills" tool listing the groups it doesn't
have, so a missed keyword costs one extra step instead of a wrong answer.
New skill files that aren't listed here are always sent, so nothing new gets lost.
"""
import re

CORE = {"basics", "info", "learning"}            # apps, websites, time, web answers, weather, news, maths

GROUPS = {
    # group: (what it covers - shown to the AI, keywords that pull it in)
    "files": ("folders, finding files, recycle bin",
              "folder file files document documents download downloads desktop pictures photos videos "
              "recycle bin trash find resume open my"),
    "media": ("whole-PC volume, one app's volume (volume mixer), play/pause/next media keys",
              "volume louder quieter mute unmute loud quiet sound pause resume next previous skip "
              "turn it up turn it down mixer percent"),
    "spotify": ("Spotify: play songs/artists/playlists, Spotify volume, what's playing, like, queue",
                "spotify song songs music play playing playlist album artist liked track queue shuffle repeat skip "
                "pause resume what's this song"),
    "memory": ("remember facts, forget, lists (shopping/to-do), notes",
               "remember forget list lists shopping todo to-do note notes my favourite my favorite"),
    "pc": ("CPU/RAM/disk/battery status, screenshots, look at the screen, dark mode, settings pages",
           "cpu ram memory usage disk space storage battery screenshot screen dark mode light mode settings "
           "bluetooth wifi wi-fi night light display slow lagging what's using do not disturb focus"),
    "app_control": ("use apps for you on screen: click buttons, fill in boxes, send messages, write in docs, "
                    "multi-step tasks inside apps",
                    "click press button send message dm text reply email write doc docs document google discord "
                    "slack whatsapp teams telegram messenger gmail outlook fill form tab menu toggle enable disable "
                    "sign in log in compose post comment chat"),
    "routines": ("the user's own voice commands (routines): save, list, delete",
                 "routine routines shortcut shortcuts macro macros command commands vault"),
    "reminders": ("reminders and alarms at a time", "remind reminder reminders alarm alarms wake me"),
    "timers": ("countdown timers", "timer timers countdown"),
    "writing": ("type text for you, read/summarize/translate clipboard, copy drafts",
                "type typing clipboard copied copy paste summarize summarise translate draft email message write"),
    "richard_self": ("Richard's voice and speed, desktop character: show/hide, tricks, modes, items, games",
                     "voice accent speed faster slower talk show yourself hide yourself hide flip trick tricks dance "
                     "spin jump bow wave parkour follow me chill equip unequip take off boots claws skates "
                     "springs spring pogo hook grappling umbrella jetpack game games play tag catch obstacle "
                     "course whack treasure hunt hide and seek done playing challenge character buddy"),
}

# words from the lists above that are too common to mean anything on their own ("what time is it" isn't
# about volume). The phrases they came from are in _PHRASES.
_NOISE = set("it my me up down off on in to do not take turn open this what's a seek done play game games display "
             "light mode night show go hide".split())
_WORD = re.compile(r"[a-z0-9']+")


def _matches(text: str, keywords: str) -> bool:
    words = set(_WORD.findall(text))
    return any(kw in words for kw in keywords.split() if kw not in _NOISE)


def pick(text: str, recent_tools: list[str], known_groups: set[str], group_of) -> set[str]:
    """Groups to send for this request."""
    t = text.lower()
    plain = " " + " ".join(_WORD.findall(t)) + " "               # without punctuation: "wake me, please"
    chosen = set(CORE)
    for g, (_, kws) in GROUPS.items():
        if _matches(t, kws) or any(f" {p} " in plain for p in _PHRASES.get(g, ())):
            chosen.add(g)
    for name in recent_tools:                                  # follow-ups keep their skills
        g = group_of(name)
        if g:
            chosen.add(g)
    chosen |= {g for g in known_groups if g not in GROUPS}       # unlisted skill files: always
    return chosen & known_groups


# multi-word phrases that are clearer than single words
_PHRASES = {
    "files": ("open my", "open the folder"),
    "media": ("turn it up", "turn it down", "turn up", "turn down"),
    "spotify": ("play my", "play some", "play the", "what's playing", "what song"),
    "reminders": ("wake me",),
    "pc": ("dark mode", "light mode", "night light", "do not disturb", "what's using"),
    "richard_self": ("show yourself", "hide yourself", "go away", "follow me", "chill out", "done playing", "hide and seek",
                     "take off", "take it off", "play a game", "play tag", "play catch", "play hide", "let's play",
                     "stop playing", "stop the game", "quit the game", "you can hide", "come here", "come back"),
    "memory": ("shopping list", "to do"),
    "routines": ("when i say", "whenever i say", "if i say", "when i tell you", "my routines"),
    "app_control": ("sign in", "log in", "in the app", "in chrome", "in spotify", "turn on", "turn off", "and then", "and send",
                    "and write", "and type"),
}


def describe_missing(sent: set[str], known: set[str]) -> dict[str, str]:
    """Groups the AI could still ask for, with what they do."""
    return {g: GROUPS[g][0] for g in sorted(known - sent) if g in GROUPS}
