"""W-120: a quoted "«X» erstattes med «Y»" lead covers the text it names, not the whole law.

The global text-replace production lowered every such lead as one replacement
throughout the law. Most of them name their provisions. Pinned here: the scope
reader, what the walk lowers or refuses from it, and the text that the pension
act for the Storting keeps.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from lawvm.core.ir import IRNode, IRStatute, LegalOperation
from lawvm.core.semantic_types import IRNodeKind, StructuralAction
from lawvm.norway.grafter import (
    NO_PARSE_ADDRESSED_SUBSTITUTION_ADDRESS_LIST_UNRESOLVED,
    NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
    NO_REPLAY_SUBSTITUTION_TERM_NOT_UNIQUELY_PRESENT,
    NO_SUBSTITUTION_PROVENANCE_TAG,
    _no_quoted_substitution_scope,
    apply_no_ops,
    iter_no_document_change_ops,
)
from lawvm.norway.replay import replay_no_to_pit
from lawvm.norway.sources import iter_no_amendment_artifacts
from lawvm.replay_adjudication import CompileAdjudication

_BASE = "no/lov/2011-12-16-60"
_SOURCE = "no/lovtid/2014-12-19-73"
_LAW = "I lov 16. desember 2011 nr. 60 om pensjonsordning gjøres følgende endringer:"
_ANNOUNCED = (
    "I følgende bestemmelser skal ordet «uførepensjon» erstattes med «midlertidig uførepensjon eller uførepensjon»:"
)


def _lower(
    *leads: str, css: str = "defaultP", law: str = _LAW
) -> tuple[dict[str, list[LegalOperation]], list[CompileAdjudication]]:
    members = "".join(f'<article class="{css}">{lead}</article>' for lead in leads)
    opener = f'<article class="legalP">{law}</article>' if law else ""
    html = (
        '<html lang="nb"><body><main><section class="section" data-name="kapI"><h2>I</h2>'
        f"{opener}{members}</section></main></body></html>"
    ).encode()
    adjudications: list[CompileAdjudication] = []
    return dict(iter_no_document_change_ops(html, _SOURCE, adjudications_out=adjudications)), adjudications


def _writes(ops: list[LegalOperation]) -> list[tuple[str, str, str | None]]:
    rows = []
    for op in ops:
        assert op.action is StructuralAction.TEXT_PATCH and op.text_patch is not None
        path = "/".join(f"{kind}:{label}" for kind, label in op.target.path)
        rows.append((path, op.text_patch.selector.match_text, op.text_patch.replacement))
    return rows


def _refusals(adjudications: list[CompileAdjudication]) -> list[tuple[str, object, object]]:
    return [
        (a.kind, (a.detail or {}).get("refusal"), (a.detail or {}).get("blocking"))
        for a in adjudications
        if a.kind.startswith(("no_parse_whole_law_substitution", "no_parse_addressed_substitution"))
    ]


def test_no_w120_announced_list_in_the_next_node_lowers_at_its_addresses_only() -> None:
    """The witness, `2014-12-19-73`: four provisions, then the next instruction."""
    grouped, adjudications = _lower(
        _ANNOUNCED,
        "§ 2-2 tredje ledd første punktum, § 3-4 andre ledd femte punktum, § 3-4 fjerde ledd og § 4-4 tredje ledd.",
        "I § 2-2 tredje ledd andre punktum skal ordet «uførepensjonen» erstattes med ordet «uføreytelsen».",
    )
    old, new = "uførepensjon", "midlertidig uførepensjon eller uførepensjon"
    assert list(grouped) == [_BASE]
    assert _writes(grouped[_BASE]) == [
        ("section:2-2/subsection:3/sentence:1", old, new),
        ("section:3-4/subsection:2/sentence:5", old, new),
        ("section:3-4/subsection:4", old, new),
        ("section:4-4/subsection:3", old, new),
        ("section:2-2/subsection:3/sentence:2", "uførepensjonen", "uføreytelsen"),
    ]
    for op in grouped[_BASE]:
        tags = op.provenance_tags or ()
        assert NO_SUBSTITUTION_PROVENANCE_TAG in tags and "scope:global" not in tags
    # One announcement is one group: apply reads the announced terms from it.
    assert len({op.group_id for op in grouped[_BASE]}) == 2
    assert _refusals(adjudications) == []


def test_no_w120_announced_list_may_run_over_several_nodes_and_stops_at_the_next_instruction() -> None:
    """`2018-12-20-113` prints one provision per node."""
    grouped, adjudications = _lower(
        "I følgende bestemmelser erstattes benevnelsen «Statens strålevern» med «Direktoratet»:",
        "§ 15 tredje ledd",
        "§ 19 første ledd og andre ledd første punktum",
        "§ 22 oppheves.",
    )
    ops = [op for op in grouped[_BASE] if op.action is StructuralAction.TEXT_PATCH]
    assert [path for path, _, _ in _writes(ops)] == [
        "section:15/subsection:3",
        "section:19/subsection:1",
        "section:19/subsection:2/sentence:1",
    ]
    # The instruction behind the list is still read as its own lead.
    assert [
        op.target.path for op in grouped[_BASE] if op.action is StructuralAction.REPEAL
    ] == [(("section", "22"),)]
    assert _refusals(adjudications) == []


def test_no_w120_announced_terms_pair_by_position() -> None:
    """`2005-06-17-94`: the global pattern paired «burettsregisteret» with «grunnbok», the wrong word."""
    grouped, _ = _lower(
        "I følgende bestemmelser skal begrepene «burettsregister» og «burettsregisteret» "
        "erstattes med «grunnbok» og «grunnboka»:",
        "§ 6-2 første ledd.",
    )
    assert _writes(grouped[_BASE]) == [
        ("section:6-2/subsection:1", "burettsregister", "grunnbok"),
        ("section:6-2/subsection:1", "burettsregisteret", "grunnboka"),
    ]


@pytest.mark.parametrize(
    ("lead", "base", "path"),
    [
        # An address between the citation and the verb (`2014-06-20-24`, `2003-03-14-15`).
        (
            "I lov 18. desember 2009 nr. 131 om sosiale tjenester § 38 tredje ledd skal ordet «A» erstattes med «B».",
            "no/lov/2009-12-18-131",
            "section:38/subsection:3",
        ),
        # No leading "I" (`2009-06-19-74`).
        ("§ 63 første ledd erstattes «A» med «B».", _BASE, "section:63/subsection:1"),
    ],
)
def test_no_w120_address_ahead_of_the_verb_is_the_scope(lead: str, base: str, path: str) -> None:
    grouped, adjudications = _lower(lead)
    assert {act: _writes(ops) for act, ops in grouped.items()} == {base: [(path, "A", "B")]}
    assert _refusals(adjudications) == []


@pytest.mark.parametrize(
    ("leads", "kind", "refusal"),
    [
        # A heading in the list: the scanner stops, and the list refuses whole.
        (
            ("I følgende bestemmelser skal «A» erstattes med «B»:", "§ 6-2 første ledd, 14-9 overskriften og 14-9 tredje ledd."),
            NO_PARSE_ADDRESSED_SUBSTITUTION_ADDRESS_LIST_UNRESOLVED,
            None,
        ),
        # The second node of a list the scanner cannot finish is not dropped.
        (
            ("I følgende bestemmelser skal «A» erstattes med «B»:", "§ 6-2 første ledd", "§ 14-9 overskriften"),
            NO_PARSE_ADDRESSED_SUBSTITUTION_ADDRESS_LIST_UNRESOLVED,
            None,
        ),
        # An announcement with no list behind it.
        (
            ("I følgende bestemmelser skal «A» erstattes med «B»:", "Loven trer i kraft straks."),
            NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
            "address_list_not_found",
        ),
        # The three corpus leads the grammar does not read.
        (
            ("§§ 58 til 60, 63 til 65 og 67 til 74 endres slik at: uttrykket «A» erstattes med «B», «C» erstattes med «D».",),
            NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
            "address_unread",
        ),
        (
            ("I §§ 11, 101 og 194 erstattes «legeme» med «kropp» og «legemet» med kroppen.",),
            NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
            "text_after_terms_unread",
        ),
        (
            (
                "§ 3-24 første ledd oppheves. Nåværende andre til fjerde ledd blir første til tredje ledd. "
                "I bokstavene b og c i andre ledd erstattes ordet «A» med «B».",
            ),
            NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
            "address_unread",
        ),
        # No scope at all is not a statement that the whole law is meant.
        (("Ordet «A» erstattes med «B».",), NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN, "scope_not_stated"),
        # A list of laws that also names a provision is not whole laws.
        (
            ("I følgende lover skal «A» erstattes med «B»: lov 17. juni 2005 nr. 64 om barnehager § 2.",),
            NO_PARSE_WHOLE_LAW_SUBSTITUTION_SCOPE_UNPROVEN,
            "law_list_names_provisions",
        ),
    ],
)
def test_no_w120_a_scope_that_cannot_be_read_refuses_and_writes_nothing(
    leads: tuple[str, ...], kind: str, refusal: str | None
) -> None:
    grouped, adjudications = _lower(*leads)
    assert [op for ops in grouped.values() for op in ops] == []
    assert _refusals(adjudications) == [(kind, refusal, True)]


def test_no_w120_whole_laws_still_lower_when_the_sentence_says_so() -> None:
    """`2022-06-10-39`. A ``§`` inside a quoted term is content, not an address."""
    grouped, adjudications = _lower(
        "I følgende lover skal «friskolelova» erstattes med «privatskolelova» og «friskolelova § 2» med "
        "«privatskolelova § 2»: lov 17. juni 2005 nr. 64 om barnehager lov 18. juni 2021 nr. 97 om barnevern",
        css="legalP",
        law="",
    )
    assert sorted(grouped) == ["no/lov/2005-06-17-64", "no/lov/2021-06-18-97"]
    for ops in grouped.values():
        assert [op.target.path for op in ops] == [(), ()]
        assert all("scope:global" in (op.provenance_tags or ()) for op in ops)
    assert _refusals(adjudications) == []


def test_no_w120_scope_is_exactly_one_of_three() -> None:
    whole = _no_quoted_substitution_scope(
        "I følgende lover skal «A» erstattes med «B»:", following_texts=[], payload_text="lov 17. juni 2005 nr. 64"
    )
    assert (whole.addressed, whole.refusal, whole.list_node_count) == (None, "", 0)
    listed = _no_quoted_substitution_scope(_ANNOUNCED, following_texts=["§ 4-4 tredje ledd."], payload_text="")
    assert listed.addressed is not None and (listed.refusal, listed.list_node_count) == ("", 1)
    missing = _no_quoted_substitution_scope(_ANNOUNCED, following_texts=[], payload_text="")
    assert missing.addressed is None and missing.refusal == "address_list_not_found"


def _ledd(label: str, text: str) -> IRNode:
    return IRNode(kind=IRNodeKind.SUBSECTION, label=label, text=text)


def test_no_w120_text_outside_the_named_provisions_survives_parse_and_apply() -> None:
    """The full path: § 5-1 is not in the list, and it already prints the new words."""
    statute = IRStatute(
        statute_id=_BASE,
        title="Pensjonsloven",
        body=IRNode(
            kind=IRNodeKind.BODY,
            children=(
                IRNode(
                    kind=IRNodeKind.SECTION,
                    label="4-4",
                    children=(_ledd("1", "Første."), _ledd("2", "Andre."), _ledd("3", "Den som mottar uførepensjon.")),
                ),
                IRNode(
                    kind=IRNodeKind.SECTION,
                    label="5-1",
                    children=(_ledd("1", "Kapitlet gjelder midlertidig uførepensjon og uførepensjon."),),
                ),
            ),
        ),
    )
    grouped, _ = _lower(_ANNOUNCED, "§ 4-4 tredje ledd.")
    sections = {section.label: section for section in apply_no_ops(statute, grouped[_BASE]).body.children}
    assert sections["4-4"].children[2].text == "Den som mottar midlertidig uførepensjon eller uførepensjon."
    assert sections["5-1"].children[0].text == "Kapitlet gjelder midlertidig uførepensjon og uførepensjon."


def _no_farchive_path() -> Path | None:
    root = os.environ.get("LAWVM_CANONICAL_DATA_ROOT")
    if root:
        candidate = Path(root) / "data" / "norway.farchive"
        if candidate.exists():
            return candidate
    fallback = Path(__file__).resolve().parent.parent / "data" / "norway.farchive"
    return fallback if fallback.exists() else None


_NO_FARCHIVE_PATH = _no_farchive_path()
_CORPUS = pytest.mark.skipif(
    _NO_FARCHIVE_PATH is None,
    reason="norway.farchive not available (set LAWVM_CANONICAL_DATA_ROOT)",
)


@_CORPUS
def test_no_w120_corpus_witness_pension_act_is_changed_where_the_act_says() -> None:
    from tests.norway_index_cache import cached_no_amendment_index

    assert _NO_FARCHIVE_PATH is not None
    replay = replay_no_to_pit(
        _BASE, as_of="2026-07-10", data_dir=_NO_FARCHIVE_PATH, index=cached_no_amendment_index(_NO_FARCHIVE_PATH)
    )
    assert replay.replayed is not None
    texts: dict[str, str] = {}

    def walk(node: IRNode, path: str) -> None:
        if node.kind in (IRNodeKind.SECTION, IRNodeKind.SUBSECTION, IRNodeKind.SENTENCE):
            path = f"{path}/{node.label}" if node.kind is not IRNodeKind.SECTION else (node.label or "")
        texts[path] = texts.get(path, "") + " " + (node.text or "")
        for child in node.children:
            walk(child, path)

    walk(replay.replayed.body, "")
    new = "midlertidig uførepensjon eller uførepensjon"
    assert "midlertidig midlertidig" not in " ".join(texts.values()).lower()
    # § 8-5 is rewritten in full by the same act and brings the phrase in its own text.
    assert {path for path, text in texts.items() if new in text} == {"2-2/3/1", "3-4/2/5", "8-5/1/3"}
    # The other two named provisions print the word twice and the act does not say
    # which. They refuse, and Lovdata's own text does not settle it: it changes the
    # first occurrence in § 4-4 and neither in § 3-4.
    assert [
        (a.detail or {}).get("target")
        for a in replay.adjudications
        if a.kind == NO_REPLAY_SUBSTITUTION_TERM_NOT_UNIQUELY_PRESENT and (a.detail or {}).get("reason") == "multiple"
    ] == ["section:3-4/subsection:4", "section:4-4/subsection:3"]


@_CORPUS
def test_no_w120_corpus_every_whole_law_replacement_says_it_covers_laws() -> None:
    """A structural pin over every act, not a count."""
    assert _NO_FARCHIVE_PATH is not None
    leads = set()
    for artifact in iter_no_amendment_artifacts(_NO_FARCHIVE_PATH):
        for _base, ops in iter_no_document_change_ops(artifact.payload, artifact.logical_id, adjudications_out=[]):
            for op in ops:
                if op.action is StructuralAction.TEXT_PATCH and not op.target.path:
                    assert op.source is not None
                    leads.add((artifact.logical_id, op.source.raw_text or ""))
    assert leads
    for source_id, lead in leads:
        assert lead.lower().startswith("i følgende lover "), (source_id, lead[:200])
