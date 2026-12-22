"""Moods and tastes: how each is described to the embedding model, and which tags count as a direct hit."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Facet:
    label: str
    text: str
    genres: frozenset[str] = frozenset()
    keywords: frozenset[str] = frozenset()


def _f(label: str, text: str, genres: tuple = (), keywords: tuple = ()) -> Facet:
    return Facet(label, text, frozenset(genres), frozenset(keywords))


MOODS: dict[str, Facet] = {
    "mind-bending": _f("Mind-bending", "Genres: Sci-Fi, Mystery, Thriller. Themes: alternate reality, time loop, memory, identity, dreams, paradox. Reality is not what it seems and the story becomes a puzzle.",
        keywords=("time loop", "parallel realities", "alternate reality", "simulated reality", "multiverse", "dream", "surrealism", "nonlinear timeline", "time travel", "paradox", "amnesia", "memory", "perception", "philosophy", "mindfuck", "psychological thriller")),
    "dark": _f("Dark & mysterious", "Genres: Thriller, Crime, Mystery. Themes: murder, corruption, secrets, moral decay, obsession. A bleak, sinister and disturbing story.",
        ("Horror",), ("neo-noir", "film noir", "serial killer", "murder", "dystopia", "madness", "psychopath", "nihilism", "conspiracy", "dark", "gothic")),
    "atmospheric": _f("Atmospheric", "Genres: Drama, Mystery. Themes: isolation, landscape, solitude, dreamlike, slow burn. A quiet, haunting and immersive film steeped in mood and place.",
        keywords=("isolation", "loneliness", "slow burn", "slow cinema", "neo-noir", "gothic", "folk horror", "haunting", "wilderness", "surrealism", "atmospheric")),
    "feel-good": _f("Feel-good", "Genres: Comedy, Family, Romance. Themes: friendship, community, joy, kindness, new beginnings. A warm, funny, charming and uplifting story.",
        keywords=("friendship", "feel good", "feelgood", "heartwarming", "whimsical", "uplifting", "cheerful", "joyful", "road trip", "buddy comedy", "wedding")),
    "emotional": _f("Emotional", "Genres: Drama, Romance. Themes: grief, loss, love, family, healing. A deeply moving and bittersweet story about people and their relationships.",
        keywords=("grief", "loss", "love", "tearjerker", "terminal illness", "death of loved one", "loss of loved one", "family relationships", "bittersweet", "emotional", "coming of age", "father son relationship", "mother daughter relationship")),
    "intense": _f("Intense", "Genres: Thriller, Drama. Themes: survival, obsession, pressure, confrontation, desperation. A relentless, nerve-shredding story where the tension keeps mounting.",
        keywords=("survival", "obsession", "hostage", "suspense", "suspenseful", "tense", "kidnapping", "claustrophobic", "psychological thriller", "intense", "one night", "manhunt")),
    "adrenaline": _f("Adrenaline", "Genres: Action, Adventure. Themes: chase, heist, combat, martial arts, explosions. A fast, explosive thrill ride full of fights and stunts.",
        ("Action",), ("martial arts", "car chase", "heist", "shootout", "assassin", "racing", "one man army", "action hero")),
    "high": _f("High", "Genres: Comedy, Fantasy, Adventure. Themes: absurd, whimsical, stoner, marijuana, talking animals, magical world, wacky. Goofy friends wander into a colourful, trippy and wonderfully silly adventure.",
        keywords=("psychedelic", "stoner", "stoner comedy", "marijuana", "weed", "cannabis", "lsd", "hallucinogenic drug", "surrealism", "surreal", "absurd", "absurdism", "dream world", "cosmic", "whimsical", "parody", "spoof")),
}

TASTES: dict[str, Facet] = {
    "Mind-bending / philosophical": _f("Mind-bending", "Genres: Sci-Fi, Drama. Themes: philosophy, identity, consciousness, nature of reality, free will. A cerebral film that asks big questions."),
    "Sci-fi / dystopian": _f("Sci-fi", "Genres: Sci-Fi. Themes: dystopia, artificial intelligence, future, space, technology, totalitarian society.", ("Sci-Fi",)),
    "Psychological thrillers": _f("Psychological thriller", "Genres: Thriller, Mystery. Themes: psychological thriller, obsession, paranoia, manipulation, unreliable narrator."),
    "Visually spectacular / atmospheric": _f("Visual cinema", "Genres: Fantasy, Adventure, Drama. Themes: visually stunning, epic landscape, dreamlike imagery, imagination, stylised world."),
    "Dark / disturbing cinema": _f("Dark cinema", "Genres: Horror, Thriller. Themes: madness, violence, disturbing, body horror, isolation, evil."),
    "Crime / mystery": _f("Crime & mystery", "Genres: Crime, Mystery. Themes: detective, investigation, murder, gangster, police, conspiracy.", ("Crime", "Mystery")),
    "Comedy / feel-good": _f("Comedy", "Genres: Comedy. Themes: humour, friendship, romance, satire, warm-hearted fun.", ("Comedy",)),
    "Action / adventure": _f("Action & adventure", "Genres: Action, Adventure. Themes: quest, chase, battle, hero, rescue mission.", ("Action", "Adventure")),
    "Experimental / unconventional cinema": _f("Unconventional cinema", "Genres: Drama, Fantasy. Themes: surrealism, avant-garde, nonlinear, absurdism, experimental, metafiction."),
    "Emotional / existential": _f("Existential drama", "Genres: Drama. Themes: existentialism, loneliness, mortality, meaning of life, grief, regret."),
}

# Film industries, told apart by a film's original language.
INDUSTRIES: dict[str, tuple[str, frozenset[str]]] = {
    "bollywood": ("Bollywood (Hindi)", frozenset({"hi"})),
    "sandalwood": ("Sandalwood (Kannada)", frozenset({"kn"})),
    "kollywood": ("Kollywood (Tamil)", frozenset({"ta"})),
    "tollywood": ("Tollywood (Telugu)", frozenset({"te"})),
    "mollywood": ("Mollywood (Malayalam)", frozenset({"ml"})),
    "bengali": ("Bengali cinema", frozenset({"bn"})),
    "marathi": ("Marathi cinema", frozenset({"mr"})),
    "punjabi": ("Punjabi cinema", frozenset({"pa"})),
    "indian": ("All Indian cinema", frozenset({"hi", "kn", "ta", "te", "ml", "bn", "mr", "pa", "gu", "or", "as"})),
    "english": ("English-language", frozenset({"en"})),
    "korean": ("Korean cinema", frozenset({"ko"})),
    "japanese": ("Japanese cinema", frozenset({"ja"})),
    "chinese": ("Chinese and Hong Kong cinema", frozenset({"zh", "cn"})),
    "french": ("French cinema", frozenset({"fr"})),
    "spanish": ("Spanish-language", frozenset({"es"})),
    "italian": ("Italian cinema", frozenset({"it"})),
    "iranian": ("Iranian cinema", frozenset({"fa"})),
}

# TMDB's names for genres the app shows differently.
GENRE_ALIASES = {
    "Science Fiction": ["Sci-Fi"],
    # TMDB joins these for series
    "Sci-Fi & Fantasy": ["Sci-Fi", "Fantasy"],
    "Action & Adventure": ["Action", "Adventure"],
    "War & Politics": ["War"],
}


def derive_moods(genres: list[str], keywords: list[str]) -> list[str]:
    g, k = set(genres), {w.lower() for w in keywords}
    return [mood for mood, facet in MOODS.items() if facet.genres & g or facet.keywords & k]
