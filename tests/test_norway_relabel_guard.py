"""W-115: a ``skal lyde`` lead is withdrawn when the relabel that vacates its label did not lower.

"§ 7 annet ledd skal lyde:" followed by "Nåværende annet ledd blir nytt tredje
ledd." is one instruction in two leads. Three planes are pinned here: the reader
(which standing provisions a relabel sentence says move), the walk's post-pass
(which leads it withdraws, and which it leaves), and the apply seam (what the
withdrawal saves, and the address-path INSERT that no longer builds a container).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from lawvm.core.ir import IRNode, IRStatute, LegalAddress, LegalOperation, OperationSource
from lawvm.core.semantic_types import IRNodeKind, StructuralAction
from lawvm.norway.grafter import (
    NO_ADDRESS_PATH_PROVENANCE_TAG,
    NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED,
    NO_REPLAY_ADDRESS_PATH_TARGET_REFUSED,
    _no_relabel_sentence,
    apply_no_ops,
    iter_no_document_change_ops,
)
from lawvm.norway.replay import replay_no_to_pit
from lawvm.norway.sources import iter_no_amendment_artifacts, load_no_amendment_bytes
from lawvm.replay_adjudication import CompileAdjudication

_BASE = "no/lov/1992-12-04-127"
_OTHER_BASE = "no/lov/1980-06-13-24"
_SOURCE = "no/lovtid/2000-01-14-5"


def _moves(lead: str) -> list[tuple[str, tuple[str, ...], str, tuple[tuple[str, str], ...], bool]]:
    return [
        (move.kind, move.labels, move.section, move.containers, move.rewritten)
        for move in _no_relabel_sentence(lead).moves
    ]


@pytest.mark.parametrize(
    ("lead", "moves"),
    [
        # A sentence that names no section: the level and the standing labels.
        ("Nåværende annet ledd blir nytt tredje ledd.", [("subsection", ("2",), "", (), False)]),
        ("Noverande fjerde og femte ledd blir femte og nytt sjette ledd.", [("subsection", ("4", "5"), "", (), False)]),
        ("Tidligere tredje, fjerde og femte punktum blir fjerde, femte og nytt sjette punktum.", [("sentence", ("3", "4", "5"), "", (), False)]),
        ("Nåværende bokstav c til g blir bokstav a til e.", [("item", ("c", "d", "e", "f", "g"), "", (), False)]),
        ("Nåverande nr. 2 og 3 blir ny nr. 3 og 4.", [("item", ("2", "3"), "", (), False)]),
        # No currency word, a bare-letter destination, a stray comma, "blir til".
        ("Annet ledd blir nytt tredje ledd.", [("subsection", ("2",), "", (), False)]),
        ("Nåværende bokstav c, d og e blir d, e og f.", [("item", ("c", "d", "e"), "", (), False)]),
        ("Nåværende nr. 8 til 11, blir nye nr. 9 til 12.", [("item", ("8", "9", "10", "11"), "", (), False)]),
        ("Noverande andre ledd blir til tredje ledd.", [("subsection", ("2",), "", (), False)]),
        # The section on either side of the currency word, after the steps, or with its ledd.
        ("Nåværende § 18 annet ledd blir § 18 tredje ledd.", [("subsection", ("2",), "18", (), False)]),
        ("§ 2 første ledd nåværende andre punktum blir nytt tredje punktum.", [("sentence", ("2",), "2", (("subsection", "1"),), False)]),
        ("Nåværende første ledd i § 24 blir annet ledd.", [("subsection", ("1",), "24", (), False)]),
        # A ledd that becomes a sentence still leaves its label.
        ("Nåværende annet ledd blir første ledd nytt annet punktum.", [("subsection", ("2",), "", (), False)]),
        # Sections: a spaced letter in either case, a list, a range, two clauses.
        ("Nåværende § 73 a blir ny § 73 b.", [("section", ("73a",), "", (), False)]),
        ("Noverande § 54 A blir ny § 54 B.", [("section", ("54A",), "", (), False)]),
        ("Nåværende §§ 4-9, 4-10 og 4-11 blir henholdsvis §§ 4-10, 4-11 og ny 4-12.", [("section", ("4-9", "4-10", "4-11"), "", (), False)]),
        ("Nåværende §§ 24 til 26 blir nye §§ 26 til 28.", [("section", ("24", "25", "26"), "", (), False)]),
        (
            "Nåværende § 4-10 blir § 4-11 og nåværende § 4-11 blir § 4-12.",
            [("section", ("4-10",), "", (), False), ("section", ("4-11",), "", (), False)],
        ),
        # A heading change keeps the moved text, so it is no rewrite.
        ("Nåværende § 2-9 blir ny § 2-10 som får tittelen: Krav", [("section", ("2-9",), "", (), False)]),
        # Chapters, alone and with their sections.
        ("Nåværende kapittel 9 blir nytt kapittel 10.", [("chapter", ("9",), "", (), False)]),
        (
            "Nåværende kapittel II a, §§ 9 c, 9 d og 9 e blir nytt kapittel II b, §§ 9 e, 9 f og 9 g.",
            [("chapter", ("IIa",), "", (), False), ("section", ("9c", "9d", "9e"), "", (), False)],
        ),
        # A repeal clause ahead of the move says where the move is.
        ("§ 2 annet ledd oppheves. Nåværende tredje ledd blir annet ledd.", [("subsection", ("3",), "2", (), False)]),
        ("§ 8 første ledd blir oppheva. Noverande andre til fjerde ledd blir første til tredje ledd.", [("subsection", ("2", "3", "4"), "8", (), False)]),
        (
            "§ 7 første ledd annet punktum oppheves. Nåværende tredje punktum blir annet punktum.",
            [("sentence", ("3",), "7", (("subsection", "1"),), False)],
        ),
        ("§ 48 annet ledd oppheves, og tredje ledd blir nytt annet ledd.", [("subsection", ("3",), "48", (), False)]),
        ("§ 5 nr. 4 oppheves. Nåværende nr. 5 til nr. 7 blir nr. 4 til nr. 6.", [("item", ("5", "6", "7"), "5", (), False)]),
        # "og skal lyde": the moved text is replaced as well.
        ("Nåværende annet ledd blir tredje ledd og skal lyde:", [("subsection", ("2",), "", (), True)]),
        ("Nåværende fjerde ledd blir nytt femte ledd, og skal lyde:", [("subsection", ("4",), "", (), True)]),
        ("Nåværende § 3-3 blir ny § 3-3a som skal lyde:", [("section", ("3-3",), "", (), True)]),
        ("Nåværende §§ 12 og 13 blir §§ 11 og 12 og skal lyde:", [("section", ("12", "13"), "", (), True)]),
    ],
)
def test_no_w115_reader_reads_which_standing_provisions_a_sentence_moves(lead: str, moves: list[object]) -> None:
    read = _no_relabel_sentence(lead)
    assert _moves(lead) == moves
    assert read.unread == ()


@pytest.mark.parametrize(
    "lead",
    [
        # Says something becomes a provision; the source side is not read to its end.
        "Det som er andre ledd i dag blir tredje ledd.",
        "Gjeldende § 10-4 om sletting av opplysninger blir § 10-5.",
        "Nåværende annet ledd til fjerde ledd blir tredje til femte ledd.",
        "4. I lov 1. juli 1927 nr. 3 om veddemål ved totalisator blir § 10 ny § 11.",
        "Nåværende kapitler 3 til 9 blir kapitler 4 til 9 og nytt kapittel 10.",
        # ``siste`` counts what is standing; a count is not a label.
        "Nåværende siste ledd blir nytt fjerde ledd.",
        # A source that carries a newness marker is not standing text.
        "Nytt annet ledd blir tredje ledd.",
    ],
)
def test_no_w115_reader_marks_a_relabel_it_cannot_read_as_unread(lead: str) -> None:
    read = _no_relabel_sentence(lead)
    assert read.moves == ()
    assert len(read.unread) == 1


@pytest.mark.parametrize(
    "lead",
    [
        # The nynorsk law switch, which W-65's substring test took for a relabel.
        "I lov 17. juli 1998 nr. 61 om grunnskolen blir det gjort følgjande endringar:",
        "2. Lov 8. februar 1980 nr. 2 om pant blir endra slik:",
        # Commencement and substitution prose.
        "Lova blir sett i verk frå den tid Kongen fastset.",
        "I følgende bestemmelser blir «sysselmannen» endret til «sysselmesteren»:",
        # A nynorsk repeal.
        "§ 14 siste ledd blir oppheva.",
        "§§ 10, 11 og 12 blir oppheva.",
        # ``blir`` behind the colon is statute prose.
        "§ 20 nr. 2 og 3 skal lyde: Blir hun på ny enke, gjelder første ledd.",
        "§ 7 annet ledd skal lyde:",
    ],
)
def test_no_w115_reader_reads_nothing_into_a_sentence_that_is_no_relabel(lead: str) -> None:
    read = _no_relabel_sentence(lead)
    assert read.moves == ()
    assert read.unread == ()


def _amendment(members: str, *, targets: tuple[str, ...] = ("lov/1992-12-04-127",)) -> bytes:
    declared = "".join(f"<li>{target}</li>" for target in targets)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html lang="nb">
  <body>
    <dd class="changesToDocuments"><ul>{declared}</ul></dd>
    <dd class="dateInForce">2000-01-20</dd>
    <main>
      <section data-name="kapI">
        <article class="legalP">I lov av 4. desember 1992 nr. 127 om kringkasting gjøres følgende endringer:</article>
{members}
      </section>
    </main>
  </body>
</html>
""".encode("utf-8")


