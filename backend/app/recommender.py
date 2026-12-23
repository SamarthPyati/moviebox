"""Ranking. Pure numpy over an in-memory copy of the catalogue vectors, so it is fast and easy to test.

Raw cosine similarities from the model sit in a narrow band, so each signal is turned into a
percentile across the catalogue, then sharpened, before being weighted. Signals the user has not given
(no mood picked, no ratings yet) drop out and the rest are re-normalised.
"""
from dataclasses import dataclass, field

import numpy as np

from .graph import Audience
from .taxonomy import MOODS, TASTES

WEIGHTS = {"mood": 0.35, "taste": 0.20, "quality": 0.15}
# In a catalogue of thousands, "top 6%" and "top 0.5%" are very different matches but nearly equal
# percentiles. Raising them to a power keeps famous films from beating much closer matches.
SHARPNESS = 8
# A title that does not fit the chosen mood at all keeps this share of its score. From GOOD_FIT up it keeps all of it.
POOR_FIT, GOOD_FIT = 0.4, 0.7
HISTORY_MAX = 0.5  # reached gradually as ratings accumulate
RATING_SIGNAL = {5: 1.0, 4: 0.6, 3: 0.0, 2: -0.6, 1: -1.0}
WATCHLIST_SIGNAL = 0.4
SKIP_SIGNAL = -0.4
WATCHED_SIGNAL = 0.25  # watched but not rated: a mild sign of interest

# Two titles are alike in what they are about, in who enjoys them, and in who made them.
ALIKE = {"text": 0.45, "audience": 0.45, "people": 0.10}

# When choosing a list, marks taken off a title that...
SAME_SERIES = 0.5  # ...belongs to a film series already in the list
OUT_OF_ORDER = 0.3  # ...continues a film series whose earlier films have not been watched
STANDS_ALONE = 0.1  # ...does so, but is far better than where the series starts, like Mad Max: Fury Road
CROWDING = 0.12  # ...rests on the same favourite as much of the list does, at most. Small, so it only settles close calls
VARIETY = 0.12  # but never choosing a title this far below the best one left
LONG_SERIES = 8  # films in long series, such as James Bond, mostly stand alone

# "Surprise me": how far chance can move a film's score, and the share of picks from outside the best matches.
SURPRISE_NOISE = 0.1
WILD_CARD_SHARE = 1 / 7
WILD_CARD_WHY = "Wild card: well rated, and not one of your closest matches."


@dataclass
class Index:
    ids: np.ndarray
    vectors: np.ndarray  # unit rows
    titles: list[str]
    genres: list[frozenset[str]]
    moods: list[frozenset[str]]
    quality: np.ndarray
    hidden_gem: np.ndarray
    languages: np.ndarray
    ratings: np.ndarray | None = None  # from IMDb, 0 for none
    runtimes: np.ndarray | None = None  # minutes, 0 for unknown
    years: np.ndarray | None = None
    collections: np.ndarray | None = None  # which film series each belongs to, 0 for none
    directors: list[frozenset[str]] | None = None
    leads: list[frozenset[str]] | None = None
    audience: Audience | None = None  # only on the index of everything
    offset: int = 0  # where these titles start in the index of everything
    row: dict[int, int] = field(init=False)
    facet_scores: dict[str, np.ndarray] = field(init=False, default_factory=dict)  # filled in as moods are used
    alike_scores: dict[int, np.ndarray] = field(init=False, default_factory=dict)  # by row in library, filled in as titles are used

    def __post_init__(self):
        n = len(self.ids)
        self.row = {int(mid): i for i, mid in enumerate(self.ids)}
        self.ratings = np.zeros(n) if self.ratings is None else self.ratings
        self.runtimes = np.zeros(n, int) if self.runtimes is None else self.runtimes
        self.years = np.zeros(n, int) if self.years is None else self.years
        self.collections = np.zeros(n, int) if self.collections is None else self.collections
        self.directors = self.directors or [frozenset()] * n
        self.leads = self.leads or [frozenset()] * n


@dataclass
class Pick:
    movie_id: int
    match_score: int | None  # None when there is nothing personal to match against
    reasons: list[str]
    favourite: int | None = None  # the title it was matched to, when shared themes would explain that better
    favourite_text: str = ""

    @property
    def why(self) -> str:
        return self.explain([])

    def explain(self, themes: list[str]) -> str:
        """The reasons as a sentence, with the themes shared with the favourite if there are any."""
        reasons = self.reasons
        if self.favourite is not None and themes:
            reasons = [f"like {self.favourite_text}: {', '.join(themes)}", *reasons[1:]]
        text = "; ".join(reasons[:2])
        return text[0].upper() + text[1:] + "."


