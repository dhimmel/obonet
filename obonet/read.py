from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any, NamedTuple

import networkx

from .io import PathType, open_read_file

logger = logging.getLogger(__name__)


def read_obo(
    path_or_file: PathType,
    ignore_obsolete: bool = True,
    encoding: str | None = "utf-8",
    include_clauses: bool = False,
) -> networkx.MultiDiGraph[str]:
    """
    Return a `networkx.MultiDiGraph` of the ontology serialized by the specified path or file.

    This function attempts to follow the specification at
    <http://owlcollab.github.io/oboformat/doc/obo-syntax.html>.

    Parameters:
    - `path_or_file`: path, URL, or open file object.
      For a path or URL, compression is inferred from the file extension.
    - `ignore_obsolete`: when true (default),
      terms marked `is_obsolete` are not added to the graph.
    - `encoding`: the character set encoding of `path_or_file` when it is a path or URL.
      Set to `None` for the platform-dependent locale default.
    - `include_clauses`: when true,
      include the full parsed OBO clauses under the `_clauses` key.
    """
    with open_read_file(path_or_file, encoding=encoding) as obo_file:
        sections = get_sections(obo_file, include_clauses=include_clauses)

    header = sections.header
    if "ontology" in header:
        header["name"] = header.get("ontology")
    if "name" not in header:
        logger.warning("name and ontology keys are both missing")
    graph: networkx.MultiDiGraph[str] = networkx.MultiDiGraph(
        typedefs=sections.typedefs, instances=sections.instances, **header
    )

    edge_tuples = []

    for term in sections.terms:
        is_obsolete = term.get("is_obsolete", "false") == "true"
        if ignore_obsolete and is_obsolete:
            continue
        term_id = term.pop("id")
        graph.add_node(term_id, **term)

        for target_term in term.pop("is_a", []):
            edge_tuple = term_id, "is_a", target_term
            edge_tuples.append(edge_tuple)

        for relationship in term.pop("relationship", []):
            typedef, target_term = relationship.split(" ")
            edge_tuple = term_id, typedef, target_term
            edge_tuples.append(edge_tuple)

    for term0, typedef, term1 in edge_tuples:
        graph.add_edge(term0, term1, key=typedef)

    return graph


class OboSections(NamedTuple):
    """
    Parsed stanzas of an OBO file.
    `typedefs`, `terms`, and `instances` contain a dictionary per stanza.
    """

    typedefs: list[dict[str, Any]]
    terms: list[dict[str, Any]]
    instances: list[dict[str, Any]]
    header: dict[str, Any]


def split_stanzas(lines: Iterator[str]) -> Iterator[list[str]]:
    """
    Yield the lines of the header (if any) and then of each stanza.
    Blank lines and whole-line comments are allowed anywhere in the file and ignored
    (inline "!" comments are handled by parse_tag_line).
    """
    stanza_lines: list[str] = []
    for line in lines:
        if line.startswith("!") or not line.strip():
            continue
        if stanza_lines and line.startswith(("[Typedef]", "[Term]", "[Instance]")):
            yield stanza_lines
            stanza_lines = []
        stanza_lines.append(line)
    if stanza_lines:
        yield stanza_lines


def get_sections(
    lines: Iterator[str],
    include_clauses: bool = False,
) -> OboSections:
    """
    Separate the lines of an OBO file into stanzas and parse them.
    """
    typedefs, terms, instances = [], [], []
    header = None
    for stanza_type_line, *stanza_lines in split_stanzas(lines):
        if stanza_type_line.startswith("[Typedef]"):
            typedef = parse_stanza(
                stanza_lines, typedef_tag_singularity, include_clauses=include_clauses
            )
            typedefs.append(typedef)
        elif stanza_type_line.startswith("[Term]"):
            term = parse_stanza(
                stanza_lines, term_tag_singularity, include_clauses=include_clauses
            )
            terms.append(term)
        elif stanza_type_line.startswith("[Instance]"):
            instance = parse_stanza(
                stanza_lines, instance_tag_singularity, include_clauses=include_clauses
            )
            instances.append(instance)
        else:
            header_lines = [stanza_type_line, *stanza_lines]
            header = parse_stanza(
                header_lines, header_tag_singularity, include_clauses=include_clauses
            )
    if header is None:
        logger.warning("got no header information")
        header = {}
    return OboSections(typedefs, terms, instances, header)


