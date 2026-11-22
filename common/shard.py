"""Bhuiyan: base number ke hisaab se bot/shard ka bantwara + pehle-pehle ka kram."""
import re


def base_no(base):
    m = re.match(r"\s*(\d+)", str(base))
    return int(m.group(1)) if m else None


def shard_of(base, shards=6):
    n = base_no(base)
    if n is None:
        n = sum(ord(c) for c in str(base))
    return ((n - 1) % shards) + 1


def filter_bases(bases, shard, shards=6):
    if not shard:
        return list(bases)
    return [b for b in bases if shard_of(b, shards) == shard]


def prio(items, first):
    """first me jo naam aate hon (substring), wo pehle; baaki ka kram jas ka tas."""
    if not first:
        return list(items)
    hit = [x for x in items if any(f in x for f in first)]
    return hit + [x for x in items if x not in hit]
