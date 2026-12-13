"""The test corpus the citation invariants run over.

* every directive of the NRB unified directive compilation (the PDF in
  ``packages/graph/tests``), normalised from its text layer;
* a synthetic Nepali Act in two versions, the second amending sub-section (1)
  of section 4 and adding section 7, so that "as of" has something to choose;
* a synthetic English Act, for ordinals printed in Latin script.

``publish_citation_corpus`` writes all of it and publishes one snapshot.
"""

from datetime import UTC, datetime
from typing import Any

from legal_ingest.lexicon import Lexicon
from legal_ingest.pipeline import normalise_pdf
from sqlalchemy import Connection

from legal_graph.build import InstrumentGraph, InstrumentMeta, build_instrument
from legal_graph.lines import document_lines
from legal_graph.nrb import MICROFINANCE_D, directive_graphs, urn_scheme
from legal_graph.profiles import ACT
from legal_graph.store import persist_instrument, publish_corpus, publish_snapshot
from legal_graph.synthetic import pages_from_text

NRB_PDF = "NRB directives_merged.pdf"
NRB_PAGES = range(1, 107)
"""The directives; the forms and schedules annex starts on page 106."""

NRB_IN_FORCE = datetime(2025, 1, 15, tzinfo=UTC)
ACT_ENACTED = datetime(2024, 4, 14, tzinfo=UTC)
ACT_AMENDED = datetime(2025, 7, 17, tzinfo=UTC)

ACT_URN = "np/act/2081/सार्वजनिक-अभिलेख-ऐन"
ENGLISH_URN = "np/act/2081/public-records-en"

ACT_2081 = """\
सार्वजनिक अभिलेख ऐन, २०८१
प्रस्तावना: सार्वजनिक अभिलेखको संरक्षण गर्न वाञ्छनीय भएकोले, संघीय संसदले यो ऐन बनाएको छ ।
परिच्छेद-१
प्रारम्भिक
१. संक्षिप्त नाम र प्रारम्भ : (१) यस ऐनको नाम "सार्वजनिक अभिलेख ऐन, २०८१" रहेको छ ।
    (२) यो ऐन तुरुन्त प्रारम्भ हुनेछ ।
२. परिभाषा : विषय वा प्रसङ्गले अर्को अर्थ नलागेमा यस ऐनमा,–
    (क) “अभिलेख” भन्नाले सार्वजनिक निकायको लिखत सम्झनु पर्छ ।
    (ख) “तोकिएको” भन्नाले यस ऐन अन्तर्गत बनेको नियममा तोकिएको सम्झनु पर्छ ।
परिच्छेद-२
अभिलेखको संरक्षण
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
४. अवधि : (१) अभिलेख कम्तीमा {years} वर्ष राख्नु पर्नेछ ।
    (२) उपदफा (१) मा जुनसुकै कुरा लेखिएको भए तापनि अनुसूची-१ मा उल्लिखित अभिलेख
        स्थायी रूपमा राख्नु पर्नेछ ।
५. सजाय : दफा ३ विपरीत अभिलेख नष्ट गर्नेलाई दश हजार रुपैयाँसम्म जरिवाना हुनेछ ।
६. खारेजी र बचाऊ : (१) पुरानो अभिलेख ऐन, २०७० खारेज गरिएको छ ।
    (२) उपदफा (१) बमोजिम खारेज भएको ऐन बमोजिम भए गरेका काम कारबाही यसै ऐन
        बमोजिम भए गरेको मानिनेछ ।
{added}अनुसूची-१ (दफा ४ को उपदफा (२) सँग सम्बन्धित)
स्थायी अभिलेखहरू
१. जग्गाधनी प्रमाणपुर्जा
"""
ADDED_SECTION = "७. डिजिटल प्रति : दफा ४ बमोजिमको अभिलेखको डिजिटल प्रति राख्नु पर्नेछ ।\n"

ENGLISH_ACT = """\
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
3. Penalty.—Whoever destroys a record in breach of section 2 shall be fined.
SCHEDULE 1
Permanent records
"""


class _NoOcr:
    """Pages without a text layer (three images) are left empty, as in the goldens."""

    def words(self, image: object) -> list[Any]:
        return []


def nrb_graphs(pdf: bytes) -> list[InstrumentGraph]:
    pages = normalise_pdf(pdf, lexicon=Lexicon([]), ocr=_NoOcr(), pages=set(NRB_PAGES))
    return directive_graphs(pages)


def _act(source: str, meta: InstrumentMeta) -> InstrumentGraph:
    pages = pages_from_text(source)
    return build_instrument(document_lines(pages)[1:], meta, pages)


def act_versions() -> tuple[InstrumentGraph, InstrumentGraph]:
    """The Nepali Act as enacted (2081) and as amended (2082)."""

    def meta(version: str) -> InstrumentMeta:
        return InstrumentMeta(
            urn=ACT_URN,
            profile=ACT,
            instrument_type="act",
            version=version,
            title_ne="सार्वजनिक अभिलेख ऐन, २०८१",
            title_en="Public Records Act, 2081",
            year_bs=2081,
        )

    enacted = _act(ACT_2081.format(years="दश", added=""), meta("2081"))
    amended = _act(ACT_2081.format(years="पन्ध्र", added=ADDED_SECTION), meta("2082"))
    return enacted, amended


def english_act() -> InstrumentGraph:
    return _act(
        ENGLISH_ACT,
        InstrumentMeta(
            urn=ENGLISH_URN,
            profile=ACT,
            instrument_type="act",
            version="2081",
            title_ne="सार्वजनिक अभिलेख ऐन (अङ्ग्रेजी), २०८१",
            title_en="Public Records Act (English text), 2081",
            year_bs=2081,
            language="en",
        ),
    )


def publish_citation_corpus(conn: Connection, directives: list[InstrumentGraph]) -> None:
    urns = urn_scheme(MICROFINANCE_D)
    enacted, amended = act_versions()
    publish_corpus(conn, directives, urns=urns, source_document_id=None, in_force_from=NRB_IN_FORCE)
    for graph in (enacted, english_act()):
        persist_instrument(conn, graph, source_document_id=None, in_force_from=ACT_ENACTED)
    persist_instrument(conn, amended, source_document_id=None, in_force_from=ACT_AMENDED)
    publish_snapshot(conn)
