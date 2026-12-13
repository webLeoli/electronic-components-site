"""Text measures shared by the detectors."""
import statistics
from collections import Counter


def shingles(words, k=5):
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 0.0


def template_bigrams(pages, share):
    """Word pairs that appear on at least `share` of the given pages: the template."""
    df = Counter()
    for words in pages:
        df.update(set(zip(words, words[1:])))
    floor = max(2, share * len(pages))
    return {pair for pair, n in df.items() if n >= floor}


def own_words(words, template):
    """How many words of a page are not part of text it shares with its sibling pages."""
    shared = [False] * len(words)
    for i in range(len(words) - 1):
        if (words[i], words[i + 1]) in template:
            shared[i] = shared[i + 1] = True
    return shared.count(False)


def own_word_counts(texts_by_url, min_pages, share):
    """{url: words outside the type's template}. With too few sibling pages there is no
    template to subtract, so the full word count is used."""
    pages = list(texts_by_url.values())
    if len(pages) < min_pages:
        return {url: len(words) for url, words in texts_by_url.items()}
    template = template_bigrams(pages, share)
    return {url: own_words(words, template) for url, words in texts_by_url.items()}


def median(values):
    values = list(values)
    return statistics.median(values) if values else 0
