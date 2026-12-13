# legal-graph

The instrument / provision graph: a parser from `NormalisedDocument` pages to
provision nodes, the edges between them, and their storage in Postgres with a
published index snapshot.

```
pages ─► lines ─► split_inline ─► Parser ─► ParsedNode tree
                                             │
          build_instrument ◄─────────────────┘   (nodes, edges, references, relations, exceptions)
                 │
          publish_corpus ─► instrument, provision_node, node_edge, instrument_edge,
                            graph_exception, node_closure, index_snapshot
```

## Parser

`parser.py` is a hand-rolled recursive-descent parser: one function per
non-terminal, no regular expressions for structure, no model.

```
instrument  := TEXT* (division | section | schedule)*
division    := DIVISION TEXT* (division | section)*        परिच्छेद-N, भाग-N, Part, Chapter
section     := SECTION TEXT* (subsection | clause | attachment)*      "N. title :"
subsection  := (N) TEXT* (clause | attachment)*             also (अ) (आ) …
clause      := (क) TEXT* (subclause | attachment)*          also (a) (b) …
subclause   := (N) TEXT* attachment*                        also (i) (ii) …
attachment  := (तर | स्पष्टीकरण) TEXT* clause*               proviso / explanation; English "Provided that", "Explanation"
schedule    := अनुसूची-N TEXT*                               hangs off the instrument
```

Text always belongs to the deepest open node. Two rules decide when a line
starts a new provision:

- **Sequence.** A marker is accepted only if its ordinal is the next expected
  at some open level: `५.` only after `४.`, `(ग)` only after `(ख)`, a first
  child only as `(१)`, `(क)` or `(अ)`. A number that merely starts a line,
  such as a table row, a numbered list inside a clause, or `१.६५ प्रतिशत`,
  stays text. `(i)` is read as the letter i or roman one, whichever the
  sequence expects.
