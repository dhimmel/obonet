import io
import pathlib
import textwrap
from collections.abc import Callable

import pytest

import obonet
from obonet.read import TagLine, parse_stanza, parse_tag_line, term_tag_singularity

data_dir = pathlib.Path(__file__).parent.joinpath("data")


def test_read_taxrank_file() -> None:
    """
    Test reading the taxrank ontology OBO file.
    """
    with data_dir.joinpath("taxrank.obo").open() as read_file:
        taxrank = obonet.read_obo(read_file)
    assert len(taxrank) == 61
    assert taxrank.nodes["TAXRANK:0000001"]["name"] == "phylum"
    assert "NCBITaxon:kingdom" in taxrank.nodes["TAXRANK:0000017"]["xref"]


compression_extensions = [
    pytest.param("", id="uncompressed"),
    pytest.param(".gz", id="gzip"),
    pytest.param(".bz2", id="bzip2"),
    pytest.param(".xz", id="xz"),
]


@pytest.mark.parametrize("extension", compression_extensions)
@pytest.mark.parametrize(
    "path_type",
    [
        pytest.param(str, id="str"),
        pytest.param(pathlib.Path, id="pathlib"),
    ],
)
def test_read_taxrank_path(
    extension: str, path_type: Callable[[pathlib.Path], str | pathlib.Path]
) -> None:
    """
    Test reading the taxrank ontology OBO file from paths,
    including compressed paths.
    """
    path = path_type(data_dir.joinpath(f"taxrank.obo{extension}"))
    taxrank = obonet.read_obo(path)
    assert len(taxrank) == 61


@pytest.mark.parametrize("extension", compression_extensions)
def test_read_taxrank_url(extension: str) -> None:
    """
    Test reading the taxrank ontology OBO file from URLs,
    including compressed URLs.
    """
    url = (
        f"https://github.com/dhimmel/obonet/raw/main/tests/data/taxrank.obo{extension}"
    )
    taxrank = obonet.read_obo(url)
    assert len(taxrank) == 61


def test_read_brenda_subset() -> None:
    """
    Test reading a subset of the BrendaTissue.obo file.
    This file does not set the ontology tag,
    see <https://github.com/dhimmel/obonet/issues/10>.
    It also contains some unicode characters that should fail if not read as utf-8,
    see <https://github.com/dhimmel/obonet/issues/27>.
    """
    path = data_dir.joinpath("brenda-subset.obo")
    brenda = obonet.read_obo(path)
    assert len(brenda) == 1
    assert "name" not in brenda.graph
    assert "ontology" not in brenda.graph
    assert "™⏸⟟⎞▹◬⽷⹽⫥⠷⩶⥣ⱸ♖⬭⌉⌐⦦" in brenda.graph["comment"][0]


@pytest.mark.parametrize("ontology", ["doid", "go", "pato"])
def test_read_obo(ontology: str) -> None:
    """
    Test that reading ontology does not error.
    """
    url = f"http://purl.obolibrary.org/obo/{ontology}.obo"
    graph = obonet.read_obo(url)
    assert graph


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            "saved-by: vw",
            TagLine("saved-by", "vw", None, None),
            id="no-newline",
        ),
        pytest.param(
            "saved-by: vw\n",
            TagLine("saved-by", "vw", None, None),
            id="newline",
        ),
        pytest.param(
            'synonym: "ovarian ring canal" NARROW []\n',
            TagLine("synonym", '"ovarian ring canal" NARROW []', None, None),
            id="tag-and-value",
        ),
        pytest.param(
            "is_a: GO:0005102 ! receptor binding\n",
            TagLine("is_a", "GO:0005102", None, "receptor binding"),
            id="comment",
        ),
        pytest.param(
            'xref: UMLS:C0226369 {source="ncithesaurus:Obturator_Artery"}\n',
            TagLine(
                "xref", "UMLS:C0226369", 'source="ncithesaurus:Obturator_Artery"', None
            ),
            id="trailing-modifier",
        ),
        pytest.param(
            'xref: UMLS:C0022131 {source="ncithesaurus:Islet_of_Langerhans"} ! Islets of Langerhans\n',
            TagLine(
                "xref",
                "UMLS:C0022131",
                'source="ncithesaurus:Islet_of_Langerhans"',
                "Islets of Langerhans",
            ),
            id="trailing-modifier-and-comment",
        ),
        pytest.param(
            "synonym: not a real example \\!\n",
            TagLine("synonym", r"not a real example \!", None, None),
            id="backslashed-exclamation",
        ),
        pytest.param(
            'synonym: "10*3.{copies}/mL" EXACT [] {http://purl.obolibrary.org/something="AB"}',
            TagLine(
                "synonym",
                '"10*3.{copies}/mL" EXACT []',
                'http://purl.obolibrary.org/something="AB"',
                None,
            ),
            id="curly-braces-in-value",
        ),
        pytest.param(
            'def: "q towards e2 if and only if q is a relational quality such that '
            'q inheres-in some e, and e != e2 and q is dependent on e2" []',
            TagLine(
                "def",
                '"q towards e2 if and only if q is a relational quality such that '
                'q inheres-in some e, and e != e2 and q is dependent on e2" []',
                None,
                None,
            ),
            id="exclamation-in-quotes",
        ),
        pytest.param(
            'def: "value with \\"quoted !\\" and e != e2" [PMID:1] '
            '{source="a ! b"} ! real comment\n',
            TagLine(
                "def",
                '"value with \\"quoted !\\" and e != e2" [PMID:1]',
                'source="a ! b"',
                "real comment",
            ),
            id="exclamation-in-quotes-with-comment",
        ),
        pytest.param(
            'name: 5\\" tube ! see "drawing"\n',
            TagLine("name", '5\\" tube', None, 'see "drawing"'),
            id="escaped-quote-outside-quotes",
        ),
        pytest.param(
            "is_a: GO:0005102  ! receptor binding\n",
            TagLine("is_a", "GO:0005102", None, "receptor binding"),
            id="multiple-spaces-before-comment",
        ),
        pytest.param(
            'xref: UMLS:C0022131  {source="foo"}  ! Islets of Langerhans\n',
            TagLine("xref", "UMLS:C0022131", 'source="foo"', "Islets of Langerhans"),
            id="multiple-spaces-before-modifier-and-comment",
        ),
    ],
)
def test_parse_tag_line(line: str, expected: TagLine) -> None:
    assert parse_tag_line(line) == expected


