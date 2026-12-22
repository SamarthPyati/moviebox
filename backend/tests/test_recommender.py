import numpy as np

from app.graph import Audience
from app.recommender import WILD_CARD_WHY, Index, percentile, recommend


def make_index(vectors, **kw):
    n = len(vectors)
    v = np.array(vectors, dtype=np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    d = dict(ids=np.arange(1, n + 1), vectors=v, titles=[f"F{i}" for i in range(1, n + 1)], genres=[frozenset()] * n,
             moods=[frozenset()] * n, quality=np.full(n, 7.0), hidden_gem=np.zeros(n, bool), languages=np.array(["en"] * n))
    return Index(**{**d, **kw})


A, A2, B, B2, C = [1, 0, 0], [1, .2, 0], [0, 1, 0], [0, 1, .2], [0, 0, 1]


def ids(picks):
    return [p.movie_id for p in picks]


def test_percentile_shares_ties():
    assert percentile(np.array([1.0, 5.0, 5.0, 9.0])).tolist() == [0, 0.5, 0.5, 1]


def test_liked_film_pulls_similar_films_up_and_explains_it():
    top = recommend(spread(), {}, signals={1: 1.0}, exclude={1})[0]
    assert top.movie_id == 2 and "F1" in top.why


def test_disliked_film_pushes_similar_films_down():
    assert ids(recommend(make_index([A, A2, B, B2, C]), {}, signals={1: -1.0}, exclude={1}))[-1] == 2


def test_mood_ranks_matching_films_first():
    assert ids(recommend(make_index([A, A2, B, B2, C]), {"dark": np.array([0, 0, 1.0])}, mood="dark"))[0] == 5


def test_close_mood_match_beats_a_more_famous_film():
    angles = np.linspace(0, 1.5, 200)
    quality = np.full(200, 7.0)
    quality[12] = 8.5  # top 6% for the mood, but far better rated
    index = make_index([[np.cos(a), np.sin(a), 0] for a in angles], quality=quality)
    assert ids(recommend(index, {"dark": np.array([1.0, 0, 0])}, mood="dark"))[0] == 1


def test_no_match_score_without_personal_signals():
    index = make_index([A, B])
    assert recommend(index, {})[0].match_score is None
    assert recommend(index, {}, signals={1: 1.0})[0].match_score is not None


def test_filters_and_exclusions():
    index = make_index([A, A2, B], genres=[frozenset({"Drama"}), frozenset({"Drama"}), frozenset({"Comedy"})],
                       hidden_gem=np.array([True, False, True]))
    assert ids(recommend(index, {}, genre="Comedy")) == [3]
    assert set(ids(recommend(index, {}, hidden_gems=True))) == {1, 3}
    assert set(ids(recommend(index, {}, exclude={1}))) == {2, 3}


def test_language_filter_also_limits_surprises():
    index = make_index([A, A2, B, B2, C], languages=np.array(["hi", "en", "kn", "hi", "en"]))
    for seed in (None, 1):
        assert set(ids(recommend(index, {}, languages=frozenset({"hi", "kn"}), seed=seed))) == {1, 3, 4}


def test_near_duplicates_do_not_fill_the_list():
    index = make_index([A, A, A, B], quality=np.array([8.0, 7.9, 7.8, 7.7]))
    assert set(ids(recommend(index, {}, limit=2))) == {1, 4}


def test_scores_stay_in_range_and_empty_catalogue_is_fine():
    for p in recommend(make_index([A, A2, B, B2, C]), {}, signals={1: 1.0, 3: -1.0}):
        assert 0 <= p.match_score <= 100
    assert recommend(make_index(np.ones((1, 3))), {}, exclude={1}) == []


def spread(n=400, **kw):
    return make_index([[np.cos(a), np.sin(a), 0] for a in np.linspace(0, 1.5, n)], **kw)


def test_surprise_varies_but_a_seed_is_repeatable():
    index = spread()
    draw = lambda seed: ids(recommend(index, {}, signals={1: 1.0}, limit=14, seed=seed))
    assert draw(1) == draw(1)
    assert len({tuple(draw(s)) for s in range(5)}) == 5


def test_surprise_still_favours_taste_and_marks_wild_cards():
    index = spread()
    for seed in range(20):
        picks = recommend(index, {}, signals={1: 1.0}, exclude={1}, limit=14, seed=seed)
        wild = [p for p in picks if p.why == WILD_CARD_WHY]
        assert len(picks) == len({p.movie_id for p in picks}) == 14
        assert len(wild) == 2 and picks[0] not in wild and 1 not in ids(picks)
        assert all(p.movie_id <= 90 for p in picks if p not in wild)


def test_surprise_respects_mood_and_filters():
    index = spread(genres=[frozenset({"Drama"}) if i % 2 else frozenset({"Comedy"}) for i in range(400)])
    for seed in range(10):
        got = ids(recommend(index, {"dark": np.array([1.0, 0, 0])}, mood="dark", genre="Drama", limit=14, seed=seed))
        assert len(got) == 14 and all(i % 2 == 0 and i <= 200 for i in got)


def test_surprise_with_few_films_left():
    assert set(ids(recommend(make_index([A, B]), {}, signals={1: 1.0}, limit=14, seed=1))) == {1, 2}


def test_a_list_asked_for_more_never_repeats():
    index = spread()
    first = ids(recommend(index, {}, signals={1: 1.0}, limit=14, seed=3))
    second = ids(recommend(index, {}, signals={1: 1.0}, limit=14, seed=3, shown=first))
    assert len(second) == 14 and not set(first) & set(second)
    assert ids(recommend(make_index([A, B]), {}, shown=[1, 2])) == []


def test_film_series_start_with_the_first_unwatched_film():
    index = make_index([A, A2, B], quality=np.array([7.0, 7.3, 6.0]), years=np.array([2000, 2003, 2001]), collections=np.array([9, 9, 0]))
    assert ids(recommend(index, {}, limit=2)) == [1, 3]  # and one film from a series is enough
    assert ids(recommend(index, {}, limit=1, exclude={1}, watched={1})) == [2]


def test_audience_overlap_beats_wording_and_is_explained():
    vectors = [[np.cos(a), np.sin(a), 0] for a in np.linspace(0, 1.5, 100)]
    index = make_index(vectors, audience=Audience(100, [(0, 60, 1.0)]))
    picks = recommend(index, {}, signals={1: 1.0}, exclude={1}, limit=20)
    match = next(p for p in picks if p.movie_id == 61)
    assert match.why == "Enjoyed by the same people as F1, which you loved."
    assert match.explain(["heist", "betrayal"]) == "Like F1, which you loved: heist, betrayal."


def test_audience_reaches_titles_two_links_away_but_not_strangers():
    near = Audience(5, [(0, 1, 1.0), (1, 2, 1.0)]).near(0)
    assert near[1] > near[2] > 0 and near[3] == near[4] == near[0] == 0
    assert not Audience(3, []).near(0).any()


def test_shared_director_is_explained():
    index = make_index([A, A2, B, C], directors=[frozenset({"Ann"}), frozenset({"Ann"}), frozenset(), frozenset()])
    assert recommend(index, {}, signals={1: 1.0}, exclude={1})[0].why == "By Ann, who made F1, which you loved."


def test_each_favourite_gets_a_share_of_the_list():
    a = [[1, 0.01 * i, 0] for i in range(60)]
    b = [[0, 0.03 * i, 1] for i in range(60)]
    picks = recommend(make_index(a + b), {}, signals={1: 1.0, 61: 1.0}, exclude={1, 61}, limit=20)
    assert 6 <= sum(p.movie_id > 60 for p in picks) <= 14


def test_a_far_better_later_film_may_come_before_the_first():
    films = dict(years=np.array([1979, 2015, 2001]), collections=np.array([9, 9, 0]))
    first = lambda later: ids(recommend(make_index([A, A2, B], quality=np.array([6.6, later, 5.0]), **films), {}, limit=1))
    assert first(8.0) == [2] and first(7.0) == [1]


def test_history_does_not_override_the_chosen_mood():
    # The favourites sit at one end, the mood at the other.
    index = spread(moods=[frozenset({"dark"}) if i >= 200 else frozenset() for i in range(400)])
    picks = ids(recommend(index, {"dark": np.array([0, 1.0, 0])}, mood="dark", signals={1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0}, limit=20))
    assert all(i > 200 for i in picks)