def percentile(x: np.ndarray) -> np.ndarray:
    """0..1 rank, with equal values sharing the same rank."""
    if len(x) < 2:
        return np.ones(len(x))
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    last = np.cumsum(counts) - 1
    return ((last - (counts - 1) / 2) / (len(x) - 1))[inverse]


def _facet_score(index: Index, name: str, vectors: dict[str, np.ndarray]) -> np.ndarray:
    """How well each title fits a mood or taste. It depends only on the catalogue, so it is worked out once."""
    if name not in index.facet_scores:
        if name in MOODS:
            tagged = np.array([name in m for m in index.moods], dtype=float)
        else:
            tagged = np.array([bool(TASTES[name].genres & g) for g in index.genres], dtype=float)
        index.facet_scores[name] = 0.7 * percentile(index.vectors @ vectors[name]) ** SHARPNESS + 0.3 * tagged
    return index.facet_scores[name]


def alike(index: Index, library: Index, row: int) -> np.ndarray:
    """0..1 for each title in index: how alike it is to one title, a row in library. Kept, as it depends only on the catalogue."""
    if row not in index.alike_scores:
        if len(index.alike_scores) >= 500:
            index.alike_scores.clear()
        index.alike_scores[row] = _alike(index, library, row).astype(np.float32)
    return index.alike_scores[row]


def _alike(index: Index, library: Index, row: int) -> np.ndarray:
    text = percentile(index.vectors @ library.vectors[row]) ** SHARPNESS
    made = library.directors[row]
    cast = library.leads[row]
    people = np.array([1.0 if made & d else 0.5 if cast & c else 0.0 for d, c in zip(index.directors, index.leads)])
    part = slice(index.offset, index.offset + len(index.ids))
    crowd = library.audience.near(row)[part] if library.audience else None
    if crowd is None or not crowd.any():  # audiences are only known within films or within series
        return (ALIKE["text"] * text + ALIKE["people"] * people) / (ALIKE["text"] + ALIKE["people"])
    return ALIKE["text"] * text + ALIKE["audience"] * crowd + ALIKE["people"] * people


def closest_titles(index: Index, library: Index, movie_id: int, limit: int) -> list[int]:
    score = alike(index, library, library.row[movie_id])
    return [int(index.ids[i]) for i in np.argsort(-score, kind="stable") if index.ids[i] != movie_id][:limit]


@dataclass
class Favourites:
    """For each title, the liked title it is nearest to."""
    row: np.ndarray  # in library
    strength: np.ndarray
    share: dict[int, float]  # how much of the list each liked title deserves


def _history(index: Index, signals: dict[int, float], library: Index):
    """Score from likeness to the titles the user reacted to."""
    known = [(library.row[mid], w) for mid, w in signals.items() if w and mid in library.row]
    if not known:
        return None, None, 0
    scores = np.stack([abs(w) * alike(index, library, r) for r, w in known])
    rows, weights = np.array([r for r, _ in known]), np.array([w for _, w in known])

    def pull(which):
        # Mostly the best single match, so that liking two different things does not favour what is halfway between.
        return 0.8 * scores[which].max(0) + 0.2 * scores[which].sum(0) / np.abs(weights[which]).sum()

    liked, disliked = weights > 0, weights < 0
    raw = np.zeros(len(index.ids))
    favourites = None
    if liked.any():
        raw += pull(liked)
        best = scores[liked].argmax(0)
        total = weights[liked].sum()
        favourites = Favourites(rows[liked][best], scores[liked].max(0) / weights[liked][best],
                                {int(r): w / total for r, w in zip(rows[liked], weights[liked])})
    if disliked.any():
        raw -= 0.6 * pull(disliked)
    return 0.5 * percentile(raw) ** SHARPNESS + 0.5 * np.clip(raw / max(raw.max(), 1e-6), 0, 1), favourites, np.abs(weights).sum()