# regular expression to parse key-value pair lines.
tag_line_pattern = re.compile(
    r"""^
    (?P<tag>.+?):\s*             # tag and separator
    (?P<value>                   # value: match anything (non-greedy),
        (?:"(?:[^"\\]|\\.)*"|\\.|.)*?  # consuming "quoted strings" and
    )                            # escapes whole, so '!' and '{' in them are kept
    (?:\s+                       # optional trailing modifier
        (?P<trailing_modifier>
            (?<!\\)\{[^{}]*\}    # match unescaped {...}
        )
    )?
    (?:\s+
        (?P<comment>            # optional comment
            (?<!\\)![^\n]*      # match unescaped ! followed by any characters
        )
    )?
    \s*$                        # optional trailing whitespace
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class TagLine:
    """
    Parsed components of a single OBO tag line.
    `trailing_modifier` and `comment` are `None` when absent from the line.
    """

    tag: str
    value: str | None
    trailing_modifier: str | None
    comment: str | None


def parse_tag_line(line: str) -> TagLine:
    """
    Parse a line representing a single tag-value pair into a `TagLine`.
    """
    match = re.match(tag_line_pattern, line)
    if match is None:
        message = f"Tag-value pair parsing failed for:\n{line}"
        raise ValueError(message)
    tag = match.group("tag")
    value = match.group("value")
    trailing_modifier = match.group("trailing_modifier")
    if trailing_modifier:
        trailing_modifier = trailing_modifier.strip("{}")
    comment = match.group("comment")
    if comment:
        comment = comment.lstrip("! ")
    return TagLine(
        tag=tag,
        value=value,
        trailing_modifier=trailing_modifier,
        comment=comment,
    )


def parse_stanza(
    lines: list[str],
    tag_singularity: dict[str, bool],
    include_clauses: bool = False,
) -> dict[str, Any]:
    """
    Return a dictionary representation of a stanza.
    """
    stanza: dict[str, Any] = {}
    clauses: dict[str, list[dict[str, str | None]]] = {}
    for line in lines:
        if line.startswith("!"):
            continue
        tag_line = parse_tag_line(line)
        if include_clauses:
            clauses.setdefault(tag_line.tag, []).append(asdict(tag_line))
        if tag_singularity.get(tag_line.tag, False):
            stanza[tag_line.tag] = tag_line.value
        else:
            stanza.setdefault(tag_line.tag, []).append(tag_line.value)
    if include_clauses:
        stanza["_clauses"] = clauses
    return stanza


header_tag_singularity = {
    "format-version": True,
    "data-version": True,
    "version": True,  # deprecated
    "ontology": True,
    "date": True,
    "saved-by": True,
    "auto-generated-by": True,
    "subsetdef": False,
    "import": False,
    "synonymtypedef": False,
    "idspace": False,
    "default-relationship-id-prefix": True,
    "id-mapping": False,
    "remark": False,
    # The following tags are new in OBO 1.4
    "treat-xrefs-as-equivalent": False,
    "treat-xrefs-as-genus-differentia": False,
    "treat-xrefs-as-relationship": False,
    "treat-xrefs-as-is_a": False,
    "relax-unique-identifier-assumption-for-namespace": False,
    "relax-unique-label-assumption-for-namespace": False,
}

term_tag_singularity = {
    "id": True,
    "is_anonymous": True,
    "name": True,
    "namespace": True,
    "alt_id": False,
    "def": True,
    "comment": True,
    "subset": False,
    "synonym": False,
    "exact_synonym": False,  # deprecated
    "narrow_synonym": False,  # deprecated
    "broad_synonym": False,  # deprecated
    "xref": False,
    "xref_unk": False,
    "is_a": False,
    "intersection_of": False,
    "union_of": False,
    "disjoint_from": False,
    "relationship": False,
    "is_obsolete": True,
    "replaced_by": False,
    "consider": False,
    "use_term": False,  # deprecated
    "builtin": True,
    # Additional tags in 1.4:
    "created_by": True,
    "creation_date": True,
}

typedef_tag_singularity = {
    "id": True,
    "is_anonymous": True,
    "name": True,
    "namespace": True,
    "alt_id": False,
    "def": True,
    "domain": True,
    "range": True,
    "inverse_of": False,
    "transitive_over": False,
    "is_cyclic": True,
    "is_reflexive": True,
    "is_symmetric": True,
    "is_anti_symmetric": True,
    "is_transitive": True,
    "is_metadata_tag": True,
    "is_class_level": True,
    # Additional tags in 1.4:
    "union_of": False,
    "intersection_of": False,
    "disjoint_from": False,
}

instance_tag_singularity = {
    "id": True,
    "is_anonymous": True,
    "name": True,
    "namespace": True,
    "alt_id": False,
    "def": False,
    "comment": True,
    "subset": False,
    "synonym": False,
    "xref": False,
    "instance_of": True,
    "property_value": False,
    "relationship": False,
    "created_by": True,
    "creation_date": True,
    "is_obsolete": True,
    "replaced_by": False,
    "consider": False,
}
