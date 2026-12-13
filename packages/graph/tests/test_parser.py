"""The provision parser on synthetic Acts, Nepali and English.

The text below is written in the shape of a Nepali Act: chapters, sections
whose subsection starts on the heading line, clauses, nested subclauses, a
proviso printed at its clause's indentation, an explanation, a schedule, and
numbers at the start of lines that are not provisions.
"""

from legal_graph.build import InstrumentGraph, InstrumentMeta, build_instrument, deferred_to_rules
from legal_graph.lines import document_lines
from legal_graph.profiles import ACT
from legal_graph.synthetic import pages_from_text

NEW_ACT = """\
सार्वजनिक अभिलेख ऐन, २०८१
प्रस्तावना: सार्वजनिक अभिलेखको संरक्षण गर्न वाञ्छनीय भएकोले, संघीय संसदले यो ऐन बनाएको छ ।
परिच्छेद-१
प्रारम्भिक
१. संक्षिप्त नाम र प्रारम्भ : (१) यस ऐनको नाम "सार्वजनिक अभिलेख ऐन, २०८१" रहेको छ ।
    (२) यो ऐन तुरुन्त प्रारम्भ हुनेछ ।
२. परिभाषा : विषय वा प्रसङ्गले अर्को अर्थ नलागेमा यस ऐनमा,–
    (क) “अभिलेख” भन्नाले सार्वजनिक निकायको लिखत सम्झनु पर्छ ।
    (ख) “तोकिएको” वा “तोकिए बमोजिम” भन्नाले यस ऐन अन्तर्गत बनेको नियममा
        तोकिएको वा तोकिए बमोजिम सम्झनु पर्छ ।
परिच्छेद-२
अभिलेखको संरक्षण
१. यो पङ्क्ति परिच्छेदको शीर्षकपछि आएको सूची हो, दफा होइन ।
३. संरक्षण : (१) प्रत्येक निकायले अभिलेख संरक्षण गर्नु पर्नेछ ।
    (२) उपदफा (१) बमोजिम संरक्षण गर्दा देहायका कुरा पालना गर्नु पर्नेछ :–
        (क) सुरक्षित स्थानमा राख्ने,
        (ख) देहायको सूची तयार गर्ने,–
            (१) विद्युतीय सूची,
            (२) छापिएको सूची ।
        तर, गोप्य अभिलेखको सूची सार्वजनिक गरिने छैन ।
        (ग) दफा ४ को उपदफा (२) बमोजिमको अवधिसम्म राख्ने ।
    (३) उपदफा (२) को खण्ड (ग) बमोजिम राख्ने अभिलेखको ढाँचा तोकिए बमोजिम हुनेछ ।
स्पष्टीकरण : यस दफाको प्रयोजनका लागि “निकाय” भन्नाले कार्यालय सम्झनु पर्छ ।
=== PAGE ===
४. अवधि : (१) अभिलेख कम्तीमा दश वर्ष राख्नु पर्नेछ ।
    (२) उपदफा (१) मा जुनसुकै कुरा लेखिएको भए तापनि अनुसूची-१ मा उल्लिखित अभिलेख
        स्थायी रूपमा राख्नु पर्नेछ ।
    (३) संरक्षण खर्च बजेटको
१.६५ प्रतिशतभन्दा बढी हुने छैन ।
७. यो तालिकाको पङ्क्ति हो, दफा होइन ।
५. सजाय : दफा ३ विपरीत अभिलेख नष्ट गर्नेलाई दश हजार रुपैयाँसम्म जरिवाना हुनेछ ।
६. खारेजी र बचाऊ : (१) पुरानो अभिलेख ऐन, २०७० खारेज गरिएको छ ।
    (२) उपदफा (१) बमोजिम खारेज भएको ऐन बमोजिम भए गरेका काम कारबाही यसै ऐन
        बमोजिम भए गरेको मानिनेछ ।
    (३) दफा ९९ बमोजिमको सूचना नेपाल राष्ट्र बैंक ऐन, २०५८ को दफा ७९ बमोजिम हुनेछ ।
अनुसूची-१ (दफा ४ को उपदफा (२) सँग सम्बन्धित)
स्थायी अभिलेखहरू
१. जग्गाधनी प्रमाणपुर्जा
२. नागरिकता अभिलेख
"""