def recommend(index: Index, facet_vectors: dict[str, np.ndarray], *, mood: str = "any",
              tastes: list[str] = (), genre: str | None = None, hidden_gems: bool = False,
              languages: frozenset[str] | None = None, min_rating: float = 0, max_runtime: int | None = None,
              signals: dict[int, float] | None = None, library: Index | None = None, exclude: set[int] = frozenset(),
              watched: set[int] = frozenset(), shown: list[int] = (), only: set[int] | None = None,
              limit: int = 24, seed: int | None = None) -> list[Pick]:
    """Rank the titles in index. Reactions in signals are looked up in library, which may hold more
    than index does: that is how films someone loved shape their series picks, and the other way round.
    shown is what the page lists already, so that asking for more continues from there. only, if given, is a strict filter."""
    library = library or index
    n = len(index.ids)
    if n == 0:
        return []
    parts: list[tuple[float, np.ndarray]] = [(WEIGHTS["quality"], np.clip((index.quality - 5) / 3.5, 0, 1))]

    mood_score = None
    if mood in MOODS:
        mood_score = _facet_score(index, mood, facet_vectors)
        parts.append((WEIGHTS["mood"], mood_score))

    taste_scores = {t: _facet_score(index, t, facet_vectors) for t in tastes if t in TASTES}
    if taste_scores:
        # Best single match: liking both comedy and horror should not favour films halfway between.
        parts.append((WEIGHTS["taste"], np.max(list(taste_scores.values()), axis=0)))

    history, favourites, count = _history(index, signals or {}, library)
    if history is not None:
        parts.append((HISTORY_MAX * count / (count + 3), history))

    total = sum(w * s for w, s in parts) / sum(w for w, _ in parts)
    if mood_score is not None:
        # A mood is a request for now, so history may choose among titles that fit it but not replace them.
        total = total * (POOR_FIT + (1 - POOR_FIT) * np.clip(mood_score / GOOD_FIT, 0, 1))

    allowed = ~np.isin(index.ids, [*exclude, *shown])
    if genre:
        allowed &= np.array([genre in g for g in index.genres])
    if languages:
        allowed &= np.isin(index.languages, list(languages))
    if hidden_gems:
        allowed &= index.hidden_gem
    if min_rating:
        allowed &= index.ratings >= min_rating
    if max_runtime:
        allowed &= (index.runtimes > 0) & (index.runtimes <= max_runtime)
    if only is not None:
        allowed &= np.isin(index.ids, list(only))
    order = np.argsort(-total, kind="stable")
    ranked = order[allowed[order]].tolist()
    wild: set[int] = set()
    late = _out_of_order(index, watched)
    already = [index.row[i] for i in shown if i in index.row]
    if seed is None:
        chosen = _choose(index, total - late, ranked[: max(limit * 10, 200)], limit, favourites, already)
        chosen.sort(key=lambda i: -total[i])
    else:
        chosen, wild = _surprise(index, total, late, mood_score, ranked, limit, seed, len(parts) > 1, favourites, already)
    return [_pick(index, i, round(float(total[i]) * 100) if len(parts) > 1 else None, i in wild,
                  mood, mood_score, taste_scores, favourites, signals or {}, library) for i in chosen]


def _out_of_order(index: Index, watched: set[int]) -> np.ndarray:
    """Marks to take off films whose earlier films in the same series have not been watched."""
    late = np.zeros(len(index.ids))
    members = np.flatnonzero(index.collections)
    ordered = members[np.lexsort((index.years[members], index.collections[members]))]
    _, starts = np.unique(index.collections[ordered], return_index=True)
    for group in np.split(ordered, starts[1:]):
        if 1 < len(group) <= LONG_SERIES:
            unseen = np.array([int(index.ids[i]) not in watched for i in group])
            better = index.quality[group] >= index.quality[group[0]] + 1
            late[group[1:]] = np.where(better, STANDS_ALONE, OUT_OF_ORDER)[1:] * (np.cumsum(unseen)[:-1] > 0)
    return late