def _lower(
    members: str, *, targets: tuple[str, ...] = ("lov/1992-12-04-127",), base: str = _BASE
) -> tuple[list[LegalOperation], list[CompileAdjudication]]:
    adjudications: list[CompileAdjudication] = []
    grouped = dict(
        iter_no_document_change_ops(_amendment(members, targets=targets), _SOURCE, adjudications_out=adjudications)
    )
    return list(grouped.get(base, [])), adjudications


def _shape(op: LegalOperation) -> tuple[str, str]:
    return str(getattr(op.action, "value", op.action)), "/".join(f"{kind}:{label}" for kind, label in op.target.path)


def _withdrawals(adjudications: list[CompileAdjudication]) -> list[tuple[str, str, tuple[str, ...], tuple[str, ...]]]:
    return [
        (
            str((a.detail or {})["source_excerpt"]),
            str((a.detail or {})["refusal"]),
            tuple((a.detail or {})["moved"]),
            tuple((a.detail or {})["withdrawn_targets"]),
        )
        for a in adjudications
        if a.kind == NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED
    ]


@pytest.mark.parametrize(
    ("lead", "payload", "relabel", "moved", "target"),
    [
        # The shipped ledd reader: a REPLACE, and an INSERT the apply seam would
        # recover by replacing the ledd that stands there.
        ("§ 7 annet ledd skal lyde:", "Nytt annet.", "Tidligere annet ledd blir nytt tredje ledd.", "subsection:2", "section:7/subsection:2"),
        ("§ 7 nytt annet ledd skal lyde:", "Nytt annet.", "Tidligere annet ledd blir nytt tredje ledd.", "subsection:2", "section:7/subsection:2"),
        # The shipped punktum and bokstav readers.
        (
            "§ 7 første ledd annet punktum skal lyde:",
            "Nytt punktum.",
            "Tidligere annet punktum blir nytt tredje punktum.",
            "sentence:2",
            "section:7/subsection:1/sentence:2",
        ),
        (
            "§ 7 første ledd bokstav b skal lyde:",
            "ny b",
            "Tidligere bokstav b blir bokstav c.",
            "item:b",
            "section:7/subsection:1/item:b",
        ),
        # The whole-section reader, replacing and inserting (``no/lovtid/2001-06-15-64``).
        ("§ 7 a skal lyde:", "Ny paragraf.", "Nåværende § 7 a blir ny § 7 b.", "section:7a", "section:7a"),
        ("Ny § 7 a skal lyde:", "Ny paragraf.", "Nåværende § 7 a blir ny § 7 b.", "section:7a", "section:7a"),
        # The address-path reader (W-65), whose own substring guard this replaces.
        ("§ 28 a tredje ledd skal lyde:", "Nytt tredje.", "Tidligere tredje ledd blir nytt fjerde ledd.", "subsection:3", "section:28a/subsection:3"),
    ],
)
def test_no_w115_lead_is_withdrawn_when_the_relabel_of_its_label_did_not_lower(
    lead: str, payload: str, relabel: str, moved: str, target: str
) -> None:
    ops, adjudications = _lower(
        f"""
        <article class="defaultP">{lead}</article>
        <article class="legalP">{payload}</article>
        <article class="defaultP">{relabel}</article>
        """
    )
    assert ops == []
    assert _withdrawals(adjudications) == [(lead, "relabel_unlowered", (moved,), (target,))]
    receipt = next(a for a in adjudications if a.kind == NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED)
    # Strict mode blocks on it, and the receipt carries the sentence that caused it.
    assert receipt.blocking
    assert (receipt.detail or {})["strict_disposition"] == "block"
    assert (receipt.detail or {})["relabel"] == relabel