def build(text: str, urn: str = "np/act/2081/सार्वजनिक-अभिलेख-ऐन") -> InstrumentGraph:
    pages = pages_from_text(text)
    lines = document_lines(pages)[1:]  # the title line is the instrument's, not a provision
    meta = InstrumentMeta(urn=urn, profile=ACT, instrument_type="act", version="2081", year_bs=2081)
    return build_instrument(lines, meta, pages)


GRAPH = build(NEW_ACT)


def kinds() -> dict[str, str]:
    return {n.path: n.kind for n in GRAPH.nodes}


def test_tree_shape() -> None:
    assert list(kinds().items()) == [
        ("ch1", "chapter"),
        ("ch1.s1", "section"),
        ("ch1.s1.ss1", "subsection"),
        ("ch1.s1.ss2", "subsection"),
        ("ch1.s2", "section"),
        ("ch1.s2.cl1", "clause"),
        ("ch1.s2.cl2", "clause"),
        ("ch2", "chapter"),
        ("ch2.s3", "section"),
        ("ch2.s3.ss1", "subsection"),
        ("ch2.s3.ss2", "subsection"),
        ("ch2.s3.ss2.cl1", "clause"),
        ("ch2.s3.ss2.cl2", "clause"),
        ("ch2.s3.ss2.cl2.sc1", "subclause"),
        ("ch2.s3.ss2.cl2.sc2", "subclause"),
        ("ch2.s3.ss2.cl2.pv1", "proviso"),
        ("ch2.s3.ss2.cl3", "clause"),
        ("ch2.s3.ss3", "subsection"),
        ("ch2.s3.ex1", "explanation"),
        ("ch2.s4", "section"),
        ("ch2.s4.ss1", "subsection"),
        ("ch2.s4.ss2", "subsection"),
        ("ch2.s4.ss3", "subsection"),
        ("ch2.s5", "section"),
        ("ch2.s6", "section"),
        ("ch2.s6.ss1", "subsection"),
        ("ch2.s6.ss2", "subsection"),
        ("ch2.s6.ss3", "subsection"),
        ("sch1", "schedule"),
    ]


def test_preamble_is_kept_off_the_tree() -> None:
    assert GRAPH.preamble.startswith("प्रस्तावना:")


def test_heading_line_and_its_first_subsection_are_split() -> None:
    assert GRAPH.node("ch1.s1").text == "१. संक्षिप्त नाम र प्रारम्भ :"
    assert GRAPH.node("ch1.s1.ss1").text.startswith("(१) यस ऐनको नाम")


def test_numbers_that_merely_start_a_line_stay_text() -> None:
    # "१." after a chapter heading when section ३ is expected; "१.६५" and a
    # table row "७." inside section ४.
    assert (
        GRAPH.node("ch2").text
        == "परिच्छेद-२ अभिलेखको संरक्षण १. यो पङ्क्ति परिच्छेदको शीर्षकपछि आएको सूची हो, दफा होइन ।"
    )
    assert GRAPH.node("ch2.s4.ss3").text.endswith(
        "१.६५ प्रतिशतभन्दा बढी हुने छैन । ७. यो तालिकाको पङ्क्ति हो, दफा होइन ।"
    )


def test_proviso_attaches_by_indentation() -> None:
    # printed at clause (ख)'s indentation, after its subclause (२): it qualifies (ख)
    node = GRAPH.node("ch2.s3.ss2.cl2.pv1")
    assert node.parent == "ch2.s3.ss2.cl2"
    assert ("ch2.s3.ss2.cl2.pv1", "ch2.s3.ss2.cl2", "proviso_of") in {
        (e.from_path, e.to_path, e.edge_type) for e in GRAPH.edges
    }


def test_explanation_at_section_indentation_attaches_to_the_section() -> None:
    assert GRAPH.node("ch2.s3.ex1").parent == "ch2.s3"
    assert ("ch2.s3.ex1", "ch2.s3", "explanation_of") in {
        (e.from_path, e.to_path, e.edge_type) for e in GRAPH.edges
    }


