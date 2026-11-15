"""Who made Echem Analyzer, and where to find them (no Qt: the one place these facts live).

The About window, the start page, the toolbar and the support card all read from here, so a link or a name is
changed once.  Every URL is a constant: the app never builds a link from user data.
"""
from __future__ import annotations

from dataclasses import dataclass

AUTHOR = "Wanghley Soares Martins"
AUTHOR_INITIALS = "WM"
AUTHOR_ROLE = "Creator and maintainer"
AUTHOR_EMAIL = "me@wanghley.com"
AUTHOR_GIVEN, AUTHOR_FAMILY = "Wanghley", "Soares Martins"          # for citations (CITATION.cff must agree: a test checks)
CITATION_YEAR = 2026


@dataclass(frozen=True)
class Link:
    key: str
    label: str
    url: str
    icon: str                     # a name in ``theme._SVG``


WEBSITE = Link("website", "Website", "https://wanghley.com", "globe")
GITHUB = Link("github", "GitHub", "https://github.com/Wanghley", "github")
LINKEDIN = Link("linkedin", "LinkedIn", "https://www.linkedin.com/in/wanghley/", "linkedin")
INSTAGRAM = Link("instagram", "Instagram", "https://www.instagram.com/wanghley/", "instagram")
COFFEE = Link("coffee", "Buy me a coffee", "https://buymeacoffee.com/wanghley", "coffee")
PROJECT = Link("project", "Source and releases", "https://github.com/Wanghley/echem-analyzer", "github")

SOCIALS: tuple[Link, ...] = (WEBSITE, GITHUB, LINKEDIN, INSTAGRAM)
ALL_LINKS: tuple[Link, ...] = SOCIALS + (COFFEE, PROJECT)

# Buy Me a Coffee's own brand colours: the button keeps them in light and dark so it is recognisable at a glance.
COFFEE_BG = "#FFDD00"
COFFEE_BG_HOVER = "#FFE84D"
COFFEE_FG = "#0D0C22"

PITCH = ("Echem Analyzer is free and is built and maintained in spare time. "
         "If it saved you an afternoon at the bench, a coffee helps keep it going.")

LICENSE_NAME = "Echem Analyzer License (MIT with a citation condition)"
LICENSE_URL = PROJECT.url + "/blob/main/LICENSE"
LICENSE_LINK = Link("license", "Read the license", LICENSE_URL, "github")
LICENSE_SUMMARY = ("Free to use, share and modify. If you use Echem Analyzer in work that you publish or share (an article, thesis, report, "
                   "poster, datasheet…), you must cite it, with the version you used.")


def citation(version: str) -> str:
    """The reference to give when citing this software (APA style)."""
    return (f"{AUTHOR_FAMILY}, {AUTHOR_GIVEN[0]}. ({CITATION_YEAR}). Echem Analyzer (version {version}) [Computer software]. {PROJECT.url}")


def bibtex(version: str) -> str:
    """The same reference as a BibTeX entry."""
    key = f"{AUTHOR_FAMILY.split()[0].lower()}{CITATION_YEAR}echem"
    return (f"@misc{{{key},\n  author = {{{AUTHOR_FAMILY}, {AUTHOR_GIVEN}}},\n  title = {{Echem Analyzer}},\n  year = {{{CITATION_YEAR}}},\n"
            f"  version = {{{version}}},\n  note = {{Computer software}},\n  url = {{{PROJECT.url}}}\n}}")