def test_no_w115_chapter_heading_lead_is_withdrawn_when_its_chapter_is_said_to_move() -> None:
    """``no/lovtid/2003-12-12-113``: the new heading would land on the chapter that becomes 13."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">Overskriften til kapittel 12 skal lyde: Kapittel 12. Internt tilsyn</article>
        <article class="defaultP">Nåværende kapittel 12 blir nytt kapittel 13.</article>
        """
    )
    assert ops == []
    assert [row[1:] for row in _withdrawals(adjudications)] == [("relabel_unlowered", ("chapter:12",), ("chapter:12",))]


def test_no_w115_whole_lead_is_withdrawn_not_only_the_leg_on_the_moved_label() -> None:
    """All-or-nothing (W-19): a lead is one instruction, so no half of it lowers."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 første og annet ledd skal lyde:</article>
        <article class="legalP">Nytt første.</article>
        <article class="legalP">Nytt annet.</article>
        <article class="defaultP">Tidligere annet ledd blir nytt tredje ledd.</article>
        """
    )
    assert ops == []
    assert _withdrawals(adjudications) == [
        (
            "§ 7 første og annet ledd skal lyde:",
            "relabel_unlowered",
            ("subsection:2",),
            ("section:7/subsection:1", "section:7/subsection:2"),
        )
    ]