def test_parse_stanza_with_clauses() -> None:
    lines = [
        'xref: DOID:14250 {source="MONDO:equivalentTo"} ! Down syndrome',
        'xref: GARD:0010247 {source="MONDO:equivalentTo"}',
        "xref: MESH:D004314 ! Down Syndrome",
        "xref: NCIT:C2993",
    ]
    stanza = parse_stanza(lines, term_tag_singularity, include_clauses=True)
    assert stanza["xref"] == [
        "DOID:14250",
        "GARD:0010247",
        "MESH:D004314",
        "NCIT:C2993",
    ]
    assert stanza["_clauses"] == {
        "xref": [
            {
                "tag": "xref",
                "value": "DOID:14250",
                "trailing_modifier": 'source="MONDO:equivalentTo"',
                "comment": "Down syndrome",
            },
            {
                "tag": "xref",
                "value": "GARD:0010247",
                "trailing_modifier": 'source="MONDO:equivalentTo"',
                "comment": None,
            },
            {
                "tag": "xref",
                "value": "MESH:D004314",
                "trailing_modifier": None,
                "comment": "Down Syndrome",
            },
            {
                "tag": "xref",
                "value": "NCIT:C2993",
                "trailing_modifier": None,
                "comment": None,
            },
        ]
    }


def test_read_obo_with_clauses() -> None:
    path = data_dir.joinpath("taxrank.obo")
    taxrank = obonet.read_obo(path)
    assert "_clauses" not in taxrank.graph
    assert "_clauses" not in taxrank.graph["typedefs"][0]
    node = taxrank.nodes["TAXRANK:0000001"]
    assert "_clauses" not in node

    taxrank = obonet.read_obo(path, include_clauses=True)
    assert taxrank.graph["_clauses"]["format-version"] == [
        {
            "tag": "format-version",
            "value": "1.2",
            "trailing_modifier": None,
            "comment": None,
        }
    ]
    assert taxrank.graph["typedefs"][0]["_clauses"]["id"] == [
        {
            "tag": "id",
            "value": "TAXRANK:1000000",
            "trailing_modifier": None,
            "comment": None,
        }
    ]
    node = taxrank.nodes["TAXRANK:0000001"]
    clauses = node["_clauses"]
    assert clauses["id"] == [
        {
            "tag": "id",
            "value": "TAXRANK:0000001",
            "trailing_modifier": None,
            "comment": None,
        }
    ]
    assert clauses["name"] == [
        {
            "tag": "name",
            "value": "phylum",
            "trailing_modifier": None,
            "comment": None,
        }
    ]


def test_ignore_obsolete_nodes() -> None:
    """Test that obsolete terms are excluded by default."""
    path = data_dir.joinpath("brenda-subset.obo")
    brenda = obonet.read_obo(path)
    nodes = brenda.nodes(data=True)
    assert "BTO:0000311" not in nodes


def test_presence_of_obsolete_nodes() -> None:
    """Test that obsolete terms are included when `ignore_obsolete=False`."""
    path = data_dir.joinpath("brenda-subset.obo")
    brenda = obonet.read_obo(path, ignore_obsolete=False)
    nodes = brenda.nodes(data=True)
    assert "BTO:0000311" in nodes
    node = nodes["BTO:0000311"]
    assert node["is_obsolete"] == "true"


def test_comment_lines_anywhere() -> None:
    """
    Whole-line comments ("!") are allowed anywhere: as standalone blocks,
    immediately before a stanza, and at the end of the file.
    """
    obo = textwrap.dedent(
        """\
        format-version: 1.2
        ontology: foo

        ! a standalone comment block

        ! a comment immediately before a stanza
        [Term]
        id: A
        name: example

        ! trailing comment
        """
    )
    graph = obonet.read_obo(io.StringIO(obo))
    assert graph.graph["format-version"] == "1.2"
    assert graph.graph["ontology"] == "foo"
    assert list(graph) == ["A"]
    assert graph.nodes["A"] == {"name": "example"}


def test_blank_lines_ignored() -> None:
    """
    Blank lines do not end the header or a stanza,
    and are not required before a stanza.
    """
    obo = textwrap.dedent(
        """\
        format-version: 1.4

        ontology: foo
        [Term]
        id: A

        name: example
        [Typedef]
        id: part_of

        """
    )
    graph = obonet.read_obo(io.StringIO(obo))
    assert graph.graph["format-version"] == "1.4"
    assert graph.graph["ontology"] == "foo"
    assert graph.graph["typedefs"] == [{"id": "part_of"}]
    assert dict(graph.nodes(data=True)) == {"A": {"name": "example"}}
