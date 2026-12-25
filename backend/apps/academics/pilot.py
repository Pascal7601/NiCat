"""Resolve legacy mock identifiers and catalogue slugs without moving existing records."""
from django.core.management.base import CommandError
from django.utils.text import slugify

from .models import Unit

PILOTS = {
    "Data Structures and Algorithms": "mmu-bbit-dsa",
    "Internet Application Programming": "mmu-bbit-iap",
    "E-Commerce": "mmu-bbit-ecommerce",
}


def pilot_slugs(title):
    return ("mmu-bbit-" + slugify(title), PILOTS[title])


def pilot_unit(title, preferred=None):
    slugs = pilot_slugs(title)
    # Compose runs the catalogue seed on every startup. Keep an existing
    # catalogue placement intact even if an older mock used a second slug.
    if preferred is None:
        catalogue = Unit.objects.filter(slug=slugs[0], title=title).first()
        if catalogue:
            return catalogue
    matches = list(Unit.objects.filter(slug__in=slugs))
    if len(matches) > 1 or any(unit.title != title for unit in matches):
        raise CommandError(f"Conflicting pilot units for {title}. Inspect before importing.")
    if matches:
        return matches[0]
    if preferred and preferred not in slugs:
        raise CommandError(f"Unknown pilot identifier for {title}")
    return Unit.objects.create(title=title, slug=preferred or slugs[0])
