"""Which bank product a policy search names, and that product's own documents (decision 218).

The 698 documents are named `doc_<category>_<product>_<number>`. A search such as "Gold Plus savings
maintenance fee" ranks pages that repeat "maintenance fee" first, and the one page that states the
Gold Plus fee may not be among the ten returned. Naming the product is enough to find its pages.

Names are read from the document IDs, so nothing here lists a product by hand. The longest name in
the query wins ("Gold Plus Saver" isn't "Gold Plus"). A name two products share ("Green") is settled
by the kind of account in the query, and brings nothing when that doesn't settle it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from teller.knowledge.corpus import Document, all_documents

# Category in the ID -> words in a query that mean it.
CATEGORIES: dict[str, frozenset[str]] = {
    "business_checking_accounts": frozenset({"business", "checking"}),
    "business_credit_cards": frozenset({"business", "card", "cards", "credit"}),
    "business_savings_accounts": frozenset({"business", "savings", "saving"}),
    "buy_now_pay_later": frozenset({"bnpl", "later", "installments"}),
    "checking_accounts": frozenset({"checking"}),
    "credit_cards": frozenset({"card", "cards", "credit"}),
    "savings_accounts": frozenset({"savings", "saving"}),
}
# Not a product of its own: general, internal and how-to folders.
NOT_PRODUCTS = ("general", "logistics", "replacements", "management", "program", "roles")
GENERIC = {"account", "card", "checking", "savings"}  # the end of a name customers leave out
MAX_PRODUCTS = 2


@dataclass(frozen=True)
class Product:
    slug: str
    category: str
    name: tuple[str, ...]  # without the generic last words: ("gold", "plus")
    full: tuple[str, ...]

    @property
    def full_name(self) -> str:
        words = " ".join(self.full)
        return words if set(self.full) & GENERIC else f"{words} {self.category.split('_')[-2]}"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _split(doc_id: str) -> tuple[str, str] | None:
    m = re.fullmatch(r"(doc_.+)_\d+", doc_id)
    if not m:
        return None
    slug = m.group(1)
    for category in CATEGORIES:  # the business ones come first: they contain the others' names
        if slug.startswith(f"doc_{category}_"):
            return slug, category
    return None


@lru_cache(maxsize=1)
def catalogue() -> tuple[Product, ...]:
    out: dict[str, Product] = {}
    for d in all_documents():
        found = _split(d.id)
        if found is None or found[0] in out:
            continue
        slug, category = found
        full = _words(slug.removeprefix(f"doc_{category}_"))
        if any(w in full for w in NOT_PRODUCTS):
            continue
        name = list(full)
        while len(name) > 1 and name[-1] in GENERIC:
            name.pop()
        out[slug] = Product(slug, category, tuple(name), tuple(full))
    return tuple(out.values())


def named_products(query: str) -> list[str]:
    """The products a query names, in its order, at most `MAX_PRODUCTS`."""
    words = _words(query)
    by_name: dict[tuple[str, ...], list[Product]] = {}
    for p in catalogue():
        by_name.setdefault(p.name, []).append(p)
    longest = max((len(n) for n in by_name), default=0)
    found: list[str] = []
    i = 0
    while i < len(words):
        for n in range(min(longest, len(words) - i), 0, -1):
            sharing = by_name.get(tuple(words[i : i + n]))
            if not sharing:
                continue
            product = _settle(sharing, words[i + n : i + n + 3], set(words))
            if product and product not in found:
                found.append(product)
            i += n
            break
        else:
            i += 1
    return found[:MAX_PRODUCTS]


def _settle(sharing: list[Product], after: list[str], query: set[str]) -> str | None:
    """One product for a name: the one whose kind is named right after it, else in the query."""
    if len(sharing) == 1 and (len(sharing[0].name) > 1 or query & (GENERIC | {"saver", "bnpl"})):
        return sharing[0].slug
    exact = [
        p for p in sharing if (rest := p.full[len(p.name) :]) and tuple(after[: len(rest)]) == rest
    ]
    if len(exact) == 1:  # "Diamond Elite Account", not the Diamond Elite card
        return exact[0].slug
    for near in (set(after), query):
        business = "business" in query
        kinds = [
            p for p in sharing
            if (CATEGORIES[p.category] - {"business"}) & near
            and p.category.startswith("business") == business
        ]  # fmt: skip
        if len(kinds) == 1:
            return kinds[0].slug
    return None


def product_pages(slug: str) -> list[Document]:
    return [d for d in all_documents() if (_split(d.id) or ("",))[0] == slug]
