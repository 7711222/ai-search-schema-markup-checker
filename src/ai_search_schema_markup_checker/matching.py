"""The punctuation rule shared by answer scoring and the page check."""

from __future__ import annotations

# The only characters treated as the same. U+2010 and U+2011 are hyphens that look like "-" on screen.
SAME = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                      "\u2010": "-", "\u2011": "-", "\u2013": "-", "\u2014": "-"})


def same_marks(text: str) -> str:
    """For matching only: lower case, with one style of quote mark, apostrophe and dash."""
    return text.casefold().translate(SAME)
