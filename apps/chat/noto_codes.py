"""Emoticon codes and the Noto Emoji image (by Unicode code point) each one uses.

The images are Google's Noto Emoji, Apache License 2.0 (apps/chat/emoticons/noto/LICENSE).
The first block is the default set offered to new forums; the rest are other
codes IPB and older boards used, so imported smileys can be swapped too.
"""

DEFAULT = {
    ":)": "1f642", ":(": "1f641", ":D": "1f600", ";)": "1f609", ":P": "1f61b",
    ":o": "1f62e", "B)": "1f60e", ":lol:": "1f602", ":angry:": "1f620",
    ":blush:": "1f60a", ":huh:": "1f914", ":rolleyes:": "1f644", ":sleep:": "1f634",
    ":unsure:": "1f615", ":wub:": "1f60d", ":sad:": "1f622", ":thumbsup:": "1f44d",
    ":ph34r:": "1f977",
}

OTHER = {
    ":-)": "1f642", ":-(": "1f641", ":-D": "1f600", ";-)": "1f609", ":p": "1f61b",
    ":-P": "1f61b", ":-p": "1f61b", ":O": "1f62e", ":-o": "1f62e", ":-O": "1f62e",
    "8)": "1f60e", "B-)": "1f60e", ":cool:": "1f60e", ":blink:": "1f633",
    ":mellow:": "1f610", ":wacko:": "1f92a", ":ninja:": "1f977", "^_^": "1f604",
    "-_-": "1f611", "<_<": "1f612", ":dry:": "1f612", ":excl:": "2757",
    ":laugh:": "1f606", ":happy:": "1f60a", ":ohmy:": "1f62e", ":tongue:": "1f61b",
    ":smile:": "1f642", ":biggrin:": "1f600", ":wink:": "1f609", ":mad:": "1f621",
    ":confused:": "1f615", ":cry:": "1f62d", ":devil:": "1f608", ":evil:": "1f608",
    ":thumbdown:": "1f44e", ":thumbsdown:": "1f44e", ":sick:": "1f922",
    ":shock:": "1f631", ":heart:": "2764-fe0f", ":rofl:": "1f923", ":eek:": "1f632",
    ":sweat:": "1f605", ":kiss:": "1f618", ":wave:": "1f44b", ":clap:": "1f44f",
    ":beer:": "1f37a", ":pirate:": "1f3f4-200d-2620-fe0f", ":idea:": "1f4a1",
    ":question:": "2753", ":lightbulb:": "1f4a1", ":thanks:": "1f64f",
}

ALL = {**OTHER, **DEFAULT}
