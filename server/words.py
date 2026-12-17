"""The fork's visible name in lines that were written for the base.

Badge and frame copy lives in the badge service's database, not in the apk.
A phone that still talks to the service inherited from MargyT keeps receiving
rows that say "MargyT" there, even after the repository's own seed data has
moved to TikTok Pulse. This module replaces that old visible name on the way
out, so a deployed database does not have to be rewritten first.

Names that are deliberately kept are left alone: Margy Chat, MargyCraft,
Margy ID and MargyCode are separate products of the base and part of its
attribution. Only the mod's own name is replaced.
"""

NAME = "TikTok Pulse"

#: Product names that keep the base's name on purpose.
KEEP = ("Margy Chat", "MargyChat", "MargyCraft", "Margy ID", "MargyID", "MargyCode")

#: The old visible name, in the spellings the service actually holds.
OLD = ("MargyT", "Margy", "маргиТ", "МаргиТ", "маргит", "Маргит")


def pulse(text):
    """`text` with the base's visible name replaced by the fork's."""
    if not isinstance(text, str) or not text:
        return text
    out = (text.replace("Margy и MargyT", NAME)
               .replace("Margy і MargyT", NAME)
               .replace("Margy and MargyT", NAME))
    guards = {}
    for index, kept in enumerate(KEEP):
        token = "\x00%d\x00" % index
        guards[token] = kept
        out = out.replace(kept, token)
    for old in OLD:
        out = out.replace(old, NAME)
    for token, kept in guards.items():
        out = out.replace(token, kept)
    return out