def test_schedule_swallows_numbered_lines_and_hangs_off_the_instrument() -> None:
    schedule = GRAPH.node("sch1")
    assert schedule.parent is None
    assert "१. जग्गाधनी प्रमाणपुर्जा २. नागरिकता अभिलेख" in schedule.text


def test_node_fields() -> None:
    node = GRAPH.node("ch2.s3.ss2.cl2.sc1")
    assert node.urn == "np/act/2081/सार्वजनिक-अभिलेख-ऐन#ch2.s3.ss2.cl2.sc1@2081"
    assert node.ordinal == "१"
    assert node.ordinal_normalised == 1
    assert node.citation_label_ne == "दफा ३(२)(ख)(१)"
    assert node.citation_label_en == "Section 3(2)(b)(1)"
    assert node.page == 1
    assert node.bbox[0]["page"] == 1
    assert len(node.text_sha256) == 64
    assert GRAPH.node("ch2.s3.ss2.cl3").ordinal_normalised == 3
    assert GRAPH.node("ch2.s3.ss2.cl2.pv1").citation_label_ne == "दफा ३(२)(ख) को प्रतिबन्धात्मक वाक्यांश"
    assert GRAPH.node("ch2.s3.ss2.cl2.pv1").citation_label_en == "Section 3(2)(b), proviso"
    assert GRAPH.node("ch2").citation_label_ne == "परिच्छेद-२"
    assert GRAPH.node("sch1").citation_label_en == "Schedule 1"


def test_multi_page_node_has_one_box_per_page() -> None:
    assert GRAPH.node("ch2.s4").page == 2


def edges(edge_type: str) -> set[tuple[str, str]]:
    return {(e.from_path, e.to_path) for e in GRAPH.edges if e.edge_type == edge_type}


def test_internal_references_resolve() -> None:
    refers = edges("refers_to")
    # "दफा ४ को उपदफा (२) बमोजिम" (absolute)
    assert ("ch2.s3.ss2.cl3", "ch2.s4.ss2") in refers
    # "उपदफा (२) को खण्ड (ग) बमोजिम" (relative to the enclosing section)
    assert ("ch2.s3.ss3", "ch2.s3.ss2.cl3") in refers
    # "उपदफा (१) बमोजिम"
    assert ("ch2.s3.ss2", "ch2.s3.ss1") in refers


def test_notwithstanding_makes_an_exception_edge() -> None:
    assert ("ch2.s4.ss2", "ch2.s4.ss1") in edges("exception_to")


def test_schedule_reference_links_the_schedule() -> None:
    assert ("ch2.s4.ss2", "sch1") in edges("refers_to")
    assert ("sch1", "ch2.s4.ss2") in edges("schedule_of")


def test_penalty_provision_points_at_the_offence() -> None:
    assert ("ch2.s5", "ch2.s3") in edges("penalty_for")


def test_unresolved_and_external_references_are_recorded_not_dropped() -> None:
    by_kind = {(e.kind, e.node_path, e.surface) for e in GRAPH.exceptions}
    assert ("unresolved_reference", "ch2.s6.ss3", "दफा ९९") in by_kind
    assert ("external_reference", "ch2.s6.ss3", "दफा ७९") in by_kind
    statuses = {(r.from_path, r.surface): r.status for r in GRAPH.references}
    assert statuses[("ch2.s6.ss3", "दफा ९९")] == "unresolved"
    assert statuses[("ch2.s6.ss3", "दफा ७९")] == "external"


def test_repeal_and_savings_are_relations() -> None:
    relations = {(r.edge_type, r.source_path, r.citation["title"]) for r in GRAPH.relations}
    assert relations == {
        ("repeals", "ch2.s6.ss1", "पुरानो अभिलेख ऐन"),
        ("saved_by", "ch2.s6.ss2", "पुरानो अभिलेख ऐन"),
    }


def test_deferred_to_rules() -> None:
    flagged = {n.path for n in GRAPH.nodes if n.deferred_to_rules}
    assert flagged == {"ch2.s3.ss3"}  # "तोकिए बमोजिम हुनेछ"; the definition (ख) is not


