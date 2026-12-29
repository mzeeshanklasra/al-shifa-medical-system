"""Hashed-index live search for Al Shifa (v2.3).

Every keystroke is answered from in-memory hash tables, never by scanning
the catalogue or running SQL ``LIKE '%...%'``:

* ``exact``   -- hash map: barcode / code / whole token -> product ids (O(1))
* ``prefix``  -- hash map: every prefix of every token -> product ids, so
  typing ``p`` -> ``pa`` -> ``pan`` is one dict lookup per character (O(1)
  bucket fetch; only the matching bucket is ranked)
* ``ngram``   -- hash map: character bigrams/trigrams -> product ids, so
  substring searches (``nadol``) intersect small hashed buckets instead of
  scanning all 1,042 products
* query cache -- repeated/backspaced queries return from a hash map

Ranking: exact barcode/code first, then brand-phrase prefix, brand-token
prefix, exact token, token prefix, substring; ties break by smaller pack,
more sellable stock, then brand name (same spirit as the old SQL order).

The index holds a snapshot of product rows plus sellable stock / nearest
expiry. ``Store`` invalidates it after any product, price or stock change,
so the next search rebuilds it once -- keystrokes themselves never touch
SQLite. Checkout still re-validates stock/FEFO against the database, so a
stale snapshot could never cause an unsafe sale.
"""
import re
import unicodedata

_BAD_CHARS = set("'\";=<>\\")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_FIELDS = ("brand", "generic", "company", "category", "form", "strength",
           "code", "synonyms")


def normalize(text):
    """Lower-case, strip accents, keep only [a-z0-9 ] words."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(_TOKEN_RE.findall(text))


def tokens_of(text):
    return normalize(text).split()


class HashedSearchIndex:
    def __init__(self, rows):
        self.records = {}          # id -> dict(row) snapshot
        self.exact = {}            # token/barcode/code -> set(ids)
        self.prefix = {}           # token prefix -> set(ids)
        self.brand_prefix = {}     # brand-token prefix -> set(ids)
        self._tail = {}            # id -> precomputed ranking tail tuple
        self.ngram = {}            # bigram/trigram -> set(ids)
        self._brand_tokens = {}    # id -> frozenset
        self._all_tokens = {}      # id -> frozenset
        self._brand_phrase = {}    # id -> normalized brand
        self._search_text = {}     # id -> normalized searchable text
        self._exact_keys = {}      # id -> frozenset(barcode, code) compact
        self._cache = {}           # normalized query -> tuple(ranked ids)
        self.all_ids = []
        for row in rows:
            self._add(dict(row))
        self.all_ids.sort(key=lambda i: (self.records[i]["brand"].lower(), i))

    # ---------- building ----------
    def _add(self, row):
        pid = row["id"]
        self.records[pid] = row
        self.all_ids.append(pid)
        brand_tokens = tokens_of(row.get("brand"))
        all_tokens = set(brand_tokens)
        for field in _FIELDS:
            all_tokens.update(tokens_of(row.get(field)))
        self._brand_tokens[pid] = frozenset(brand_tokens)
        self._all_tokens[pid] = frozenset(all_tokens)
        self._brand_phrase[pid] = normalize(row.get("brand"))
        self._search_text[pid] = " ".join(sorted(all_tokens))
        self._exact_keys[pid] = frozenset(
            k for k in (normalize(row.get("barcode")).replace(" ", ""),
                        normalize(row.get("code")).replace(" ", "")) if k)
        for key in self._exact_keys[pid]:
            if key:
                self.exact.setdefault(key, set()).add(pid)
                for cut in range(1, len(key) + 1):
                    self.prefix.setdefault(key[:cut], set()).add(pid)
        self._tail[pid] = (row.get("units_per_pack") or 0,
                           -(row.get("sellable") or 0),
                           str(row.get("brand") or "").lower(), pid)
        for token in brand_tokens:
            for cut in range(1, len(token) + 1):
                self.brand_prefix.setdefault(token[:cut], set()).add(pid)
        for token in all_tokens:
            self.exact.setdefault(token, set()).add(pid)
            for cut in range(1, len(token) + 1):
                self.prefix.setdefault(token[:cut], set()).add(pid)
            for size in (2, 3):
                for i in range(len(token) - size + 1):
                    self.ngram.setdefault(token[i:i + size], set()).add(pid)

    def stats(self):
        return {"products": len(self.records), "exact_keys": len(self.exact),
                "prefix_keys": len(self.prefix), "brand_prefix_keys": len(self.brand_prefix), "ngram_keys": len(self.ngram)}

    # ---------- querying ----------
    def _token_candidates(self, token):
        """Hashed bucket union for one query token (no catalogue scan)."""
        out = set()
        bucket = self.prefix.get(token)          # O(1) hash lookup
        if bucket:
            out |= bucket
        if len(token) >= 2:
            size = 3 if len(token) >= 3 else 2
            grams = [token[i:i + size] for i in range(len(token) - size + 1)]
            buckets = [self.ngram.get(g) for g in grams]
            if all(buckets):
                cand = set(min(buckets, key=len))
                for b in buckets:
                    cand &= b
                # verify real substring (n-gram intersection can over-match)
                out |= {pid for pid in cand if token in self._search_text[pid]}
        return out

    def _score(self, pid, qtokens, phrase, compact):
        # O(1) hash-set membership per token -- no per-candidate token scans.
        if compact and compact in self._exact_keys[pid]:
            return 1000
        score = 500 if phrase and self._brand_phrase[pid].startswith(phrase) else 0
        for token in qtokens:
            if pid in self.brand_prefix.get(token, ()):
                score += 400
            elif pid in self.exact.get(token, ()):
                score += 300
            elif pid in self.prefix.get(token, ()):
                score += 250
            elif token in self._search_text[pid]:
                score += 100
        return score

    def search_ids(self, query, limit=None):
        """Ranked product ids for a (partial) query; [] for junk input."""
        raw = str(query or "")
        if any(c in _BAD_CHARS for c in raw):
            return []
        phrase = normalize(raw)
        if not phrase:
            return list(self.all_ids)
        cached = self._cache.get(phrase)
        if cached is not None:
            return list(cached[:limit]) if limit else list(cached)
        qtokens = phrase.split()
        candidates = None
        for token in qtokens:
            bucket = self._token_candidates(token)
            candidates = bucket if candidates is None else candidates & bucket
            if not candidates:
                break
        compact = phrase.replace(" ", "")
        key = lambda pid: (-self._score(pid, qtokens, phrase, compact),) + self._tail[pid]
        ranked = sorted(candidates or (), key=key)
        if len(self._cache) > 512:
            self._cache.clear()
        self._cache[phrase] = tuple(ranked)
        return ranked

    def search(self, query, limit=50):
        ids = self.search_ids(query, limit=max(int(limit), 0) or None)
        return [dict(self.records[pid]) for pid in ids[:max(int(limit), 0)]]