def _surprise(index: Index, total: np.ndarray, late: np.ndarray, mood_score: np.ndarray | None, ranked: list[int],
              limit: int, seed: int, personal: bool, favourites: Favourites | None, already: list[int]) -> tuple[list[int], set[int]]:
    """Random draw from the best matches, where better matches are likelier, plus a few wild cards.

    The same seed gives the same draw, so going back to the list shows the same films.
    """
    rng = np.random.default_rng([seed, len(already)])
    noisy = total - late + SURPRISE_NOISE * rng.gumbel(size=len(total))
    pool, rest = ranked[: limit * 6], ranked[limit * 6 :]
    wild: list[int] = []
    if personal:  # with nothing to match against, every pick is already a wild card
        fits = [i for i in rest if index.quality[i] >= 7 and (mood_score is None or mood_score[i] >= 0.4) and not late[i]]
        count = min(len(fits), int(limit * WILD_CARD_SHARE))
        wild = [int(i) for i in rng.choice(fits, count, replace=False)] if count else []
    pool.sort(key=lambda i: -noisy[i])
    chosen = _choose(index, noisy, pool, limit - len(wild), favourites, already)
    for i in wild:  # never first: the lead film should be a real match
        chosen.insert(int(rng.integers(1, len(chosen) + 1)), i)
    return chosen, set(wild)


def _choose(index: Index, score: np.ndarray, pool: list[int], limit: int, favourites: Favourites | None,
            already: list[int]) -> list[int]:
    """Pick one at a time, marking down whatever the list has enough of: near-duplicates, films of one series,
    and titles that all rest on the same favourite."""
    if not pool:
        return []
    candidates = np.array(pool)
    v, base, series = index.vectors[candidates], score[candidates].copy(), index.collections[candidates]
    nearest = (v @ index.vectors[already].T).max(1) if already else np.zeros(len(pool))
    base[(series > 0) & np.isin(series, index.collections[already])] -= SAME_SERIES
    lane = favourites.row[candidates] if favourites else None
    counts = {}
    available = np.ones(len(pool), dtype=bool)
    chosen = []
    for _ in range(min(limit, len(pool))):
        current = base - 0.2 * np.clip((nearest - 0.75) / 0.25, 0, 1)
        if lane is not None and len(chosen) >= 3:
            for row, count in counts.items():
                current -= CROWDING * max(0, count / len(chosen) - favourites.share[row]) * (lane == row)
        near_best = base >= base[available].max() - VARIETY
        k = int(np.where(available & near_best, current, -np.inf).argmax())
        chosen.append(int(candidates[k]))
        available[k] = False
        nearest = np.maximum(nearest, v @ v[k])
        if series[k]:
            base[series == series[k]] -= SAME_SERIES
        if lane is not None:
            counts[int(lane[k])] = counts.get(int(lane[k]), 0) + 1
    return chosen


def _and(names) -> str:
    return " and ".join(sorted(names)[:2])


def _pick(index, i, score, wild, mood, mood_score, taste_scores, favourites, signals, library) -> Pick:
    pick = Pick(int(index.ids[i]), score, [])
    if wild:
        pick.reasons = [WILD_CARD_WHY[0].lower() + WILD_CARD_WHY[1:-1]]
        return pick
    reasons = pick.reasons
    row = int(favourites.row[i]) if favourites else None
    if favourites and (favourites.strength[i] >= 0.35 or index.directors[i] & library.directors[row]):
        signal = signals[int(library.ids[row])]
        which = ("which you loved" if signal == 1 else "which you liked" if signal > WATCHLIST_SIGNAL
                 else "on your watchlist" if signal == WATCHLIST_SIGNAL else "which you watched")
        text = f"{library.titles[row]}, {which}"
        if index.collections[i] and index.collections[i] == library.collections[row]:
            reasons.append(f"same series as {text}")
        elif made := index.directors[i] & library.directors[row]:
            reasons.append(f"by {_and(made)}, who made {text}")
        else:
            crowd = library.audience is not None and library.audience.near(row)[index.offset + i] >= 0.7
            reasons.append(f"enjoyed by the same people as {text}" if crowd else f"similar to {text}")
            pick.favourite, pick.favourite_text = int(library.ids[row]), text
    if mood_score is not None and mood_score[i] >= 0.7:
        reasons.append(f"a strong {MOODS[mood].label.lower()} pick")
    if taste_scores and not reasons:
        t = max(taste_scores, key=lambda t: taste_scores[t][i])
        if taste_scores[t][i] >= 0.65:
            reasons.append(f"fits your taste for {TASTES[t].label.lower()}")
    if not reasons and mood_score is not None:
        reasons.append(f"a looser fit for {MOODS[mood].label.lower()}")
    if not reasons:
        reasons.append("hidden gem with strong ratings" if index.hidden_gem[i] else "highly rated" if index.quality[i] >= 7.5 else "a wider pick to help learn your taste")
    return pick