def test_no_w115_a_sentence_that_names_its_section_reaches_every_lead_of_the_law() -> None:
    """``no/lovtid/2005-04-29-22``: the leads it exposes need not be the one just ahead of it."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 a skal lyde:</article>
        <article class="legalP">Ny sju a.</article>
        <article class="defaultP">§ 9 første ledd skal lyde:</article>
        <article class="legalP">Nytt første.</article>
        <article class="defaultP">Nåværende § 7 a og § 7 b blir nye § 7 c og § 7 d.</article>
        <article class="defaultP">Ny § 7 b skal lyde:</article>
        <article class="legalP">Ny sju b.</article>
        """
    )
    assert [_shape(op) for op in ops] == [("replace", "section:9/subsection:1")]
    assert [(row[0], row[3]) for row in _withdrawals(adjudications)] == [
        ("§ 7 a skal lyde:", ("section:7a",)),
        ("Ny § 7 b skal lyde:", ("section:7b",)),
    ]


def test_no_w115_a_sentence_that_names_no_section_reaches_only_the_lead_ahead_of_it() -> None:
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 annet ledd skal lyde:</article>
        <article class="legalP">Sju.</article>
        <article class="defaultP">§ 8 annet ledd skal lyde:</article>
        <article class="legalP">Åtte.</article>
        <article class="defaultP">Tidligere annet ledd blir nytt tredje ledd.</article>
        """
    )
    assert [_shape(op) for op in ops] == [("replace", "section:7/subsection:2")]
    assert [row[0] for row in _withdrawals(adjudications)] == ["§ 8 annet ledd skal lyde:"]


def test_no_w115_a_relabel_in_another_law_reaches_nothing_in_this_one() -> None:
    members = """
        <article class="defaultP">§ 7 a skal lyde:</article>
        <article class="legalP">Ny sju a.</article>
        <article class="legalP">2. I lov 13. juni 1980 nr. 24 om ligningsforvaltning gjøres følgende endringer:</article>
        <article class="defaultP">Nåværende § 7 a blir ny § 7 b.</article>
        """
    targets = ("lov/1992-12-04-127", "lov/1980-06-13-24")
    ops, adjudications = _lower(members, targets=targets)
    assert [_shape(op) for op in ops] == [("replace", "section:7a")]
    assert _withdrawals(adjudications) == []
    # The same four nodes with one declared law bind every lead to it, and the lead is exposed.
    ops, adjudications = _lower(members)
    assert ops == []
    assert [row[0] for row in _withdrawals(adjudications)] == ["§ 7 a skal lyde:"]


def test_no_w115_lead_stands_when_the_relabel_lowered() -> None:
    """The RENUMBER vacates the label and the write is promoted to an INSERT."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 annet ledd skal lyde:</article>
        <article class="legalP">Nytt annet.</article>
        <article class="defaultP">Nåværende annet ledd blir nytt tredje ledd.</article>
        """
    )
    assert [_shape(op) for op in ops] == [("insert", "section:7/subsection:2"), ("renumber", "section:7/subsection:2")]
    assert _withdrawals(adjudications) == []


@pytest.mark.parametrize(
    ("follower", "extra"),
    [
        # The sentence moves a ledd the lead does not write.
        ('<article class="defaultP">Tidligere tredje ledd blir fjerde ledd.</article>', 0),
        # It replaces the text it moves, so nothing of the old ledd is left to destroy.
        (
            '<article class="defaultP">Tidligere annet ledd blir tredje ledd og skal lyde:</article>'
            '<article class="legalP">Omskrevet.</article>',
            0,
        ),
        # A nynorsk law switch and a nynorsk repeal hold ``blir`` and move nothing.
        (
            '<article class="legalP">2. I lov 13. juni 1980 nr. 24 om ligningsforvaltning blir det gjort '
            "følgjande endringar:</article>",
            0,
        ),
        ('<article class="defaultP">§ 9 tredje ledd blir oppheva.</article>', 1),
        # An unread relabel that names another section.
        ('<article class="defaultP">Gjeldende § 10-4 om sletting av opplysninger blir § 10-5.</article>', 0),
    ],
)
def test_no_w115_lead_stands_when_the_next_sentence_does_not_move_its_label(follower: str, extra: int) -> None:
    ops, adjudications = _lower(
        f"""
        <article class="defaultP">§ 7 annet ledd skal lyde:</article>
        <article class="legalP">Nytt annet.</article>
        {follower}
        """
    )
    assert _shape(ops[0]) == ("replace", "section:7/subsection:2")
    assert len(ops) == 1 + extra
    assert _withdrawals(adjudications) == []


def test_no_w115_lead_is_withdrawn_when_the_next_sentence_is_a_relabel_no_reader_reads() -> None:
    """``no/lovtid/2006-06-30-53``. Nothing says which ledd moves, so the write is unproven."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 annet ledd skal lyde:</article>
        <article class="legalP">Nytt annet.</article>
        <article class="defaultP">Det som er annet ledd i dag blir tredje ledd.</article>
        """
    )
    assert ops == []
    assert _withdrawals(adjudications) == [
        ("§ 7 annet ledd skal lyde:", "relabel_unread", (), ("section:7/subsection:2",))
    ]


def test_no_w115_an_insert_that_refuses_an_occupied_label_at_apply_is_not_withdrawn() -> None:
    """Such an INSERT destroys nothing: the apply seam refuses it if its label is taken."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 28 a nytt tredje ledd skal lyde:</article>
        <article class="legalP">Nytt tredje.</article>
        <article class="defaultP">Tidligere tredje ledd blir nytt fjerde ledd.</article>
        """
    )
    assert [_shape(op) for op in ops] == [("insert", "section:28a/subsection:3")]
    assert NO_ADDRESS_PATH_PROVENANCE_TAG in (ops[0].provenance_tags or ())
    assert _withdrawals(adjudications) == []


def _statute() -> IRStatute:
    def ledd(label: str, text: str) -> IRNode:
        return IRNode(kind=IRNodeKind.SUBSECTION, label=label, text=text)

    return IRStatute(
        statute_id=_BASE,
        title="Testlov",
        body=IRNode(
            kind=IRNodeKind.BODY,
            children=(
                IRNode(
                    kind=IRNodeKind.SECTION,
                    label="7",
                    children=(ledd("1", "Første ledd."), ledd("2", "Gjeldende annet ledd.")),
                ),
            ),
        ),
    )


def _texts(statute: IRStatute) -> dict[str, str]:
    out: dict[str, str] = {}

    def walk(node: IRNode, prefix: str) -> None:
        for child in node.children:
            path = f"{prefix}/{getattr(child.kind, 'value', child.kind)}:{child.label}".lstrip("/")
            out[path] = child.text or ""
            walk(child, path)

    walk(statute.body, "")
    return out


@pytest.mark.parametrize("lead", ["§ 7 annet ledd skal lyde:", "§ 7 nytt annet ledd skal lyde:"])
def test_no_w115_the_standing_ledd_survives_the_full_parse_and_apply_path(lead: str) -> None:
    """Guard liveness, with teeth: the same lead without its relabel destroys the ledd."""
    members = f"""
        <article class="defaultP">{lead}</article>
        <article class="legalP">Nytt annet ledd.</article>
        """
    guarded, adjudications = _lower(members + '<article class="defaultP">Tidligere annet ledd blir nytt tredje ledd.</article>')
    assert [a.kind for a in adjudications if a.kind == NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED]
    assert _texts(apply_no_ops(_statute(), guarded)) == _texts(_statute())

    alone, _adjudications = _lower(members)
    assert len(alone) == 1
    assert _texts(apply_no_ops(_statute(), alone))["section:7/subsection:2"] == "Nytt annet ledd."


def _address_path_insert(path: tuple[tuple[str, str], ...], *, tagged: bool) -> LegalOperation:
    tags = (f"base_act:{_BASE}", "fallback:unstructured")
    return LegalOperation(
        op_id=f"{_SOURCE}:1",
        sequence=1,
        action=StructuralAction.INSERT,
        target=LegalAddress(path=path),
        payload=IRNode(kind=IRNodeKind.SENTENCE, label=path[-1][1], text="Nytt tredje punktum."),
        source=OperationSource(statute_id=_SOURCE, raw_text="§ 7 nr. 4 nytt tredje punktum skal lyde:", title=_BASE),
        provenance_tags=(*tags, NO_ADDRESS_PATH_PROVENANCE_TAG) if tagged else tags,
        group_id=f"{_SOURCE}:1",
    )


def test_no_w115_address_path_insert_is_refused_when_the_provision_it_inserts_into_is_absent() -> None:
    """``no/lovtid/2007-12-14-110``: "§ 11-1 nr. 4 nytt tredje punktum" in a section with no nr. 4.

    The shipped parent walk built an empty ``item:4`` to hold the sentence.
    """
    target = (("section", "7"), ("item", "4"), ("sentence", "3"))
    adjudications: list[CompileAdjudication] = []
    result = apply_no_ops(_statute(), [_address_path_insert(target, tagged=True)], adjudications_out=adjudications)
    assert _texts(result) == _texts(_statute())
    refusals = [a for a in adjudications if a.kind == NO_REPLAY_ADDRESS_PATH_TARGET_REFUSED]
    assert [(a.detail or {})["refusal"] for a in refusals] == ["parent_unresolved"]
    assert refusals[0].blocking
    # Negative: without the tag the shipped parent walk is untouched.
    result = apply_no_ops(_statute(), [_address_path_insert(target, tagged=False)])
    assert _texts(result)["section:7/item:4/sentence:3"] == "Nytt tredje punktum."


def test_no_w115_withdrawn_lead_leaves_nothing_of_itself_in_the_ops() -> None:
    """No-leak: a withdrawal is a receipt only. No op of the act carries the lead, its payload or the receipt's kind."""
    ops, adjudications = _lower(
        """
        <article class="defaultP">§ 7 annet ledd skal lyde:</article>
        <article class="legalP">Nytt annet.</article>
        <article class="defaultP">Tidligere annet ledd blir nytt tredje ledd.</article>
        <article class="defaultP">§ 9 første ledd skal lyde:</article>
        <article class="legalP">Nytt første.</article>
        """
    )
    assert [_shape(op) for op in ops] == [("replace", "section:9/subsection:1")]
    assert len(_withdrawals(adjudications)) == 1
    for op in ops:
        assert op.source is not None and op.source.raw_text == "§ 9 første ledd skal lyde:"
        assert op.payload is not None and op.payload.text == "Nytt første."
        assert not any("relabel" in tag for tag in (op.provenance_tags or ()))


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
def test_no_w115_corpus_witness_akvakulturloven_keeps_the_ledd_its_relabel_would_have_moved() -> None:
    """``no/lovtid/2009-12-18-136``: "… skal § 7 annet ledd lyde:" then "Nåværende annet ledd blir nytt tredje ledd."

    The relabel refuses (its antecedent is a numbered ``legalP``, not a
    ``defaultP``), and the REPLACE used to land alone on a ledd that
    akvakulturloven still prints. The text is pinned, not a count.
    """
    from tests.norway_index_cache import cached_no_amendment_index

    assert _NO_FARCHIVE_PATH is not None
    source_id = "no/lovtid/2009-12-18-136"
    base_id = "no/lov/2005-06-17-79"
    html_bytes = load_no_amendment_bytes(source_id, _NO_FARCHIVE_PATH)
    assert html_bytes is not None
    adjudications: list[CompileAdjudication] = []
    grouped = dict(iter_no_document_change_ops(html_bytes, source_id, adjudications_out=adjudications))
    assert ("replace", "section:7/subsection:2") not in [_shape(op) for op in grouped.get(base_id, [])]
    assert ("§ 7 annet ledd skal lyde:", "relabel_unlowered", ("subsection:2",), ("section:7/subsection:2",)) in (
        _withdrawals(adjudications)
    )

    replay = replay_no_to_pit(
        base_id, as_of="2026-07-10", data_dir=_NO_FARCHIVE_PATH, index=cached_no_amendment_index(_NO_FARCHIVE_PATH)
    )
    assert replay.replayed is not None
    kept = [text for path, text in _texts(replay.replayed).items() if path.endswith("section:7/subsection:2")]
    assert len(kept) == 1
    assert kept[0].startswith("Kongen kan i forskrift gi bestemmelser om tilpasning av produksjonen av laks")
    assert NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED in {a.kind for a in replay.adjudications}