def test_deferral_phrases() -> None:
    assert deferred_to_rules("शुल्क तोकिए बमोजिम हुनेछ ।")
    assert deferred_to_rules("तोकिएको अधिकारीले निर्णय गर्नेछ ।")
    assert deferred_to_rules("The fee shall be as prescribed.")
    assert deferred_to_rules("in such form as may be prescribed")
    assert not deferred_to_rules("शुल्क एक सय रुपैयाँ हुनेछ ।")
    assert not deferred_to_rules("“तोकिएको” भन्नाले नियममा तोकिएको सम्झनु पर्छ ।")


def test_reference_lists_and_ranges() -> None:
    graph = build(
        """\
शीर्षक
१. पहिलो : पहिलो दफा ।
२. दोस्रो : दोस्रो दफा ।
३. तेस्रो : तेस्रो दफा ।
४. चौथो : दफा १, २ र ३ तथा दफा १ देखि ३ सम्म र दफा २(१)(क) हेर्नु ।
"""
    )
    surfaces = [(r.surface, r.target_path, r.status) for r in graph.references]
    targets = [t for _, t, _ in surfaces]
    assert targets[:3] == ["s1", "s2", "s3"]
    assert targets[3:6] == ["s1", "s2", "s3"]
    assert surfaces[6][2] == "unresolved"  # section 2 has no subsection (1)


ENGLISH = """\
The Public Records Act, 2081
1. Short title.—(1) This Act may be called the Public Records Act, 2081.
    (2) It shall come into force at once.
2. Duty to keep records.—(1) Every office shall keep its records as prescribed.
    (2) The records under subsection (1) shall include—
        (a) registers;
        (b) files, being—
            (i) paper files; and
            (ii) electronic files:
        Provided that a file marked secret shall not be listed.
        (c) correspondence.
    Explanation.—For this section, office includes a branch office.
SCHEDULE 1
Permanent records
"""


def test_english_act_uses_the_same_node_kinds() -> None:
    pages = pages_from_text(ENGLISH)
    meta = InstrumentMeta(
        urn="np/act/2081/public-records",
        profile=ACT,
        instrument_type="act",
        version="2081",
        language="en",
    )
    graph = build_instrument(document_lines(pages)[1:], meta, pages)
    assert graph.node("s2.ss1").deferred_to_rules
    assert graph.node("s2.ss2.cl2.pv1").citation_label_en == "Section 2(2)(b), proviso"
    assert ("s2.ss2", "s2.ss1") in {
        (e.from_path, e.to_path) for e in graph.edges if e.edge_type == "refers_to"
    }
    assert [(n.path, n.kind, n.ordinal) for n in graph.nodes] == [
        ("s1", "section", "1"),
        ("s1.ss1", "subsection", "1"),
        ("s1.ss2", "subsection", "2"),
        ("s2", "section", "2"),
        ("s2.ss1", "subsection", "1"),
        ("s2.ss2", "subsection", "2"),
        ("s2.ss2.cl1", "clause", "a"),
        ("s2.ss2.cl2", "clause", "b"),
        ("s2.ss2.cl2.sc1", "subclause", "i"),
        ("s2.ss2.cl2.sc2", "subclause", "ii"),
        ("s2.ss2.cl2.pv1", "proviso", "Provided"),
        ("s2.ss2.cl3", "clause", "c"),
        ("s2.ss2.ex1", "explanation", "Explanation"),
        ("sch1", "schedule", "1"),
    ]


def test_no_text_is_dropped() -> None:
    assert GRAPH.uncovered() == []


def test_amendment_provision_is_an_amends_relation() -> None:
    graph = build(
        """\
संशोधन ऐन, २०८२
१. मूल ऐनमा संशोधन : सार्वजनिक अभिलेख ऐन, २०८१ को दफा ४ मा देहाय बमोजिम संशोधन गरिएको छ ।
"""
    )
    assert [(r.edge_type, r.citation["title"], r.citation["year"]) for r in graph.relations] == [
        ("amends", "सार्वजनिक अभिलेख ऐन", 2081)
    ]
    # the section it amends is in another Act: an external reference, recorded
    assert [(e.kind, e.surface) for e in graph.exceptions] == [("external_reference", "दफा ४")]
