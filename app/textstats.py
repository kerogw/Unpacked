"""Word, emoji and link extraction for message statistics."""
from __future__ import annotations

import re
from collections import Counter

URL_RX = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
CUSTOM_EMOJI_RX = re.compile(r"<(a?):([A-Za-z0-9_~]{1,64}):(\d{5,25})>")
MENTION_RX = re.compile(r"<(?:@[!&]?|#)\d+>|<t:\d+(?::[a-zA-Z])?>|@everyone|@here")
CODE_RX = re.compile(r"```.*?```", re.S)

# Unicode emoji, incl. flags, keycaps, skin tones and ZWJ sequences.
_EMOJI_CORE = (
    "\U0001F000-\U0001FAFF"      # most pictographs, emoticons, symbols, flags letters
    "\u2600-\u27BF"              # misc symbols & dingbats
    "\u2B00-\u2BFF"              # arrows/stars (⭐ ⬆)
    "\u2300-\u23FF"              # technical (⌚ ⏰)
    "\u2190-\u21FF"              # arrows
    "\u3030\u303D\u3297\u3299"
)
EMOJI_RX = re.compile(
    r"(?:[\U0001F1E6-\U0001F1FF]{2})"                                  # flags
    r"|(?:[0-9#*]\uFE0F?\u20E3)"                                       # keycaps
    r"|(?:[" + _EMOJI_CORE + r"](?:\uFE0F|[\U0001F3FB-\U0001F3FF])?"
    r"(?:\u200D[" + _EMOJI_CORE + r"](?:\uFE0F|[\U0001F3FB-\U0001F3FF])?)*)"
)

WORD_RX = re.compile(r"[^\W\d_](?:[\w'’-]*[^\W_])?", re.UNICODE)

# grammar fillers left out of the top-words list: English plus a few other common languages
STOPWORDS = set("""
a about above after again against all am an and any are aren't as at be because been before being below between both
but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from further
had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself his how how's i
i'd i'll i'm i've if in into is isn't it it's its itself let's me more most mustn't my myself no nor not of off on
once only or other ought our ours ourselves out over own same shan't she she'd she'll she's should shouldn't so some
such than that that's the their theirs them themselves then there there's these they they'd they'll they're they've
this those through to too under until up very was wasn't we we'd we'll we're we've were weren't what what's when
when's where where's which while who who's whom why why's with won't would wouldn't you you'd you'll you're you've
your yours yourself yourselves im ive dont cant wont didnt doesnt isnt thats youre ill id its gonna wanna gotta just
also like get got yeah yes ok okay oh u ur r lol na nah ya yea one will well even still really much
der die das und ist nicht ich du er sie es wir ihr ein eine einen dem den des zu mit auf für von im am an auch so
aber wie was wenn noch nur schon mal ja nein bei aus um oder doch dann da hat habe bin bist sind war
le la les un une des du de et est sont pas ne je tu il elle nous vous ils elles ce cette ces qui que quoi dans
sur avec mais ou donc mes tes sa ses leur leurs au aux y en lui moi toi se très bien oui non c'est j'ai
el los las una unos unas del que es se lo le por para con su sus al como más pero mi mis te muy sí está estoy
esto eso esta este hay
o os um uma da dos das em é não na nas nos com mas eu você ele ela isso isto muito já tem
il gli di della che è non per ma ti si sono questo quello anche più molto
het een is ik je dat niet op te voor zijn maar ook als wat nog wel naar hij ze bij om uit wij jij
""".split())


def extract_urls(text: str) -> list[str]:
    return [u.rstrip(".,;:!?)]}*_~>") for u in URL_RX.findall(text or "")]


def tokens(text: str, words: Counter | None, emoji: Counter | None,
           phrases: Counter | None = None) -> tuple[int, int]:
    """Count words, emoji and 2- and 3-word phrases of one message into the given counters.

    Nothing is censored. Words skip grammar fillers (STOPWORDS); a phrase is skipped only
    when every word in it is a filler ("of the"), so "i love you" still counts.
    Returns (word_count, emoji_count) for the message.
    """
    if not text:
        return 0, 0
    n_emoji = 0
    if emoji is not None:
        for m in CUSTOM_EMOJI_RX.finditer(text):
            emoji[":" + m.group(2) + ":"] += 1
            n_emoji += 1
    clean = CUSTOM_EMOJI_RX.sub(" ", text)
    if emoji is not None:
        for m in EMOJI_RX.finditer(clean):
            e = m.group(0).replace("\uFE0F", "")  # ❤ and ❤️ are the same emoji
            if not e:
                continue
            if e in ("\u2194", "\u2195") or (len(e) == 1 and "\u2190" <= e <= "\u21FF"):
                continue  # plain arrows are not emoji
            emoji[e] += 1
            n_emoji += 1
    clean = CODE_RX.sub(" ", clean)
    clean = URL_RX.sub(" ", clean)
    clean = MENTION_RX.sub(" ", clean)
    n_words = 0
    seq = [] if phrases is not None else None
    for m in WORD_RX.finditer(clean.lower()):
        w = m.group(0).replace("’", "'")
        n_words += 1
        if words is not None and len(w) >= 2 and w not in STOPWORDS and len(w) <= 40:
            words[w] += 1
        if seq is not None:
            seq.append(w if len(w) <= 40 else None)
    if seq and len(seq) >= 2:
        for n in (2, 3):
            for i in range(len(seq) - n + 1):
                gram = seq[i:i + n]
                if None in gram or all(g in STOPWORDS for g in gram):
                    continue
                phrases[" ".join(gram)] += 1
    return n_words, n_emoji


def prune(counter: Counter, keep: int = 1_500_000) -> None:
    """Keep a phrase counter bounded: drop the rarest entries (top phrases are unaffected)."""
    if len(counter) <= keep * 2:
        return
    floor = 1
    while len(counter) > keep:
        for k in [k for k, v in counter.items() if v <= floor]:
            del counter[k]
        floor += 1