@_CORPUS
def test_no_w115_corpus_every_withdrawal_names_its_reason_and_what_it_withdrew() -> None:
    """A structural pin over every act, not a count: a read sentence names a label the lead wrote at."""
    assert _NO_FARCHIVE_PATH is not None
    rows = []
    for artifact in iter_no_amendment_artifacts(_NO_FARCHIVE_PATH):
        adjudications: list[CompileAdjudication] = []
        list(iter_no_document_change_ops(artifact.payload, artifact.logical_id, adjudications_out=adjudications))
        for adjudication in adjudications:
            if adjudication.kind == NO_PARSE_LEAD_WITHDRAWN_RELABEL_UNLOWERED:
                rows.append((artifact.logical_id, adjudication.detail or {}))
    assert rows
    for source_id, detail in rows:
        targets = tuple(detail["withdrawn_targets"])
        assert targets and len(targets) == len(tuple(detail["withdrawn_actions"])), source_id
        assert detail["relabel"] and "blir" in str(detail["relabel"]).lower(), source_id
        if detail["refusal"] == "relabel_unlowered":
            leaves = {target.rsplit("/", 1)[-1] for target in targets}
            assert leaves & set(detail["moved"]), (source_id, detail["source_excerpt"])
        else:
            assert detail["refusal"] == "relabel_unread" and tuple(detail["moved"]) == (), source_id
