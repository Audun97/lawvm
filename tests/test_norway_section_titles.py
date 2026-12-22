"""W-121: a section title keeps the punctuation the source prints at its end.

The parser took the section number off the front of a header and trimmed the far
end as well, so "… regnskaper mv." became "… regnskaper mv". Base acts,
consolidations and amending acts all went through the same rule, and the verify
lane does not compare section titles, so no divergence row showed it.
"""

from __future__ import annotations

import pytest

from lawvm.core.ir import IRNode, IRStatute
from lawvm.core.semantic_types import IRNodeKind
from lawvm.norway.grafter import (
    _no_section_title,
    apply_no_ops,
    iter_no_document_change_ops,
    parse_no_statute,
)

_BASE = "no/lov/2025-01-01-1"


@pytest.mark.parametrize(
    ("header", "label", "title"),
    [
        ("§ 9-1. Plikt til å utarbeide adskilte regnskaper mv.", "9-1", "Plikt til å utarbeide adskilte regnskaper mv."),
        ("§ 10. Etterfølgende visitasjon m.v.", "10", "Etterfølgende visitasjon m.v."),
        ("§ 12 Skatteplikt o.a.", "12", "Skatteplikt o.a."),
        ("§ 3: Hvem loven gjelder for:", "3", "Hvem loven gjelder for:"),
        # The separator behind the number still goes, whatever it is.
        ("§ 4 - Formål", "4", "Formål"),
        ("§ 5. Formål", "5", "Formål"),
        # A number and nothing else is no title.
        ("§ 202.", "202", ""),
        # A header the label does not open is left as the source prints it.
        ("§ 33 E. Rett til fri ved militærtjeneste m.v.", "33E", "§ 33 E. Rett til fri ved militærtjeneste m.v."),
        ("Uten nummer.", "", "Uten nummer."),
    ],
)
def test_no_w121_only_the_number_and_its_separator_leave_the_header(header: str, label: str, title: str) -> None:
    assert _no_section_title(header, label) == title


def _title(statute: IRStatute, label: str) -> str:
    stack: list[IRNode] = [statute.body]
    while stack:
        node = stack.pop()
        if node.kind is IRNodeKind.SECTION and node.label == label:
            return next(child.text or "" for child in node.children if child.kind is IRNodeKind.HEADING)
        stack.extend(node.children)
    raise AssertionError(label)


def test_no_w121_titles_survive_base_parse_amendment_parse_and_apply() -> None:
    base = """<html lang="nb"><body><main class="documentBody" data-lovdata-URL="NL/lov/2025-01-01-1">
      <section class="section" data-name="kap1"><h2>Kapittel 1. Innledning</h2>
        <article class="legalArticle" data-name="§1"><h3 class="legalArticleHeader">§ 1. Virkeområde mv.</h3><article class="legalP">Loven gjelder.</article></article>
        <article class="legalArticle" data-name="§2"><h3 class="legalArticleHeader">§ 2. Formål</h3><article class="legalP">Gammel tekst.</article></article>
      </section></main></body></html>""".encode()
    amendment = f"""<html lang="nb"><body>
      <article class="document-change" data-document="{_BASE.removeprefix("no/")}">
        <article class="change" data-change-part="{_BASE.removeprefix("no/")}/§2">
          <article class="defaultP">§ 2 skal lyde:</article>
          <article class="futureLegalArticle" data-name="§2">
            <span class="futureLegalArticleHeader">§ 2. Formål, definisjoner m.m.</span>
            <article class="legalP">Ny tekst.</article>
          </article>
        </article>
      </article></body></html>""".encode()
    statute = parse_no_statute(base, _BASE)
    assert _title(statute, "1") == "Virkeområde mv."
    ops = [op for _, group in iter_no_document_change_ops(amendment, "no/lovtid/2025-02-02-5") for op in group]
    updated = apply_no_ops(statute, ops)
    assert _title(updated, "1") == "Virkeområde mv."
    assert _title(updated, "2") == "Formål, definisjoner m.m."
