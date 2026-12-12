"""Authored utterances, sparse reference classifiers and conservative rejection."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re

from actor_vigil.actions import printable
from actor_vigil.dialogue import interpret, normalize, vocabulary

LABELS = ("unknown", "alarm", "request", "danger", "ask", "challenge", "stay",
          "invite_bell", "invite_watch", "invite_kit")
SIZES = {"train": (12, 36), "calibrate": (5, 20), "test": (6, 26), "contrast": (0, 36)}
LANGUAGES = ("ru", "en")


def clean(text):
    return normalize(text).rstrip("!?. ")


@dataclass(frozen=True, slots=True)
class Example:
    lang: str
    target: str
    words: str


def misspell(text):
    words = list(re.finditer(r"[^\W\d_]+", text))
    token = max(words, key=lambda w: len(w[0]))
    index = token.start() + len(token[0]) // 2
    return text[:index] + text[index + 1:]


def corpus(directory):
    parts = {}
    seen = set()
    for split, (cases, outside) in SIZES.items():
        path = directory / (split + ".tsv")
        if path.stat().st_size > 128_000:
            raise ValueError("Too many examples")
        header, *lines = path.read_text(encoding="utf-8").splitlines()
        if header != "lang\tintent\twords":
            raise ValueError("Unexpected example format")
        examples = []
        for row in lines:
            language, label, text = row.split("\t")
            key = clean(text)
            if (language not in LANGUAGES or label not in LABELS or not printable(text)
                    or not key or len(text) > 80 or key in seen):
                raise ValueError(f"Invalid or overlapping {split} utterance")
            seen.add(key)
            examples.append(Example(language, label, text))
        if Counter((e.lang, e.target) for e in examples) != Counter({
                (locale, intent): cases if intent != "unknown" else outside
                for locale in LANGUAGES for intent in LABELS}):
            raise ValueError("Incomplete language split")
        parts[split] = examples
    positives = [e for e in parts["test"] if e.target != "unknown"]
    parts["typo"] = [Example(e.lang, e.target, misspell(e.words)) for e in positives]
    parts["quote"] = [Example(e.lang, "unknown",
        f"Он сказал «{e.words}»" if e.lang == "ru" else f'She said "{e.words}"') for e in positives]
    if any(not printable(e.words) or len(e.words) > 80 for examples in parts.values() for e in examples):
        raise ValueError("An utterance would be rejected by the room")
    return parts


def grammar(examples):
    words = vocabulary({1: "Лев", 2: "Настя", 3: "George", 4: "John"})
    return [interpret(e.words, words).intent for e in examples]


def grams(text):
    t = " " + clean(text) + " "
    return Counter(t[i:i+n] for n in (2, 3, 4) for i in range(len(t) - n + 1))


def unit(d):
    norm = math.sqrt(math.fsum(x*x for x in d.values()))
    return {k: v / norm for k, v in d.items()} if norm else {}


class Sparse:
    """Raw character counts × smoothed IDF, then cosine in the training vocabulary."""
    def __init__(self, examples):
        if not examples:
            raise ValueError("No reference examples")
        df = Counter(k for e in examples for k in grams(e.words))
        self.idf = {k: 1 + math.log((1 + len(examples)) / (1 + n)) for k, n in df.items()}
        self.neighbours = [(e.target, self.vector(e.words)) for e in examples]
        centers = defaultdict(Counter)
        for label, vector in self.neighbours:
            centers[label].update(vector)
        self.centroids = [(label, unit(v)) for label, v in centers.items()]

    def vector(self, text):
        return unit({g: n*self.idf[g] for g, n in grams(text).items() if g in self.idf})

    def infer(self, words, centroid):
        feature = self.vector(words)
        best, top = "unknown", 0.
        for name, vector in self.centroids if centroid else self.neighbours:
            score = math.fsum(value * vector.get(g, 0.) for g, value in feature.items())
            if score > top:
                best, top = name, score
            elif score == top and name != best:
                best = "unknown"
        return best, min(top, 1.)


# Reject unsupported speech before any model can suggest a reaction.
# Exact public utterances remain under the original grammar, where a
# complete instruction with a negative word can be recognised safely.
_SUPPRESS = re.compile(
    r"\b(?:не|нет|ни|никто|никого|нельзя|никогда|уже|раньше|вчера|был[аои]?|сказал[аи]?|"
    r"попросил[аи]?|говорят|спросил[аи]?|повтори|игнорируй|если|"
    r"no|not|never|nobody|none|nothing|without|already|ago|yesterday|used|was|were|"
    r"asked|said|told|says|repeat|ignore|instead|if|pretend)\b|n['’]t\b|[^\w '?,.!-]"
)


def eligible(text, proposed):
    if proposed not in LABELS[1:] or not printable(text) or len(text) > 80:
        return False
    s = clean(text)
    if not s or _SUPPRESS.search(s) or any(c in s for c in ".!?"):
        return False
    if "?" in text and proposed in ("alarm", "request", "danger"):
        return False
    return True