- **Indentation.** A proviso or explanation attaches to the preceding node at
  its own indentation. In NRB directive 1, point 4(ग), the `तर` printed at
  the indentation of clause (ग)'s body qualifies (ग), not subclause (२)
  printed deeper just above it. Taken literally ("the immediately preceding
  node"), the spec would have attached it to (२).

A second provision on the same printed line is split off first:
`३. शीर्षक : (१) …`, `१. (अ) …`, and an inline proviso `… । तर, …`.

## Nodes

| field | |
|---|---|
| `urn` | `<instrument urn>#<path>@<version>`; e.g. `…/microfinance-d/2081/15#s1.cl1.pv1@2081` |
| `parent`, `path` | ltree path within the instrument: `ch2.s3.ss2.cl2.sc1` (`pt ch s ss cl sc pv ex sch`) |
| `ordinal` | as printed: `३२`, `क`, `६क`, `तर` |
| `ordinal_normalised` | face value: `३२`=32, `क`=1, `ख`=2, `ग`=3 … `ह`=33, `क्ष`=34, `त्र`=35, `ज्ञ`=36. An inserted ordinal (`६क`) has its base's value; siblings sort by `(ordinal_normalised, suffix rank)` |
| `citation_label_ne/en` | `दफा ३(२)(ख)(१)` / `Section 3(2)(b)(1)`; a directive uses `बुँदा` / `Point`; `… को प्रतिबन्धात्मक वाक्यांश` / `…, proviso` |
| `text_ne` or `text_en`, `text_sha256` | the node's own printed text, children excluded, lines joined by spaces |
| `page`, `bbox` | first page; one box per page the text is on |
| `deferred_to_rules` | see below |

Every printed line of an instrument lands in exactly one node or in the
preamble (`InstrumentGraph.uncovered()`, tested on all goldens).

## Edges

Every edge reads "from *type* to".

| edge | from → to | source |
|---|---|---|
| `parent` | child → parent | the tree |
| `proviso_of`, `explanation_of` | attachment → node it qualifies | the tree |
| `refers_to` | citing node → cited node | `दफा ३२ को उपदफा (१) बमोजिम`, `उपदफा (२) को खण्ड (ग)`, `बुँदा नं. ५`, `section 32(1)(c)`, lists, ranges |
| `exception_to` | exception → general rule | `उपदफा (१) मा जुनसुकै कुरा लेखिएको भए तापनि …` (the citing node is the exception); `बुँदा नं. ५ को अवस्थामा बाहेक …` (the cited node is) |
| `schedule_of` | schedule → node that cites it | `अनुसूची-१ मा …` |
| `penalty_for` | penalty provision → offence it cites | a node with `सजाय/जरिवाना/कैद हुनेछ` |
| `defines` | | reserved; populated in M5 |
| `repeals`, `amends`, `saved_by` | instrument → instrument (`instrument_edge`) | repeal, amendment and savings provisions |

**References.** `references.py` parses references with a small recursive-descent
grammar over the level words an instrument uses. `profiles.py` maps them:
दफा/उपदफा in an Act, बुँदा/उपबुँदा in a directive, खण्ड, अनुसूची, and the
English words. A chain starting at a section is absolute. One starting lower
is resolved from the citing node outwards, nearest enclosing provision first.
A reference naming another Act is `external`. One naming another directive
(`निर्देशन नं. ६ को बुँदा नं १७`) is resolved when the corpus is stored.
Every reference that does not resolve becomes a `graph_exception` row; none
is dropped.

**Repeal and savings.** A savings provision (`… बमोजिम भए गरेका काम कारबाही
यसै … बमोजिम भए गरेको मानिनेछ`, "anything done … shall be deemed") makes the
repealed instrument `saved`. Without one, it is `repealed`. A repealed
instrument not yet in the corpus gets a stub row so its status can be
recorded. Nothing is deleted: the repealed instrument's provisions stay, with
their status changed.

## deferred_to_rules

The flag is true when a node's own text contains `तोकिए बमोजिम`, `तोकिएको`,
`तोकिएका`, `as prescribed` or `as may be prescribed`. The system must then
say the operative rule is not in this document.

- A node that quotes the phrase (`“तोकिएको” भन्नाले …`) is defining the word,
  not deferring, and is not flagged.
- `तोकिएको` also means "specified" or "designated". `अवधि तोकिएको हुनुपर्ने`
  ("the period must be specified") is flagged too. The rule errs towards
  flagging.

## Closure and snapshot

`publish_snapshot` computes, for every node, the nodes reachable within depth
3 over `parent, defines, refers_to, proviso_of, exception_to, penalty_for,
schedule_of`. `refers_to` is followed forwards only, so a provision needs what
it cites but not everything that cites it. The other types are followed both
ways, so a section reaches its children and provisos.

The rows go into `node_closure` under a new `index_snapshot`. Its
`graph_checksum` is SHA-256 over `urn<TAB>text_sha256<LF>` for every node,
sorted by URN. The previous published snapshot becomes `superseded`.

## Versions

`persist_instrument` writes one version of an instrument. A later version (a
consolidated text after an amendment, with a new `version`) is compared path by
path with the provisions currently in force:

- unchanged kind and text: the row is kept and stays in force;
- changed: the old row's `in_force` ends where the new version starts, its
  status becomes `amended`, and a new row `…#<path>@<version>` starts there;
- gone: the old row ends there and becomes `repealed`.

Nothing is deleted, so a citation resolved "as of" an earlier date still finds
the provision in force then.

## Citations

`legal_graph.citation` holds two pure functions; `legal_graph.citation_service`
holds the service built on them.

- **`format(node, lang, style)`** renders from node metadata only: kinds,
  printed ordinals, the instrument's citation title and the page. `NodeMeta`
  has no text field. The styles are:

  | style | ne | en |
  |---|---|---|
  | `short` | `दफा ३(२)(ख)` | `s. 3(2)(b)` |
  | `full` | `<title> को दफा ३ को उपदफा (२) को खण्ड (ख)` | `section 3, sub-section (2), clause (b) of <title>` |
  | `pinpoint` | full + `, पृष्ठ १` | full + `, p. 1` |

  Directives use `बुँदा` / `pt.` / `point`. A directive's citation title is its
  compilation and number (`एकीकृत निर्देशन (“घ” वर्ग), २०८१ को निर्देशन नं. १/०८१`),
  stored in `instrument.citation_title_ne/en` (migration 0003).
- **`parse(citation, context)`** returns `NodeRef | Ambiguous | Unresolved`.
  Parsing runs in three steps:
  1. **Normalise:** NFC, ASCII digits, lower case, and spaces, commas and quotes
     removed. A comma survives only inside a list.
  2. **Cut out the instrument:** the longest alias wins. Aliases are a title
     with or without its year, `निर्देशन नं. १/०८१`, or `Directive No. 1/081`.
  3. **Tokenise:** longest match over the `ALIASES` table, which covers
     `दफा/धारा/section/sec./s.`, `उपदफा/sub-section/subsec.`, `खण्ड/clause/cl.`,
     `अनुसूची/schedule/sch.` and the rest. A recursive-descent grammar then
     reads the chain.

  Other rules:
  - Chains written "clause (c) of sub-section (1) of section 32" are reversed
    before matching.
  - The index decides the kind of a bare bracket: after a section, `(क)` may
    be a clause or an `(अ)`-series sub-section.
  - The index decides the reading of `(i)`: the letter i or roman one.
  - A chain that starts below section level is relative to `context.from_address`.
  - With no instrument stated or in the context, every instrument is tried.
    When more than one matches, the result is **`Ambiguous` with every
    candidate**, never a pick.
  - `parse_all` splits lists and ranges (`दफा ३ र ४`, `उपदफा (१) र (२)`,
    `दफा ३ देखि ५ सम्म`).
- **`resolve(conn, index, citation, as_of=…)`** parses, takes the version in
  force on `as_of`, and returns:
  - the node;
  - all six labels;
  - the source anchor (document, page, boxes);
  - the published snapshot's closure, in force on `as_of`, grouped into
    `provisos`, `explanations`, `exceptions`, `penalties`, `schedules`,
    `definitions`, `references` and `context`.

  A reachable node falls in a group when a typed edge joins it to the node or
  one of the node's ancestors.

`CitationIndex` (in `citation_index`) is built from the database in about 0.1 s
and cached by the API until a new snapshot is published. The API serves it as
`GET /citation/resolve?q=…&as_of=…[&instrument=…][&from=…]`:

| status | meaning |
|---|---|
| 200 | resolved |
| 300 | ambiguous; lists the candidates |
| 404 | unresolved; includes a reason |
| 422 | bad `as_of` |

No model is on this path. The tests enforce this by checking imports and
refusing all sockets during a request.

`pytest -m invariant` checks four invariants. The corpus is every NRB
directive plus a synthetic Act in two versions and an English Act (see
`legal_graph.corpus`):

1. **Round trip:** every node version × 3 styles × 2 languages parses back to
   itself: 1,020 versions, 6,120 citations. Hypothesis adds 1,500
   practitioner variants: any alias, each digit in either script, spaces
   dropped or doubled, "of" chains in either order.
2. **Self-reference:** every reference M3 extracted, parsed under its own
   directive from the citing provision, names exactly the provisions M3
   linked it to. That is 66 in-directive references (lists split by
   `parse_all`) and 25 cross-directive references. The 24 references M3
   recorded as `unresolved_reference` exceptions return `Unresolved`. Their
   targets are not in the corpus: schedules printed in the compilation's
   annex, `उपबुँदा` used for a clause, or a point the directive does not have.
3. **Temporal:** each provision changed by the amendment resolves to
   different nodes on either side of it; unchanged ones to the same node.
4. **No silent guessing:** a short citation with no instrument returns
   `Ambiguous` with exactly the provisions it can denote whenever there is
   more than one (over 1,000 cases in the directives). It never returns a
   node.

The API test resolves 400 corpus citations, including the 300 and 404 paths.
p99 is about 25 ms against the 1 s target.

## NRB unified directive

`nrb.py` splits the compilation into its directives (`split.py`). Each
directive is an instrument `np-nrb/unified-directive/microfinance-d/<year>/<n>`.
A heading line `निर्देशन नं. N/YYY` starts one. The bank's letterhead
above each heading is recognised by repetition and dropped. The cover, the
table of contents, and the closing annex of forms and schedules (from the
divider `निर्देशन फारामहरु तथा अनुसूचीहरु`) belong to no directive.

Run over the whole 2081 compilation (20 directives, 976 nodes, every
printed line placed), the build gives:

- 195 points, 243 subsections, 370 clauses, 101 subclauses, 63 provisos and 4
  explanations;
- 66 internal `refers_to` and 3 `exception_to` edges;
- one resolved cross-directive link: directive 17, point 4(ङ)(३) → directive 6, point 17;
- 54 nodes flagged `deferred_to_rules`;
- 10,375 closure rows.

It records 24 unresolved references, which are genuine gaps in the text:

- schedules printed in the compilation's annex, not in the directive;
- `उपबुँदा` written where a subclause or clause is meant;
- citations of a point the directive does not have.

It also records 20 unidentified repealed instruments ("circulars issued on
this subject until Poush 2081").

## Goldens

`tests/golden/` holds three directives of the real PDF, each as two files:

- `<name>.json`, which the test reproduces exactly;
- `<name>.review.md`, a review sheet.

| golden | pages | nodes |
|---|---|---|
| `nrb_2081_d01_capital` (directive 1, capital adequacy) | 4–9 | 60 |
| `nrb_2081_d03_credit_limits` (directive 3) | 15–17 | 24 |
| `nrb_2081_d15_funding` (directive 15) | 75–77 | 44 |

They were generated, then checked node by node against the printed text. They
count as **candidate** gold until a Nepali reader has spot-checked the review
sheets. Regenerate with `make graph-goldens` and review every changed node
before committing.

No Act was available as a real instrument. Act-specific grammar is tested on
synthetic text in `tests/test_parser.py`: `परिच्छेद`, दफा references, English
Part/Section/Provided/Explanation.

## Known limits

- Tables and formulas stay as text inside the clause that introduces them.
- An explanation's own numbered items (`स्पष्टीकरण (१) … (२) …`) stay inside
  the explanation's text.
- A proviso's or explanation's clauses become children only when they start a
  new series at `(क)`.
- Indentation comes from the text layer. On OCR pages it is noisier, so
  attachment there falls back towards the preceding node.
