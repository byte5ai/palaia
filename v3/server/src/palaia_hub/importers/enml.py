"""ENML — the XHTML subset Evernote stores a note in — to Markdown.

A small, contained converter on the standard library's
:class:`html.parser.HTMLParser`, chosen over a third-party HTML-to-Markdown
library: none is in the dependency tree, the candidates either carry a GPL
licence (html2text) or pull in a parser stack of their own (markdownify on
BeautifulSoup), and ENML is a closed element list that a few hundred lines
cover. ``HTMLParser`` never fetches anything and knows no DTD, so it cannot
expand entities beyond the fixed HTML5 named-character table — which is
also what ENML needs: its DTD pulls in the XHTML Latin-1, symbol and
special entity sets (``&nbsp;``, ``&mdash;``, …), which a strict XML parser
without that DTD would reject.

Format sources (each rule below names the one it follows):

- ENML 2 DTD, http://xml.evernote.com/pub/enml2.dtd — the element list
  (``en-note``, ``en-media``, ``en-todo``, ``en-crypt`` and the XHTML
  subset), ``en-todo checked``, ``en-media hash``/``type``, ``en-crypt
  hint``;
- Evernote 10 notes as exported, in the yarle and Joplin test exports
  collected in github.com/marph91/jimmy-test-data
  (``test_data/evernote/test_3/yarle/test-checklist.enex``,
  ``test-noteWithCodeBlock.enex``, ``test_2/joplin/tasks.enex``): checklists
  as ``<ul style="--en-todo:true;">`` with ``<li style="--en-checked:…">``,
  code blocks as ``<div style="…-en-codeblock:true…">`` with one ``<div>``
  per line, task groups as ``<div style="--en-task-group:true;
  --en-id:<id>">`` placeholders; the Obsidian importer's ENEX rules
  (github.com/obsidianmd/obsidian-importer, ``src/formats/evernote/``,
  MIT) were read as a cross-check, no code was taken from it;
- Markdown escaping of note text: turndown's escape list
  (github.com/mixmark-io/turndown, ``src/utilities.js``,
  ``markdownEscapes``), which that importer applies to ENEX text, with its
  intraword ``_`` kept as written (CommonMark: an ``_`` inside a word is no
  emphasis), at line starts instead of at text-node starts, and two
  additions turndown lacks: ``<`` before a tag name, ``/``, ``!`` or ``?``
  (an HTML tag, comment or autolink) and ``&`` before a character
  reference, so ``&lt;em&gt;`` in a note stays the text ``<em>``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser

#: Elements without content (HTML void elements plus ENML's own).
_VOID = frozenset({"br", "hr", "img", "en-media", "en-todo", "col", "area", "meta", "link"})
#: Elements whose content is never note text.
_SKIP = frozenset({"head", "title", "style", "script", "object", "embed", "applet", "iframe"})
#: Block elements rendered as their own line(s).
_LINE_BLOCKS = frozenset({"div", "center", "address", "section", "article", "header", "footer"})
_HEADINGS = {f"h{level}": level for level in range(1, 7)}
#: Deepest element nesting the tree keeps; deeper content is attached to the
#: element at this depth, so hostile nesting cannot exhaust the stack.
MAX_DEPTH = 200

_WS_RE = re.compile(r"[ \t\n\r\f ]+")
_TASK_GROUP_ID_RE = re.compile(r"--en-id:\s*([^;\s]+)")
_BOLD_RE = re.compile(r"font-weight:\s*(?:bold|[6-9]00)", re.IGNORECASE)
_ITALIC_RE = re.compile(r"font-style:\s*italic", re.IGNORECASE)
_STRIKE_RE = re.compile(r"text-decoration[^;]*line-through", re.IGNORECASE)
#: Evernote 7 ("-evernote-highlight:true", yarle test-highlights.enex) and
#: Evernote 10 ("--en-highlight:<colour>") highlights.
_HIGHLIGHT_RE = re.compile(r"-evernote-highlight:\s*true|--en-highlight\s*:", re.IGNORECASE)
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
#: Note text that Markdown would read as syntax anywhere in a line: a
#: backslash before punctuation, emphasis, code and link brackets, an ``_``
#: not inside a word, an HTML tag or a character reference.
_INLINE_SYNTAX_RE = re.compile(
    r"\\(?=[!-/:-@\[-`{-~])"
    r"|[*`\[\]]"
    r"|_(?![^\W_])|(?<![^\W_])_"
    r"|<(?=[A-Za-z/!?])"
    r"|&(?=[A-Za-z][A-Za-z0-9]*;|#[0-9]+;|#[xX][0-9A-Fa-f]+;)"
)
#: Note text that Markdown reads as a block at the start of a line: a list
#: item, a heading, a quote, a setext underline, a fence.
_LINE_START_SYNTAX_RE = re.compile(r"^(?:[-=>]|\+ |#{1,6}(?= |$)|~~~|[0-9]{1,9}(?=[.)]( |$)))")


@dataclass
class Node:
    """One element of the parsed note."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)


class _TreeBuilder(HTMLParser):
    """A forgiving element tree: unknown end tags are ignored, an end tag
    closes every element opened after its start tag (HTML's own repair)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self._stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {name: value or "" for name, value in attrs})
        self._stack[-1].children.append(node)
        if tag not in _VOID and len(self._stack) < MAX_DEPTH:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack[-1].children.append(Node(tag, {name: value or "" for name, value in attrs}))

    def handle_endtag(self, tag: str) -> None:
        for depth in range(len(self._stack) - 1, 0, -1):
            if self._stack[depth].tag == tag:
                del self._stack[depth:]
                return

    def handle_data(self, data: str) -> None:
        children = self._stack[-1].children
        if children and isinstance(children[-1], str):
            children[-1] += data
        else:
            children.append(data)


def parse_enml(content: str) -> Node:
    """The element tree of an ENML document (``<?xml``/``<!DOCTYPE`` ignored)."""
    builder = _TreeBuilder()
    builder.feed(content)
    builder.close()
    return builder.root


#: ``(attributes of an en-media element) -> text`` that stands in for it.
MediaRenderer = Callable[[dict[str, str]], str]
#: ``(link text, evernote:// href) -> Markdown`` for a note link, or ``None``
#: to keep the link as it is.
NoteLinkRenderer = Callable[[str, str], str | None]
#: ``(task group id) -> Markdown task lines`` (``""`` when the group is empty).
TaskGroupRenderer = Callable[[str], str]


@dataclass
class Hooks:
    """What the converter asks the ENEX source about: attachments, note
    links and Evernote 10 task groups."""

    media: MediaRenderer
    note_link: NoteLinkRenderer
    task_group: TaskGroupRenderer


class _Out:
    """A Markdown buffer that knows whether it stands at a line start.

    It tracks its last two characters and whether anything but whitespace
    was written, so the line checks stay O(1) on large notes.
    """

    def __init__(self, tail: str = "") -> None:
        self.parts: list[str] = []
        #: What precedes the buffer: an inline element's buffer starts with
        #: the tail of the text it continues.
        self.tail = tail[-2:]
        self.has_text = False

    def write(self, text: str) -> None:
        if not text:
            return
        self.parts.append(text)
        self.tail = (self.tail + text)[-2:]
        if not self.has_text and text.strip():
            self.has_text = True

    def value(self) -> str:
        return "".join(self.parts)

    def at_line_start(self) -> bool:
        """At a line start or after a space: leading spaces would double."""
        return not self.tail or self.tail.endswith(("\n", " "))

    def at_line_begin(self) -> bool:
        """At the very start of a line, where Markdown reads block syntax."""
        return not self.tail or self.tail.endswith("\n")

    def newline(self) -> None:
        """Start a new line unless the buffer is empty or already at one."""
        if self.tail and not self.tail.endswith("\n"):
            self.write("\n")

    def blank_line(self) -> None:
        """Leave one blank line before what comes next (not at the start)."""
        if not self.has_text or self.tail == "\n\n":
            return
        self.write("\n" if self.tail.endswith("\n") else "\n\n")


class _Renderer:
    def __init__(self, hooks: Hooks) -> None:
        self.hooks = hooks

    # -- entry points -----------------------------------------------------

    def render(self, node: Node) -> str:
        out = _Out()
        self._children(node, out, in_li=False)
        return out.value()

    def _children(self, node: Node, out: _Out, *, in_li: bool) -> None:
        for child in node.children:
            if isinstance(child, str):
                self._text(child, out)
            else:
                self._element(child, out, in_li=in_li)

    def _inline(self, node: Node, *, in_li: bool = False, after: _Out | None = None) -> str:
        """``node``'s content as Markdown; ``after`` is the buffer it
        continues (an inline element), so a space it starts with is kept
        after text and dropped at a line start."""
        out = _Out(after.tail if after is not None else "")
        self._children(node, out, in_li=in_li)
        return out.value()

    # -- text and elements -----------------------------------------------

    @staticmethod
    def _text(text: str, out: _Out) -> None:
        collapsed = _WS_RE.sub(" ", text)
        if out.at_line_start():
            collapsed = collapsed.lstrip(" ")
        out.write(escape_text(collapsed, line_start=out.at_line_begin()))

    def _element(self, node: Node, out: _Out, *, in_li: bool) -> None:
        tag = node.tag
        style = node.attrs.get("style", "")
        if tag in _SKIP:
            return
        if tag == "br":
            out.write("\n")
        elif tag in _LINE_BLOCKS:
            self._line_block(node, style, out, in_li=in_li)
        elif tag == "p":
            out.blank_line()
            out.write(self._inline(node, in_li=in_li).strip(" "))
            out.blank_line()
        elif tag in _HEADINGS:
            text = " ".join(self._inline(node).split())
            if text:
                out.blank_line()
                out.write(f"{'#' * _HEADINGS[tag]} {text}")
                out.blank_line()
        elif tag in ("ul", "ol"):
            # Inside an item, a sub-list follows on the next line (a blank
            # line would make the whole list loose).
            separate = out.newline if in_li else out.blank_line
            separate()
            out.write(self._list(node))
            separate()
        elif tag == "li":  # an item outside any list: a list of one
            out.blank_line()
            out.write(self._list(Node("ul", {}, [node])))
            out.blank_line()
        elif tag == "table":
            table = self._table(node)
            if table:
                out.blank_line()
                out.write(table)
                out.blank_line()
        elif tag == "pre":
            self._code_block(node, out)
        elif tag == "blockquote":
            inner = _tidy(self._inline(node))
            if inner:
                out.blank_line()
                out.write("\n".join(f"> {line}" if line else ">" for line in inner.split("\n")))
                out.blank_line()
        elif tag == "hr":
            out.blank_line()
            out.write("---")
            out.blank_line()
        elif tag == "a":
            self._link(node, out)
        elif tag == "img":
            self._image(node, out)
        elif tag == "en-media":
            out.write(self.hooks.media(node.attrs))
        elif tag == "en-todo":
            # ENML DTD: en-todo checked="true|false". Inside a list item the
            # item already has its bullet (newer Evernote builds); elsewhere
            # it starts a task line of its own.
            box = "[x] " if node.attrs.get("checked", "").lower() == "true" else "[ ] "
            out.write(box if in_li else f"- {box}")
        elif tag == "en-crypt":
            self._encrypted(node, out)
        elif tag in ("b", "strong"):
            out.write(_wrap(self._inline(node, in_li=in_li, after=out), "**"))
        elif tag in ("i", "em", "cite", "dfn", "var"):
            out.write(_wrap(self._inline(node, in_li=in_li, after=out), "*"))
        elif tag in ("s", "strike", "del"):
            out.write(_wrap(self._inline(node, in_li=in_li, after=out), "~~"))
        elif tag in ("code", "tt", "kbd", "samp"):
            # Code is verbatim: its text, never escaped or styled.
            code = _code_text(node)
            if out.at_line_start():
                code = code.lstrip()
            out.write(_spaced(code, _code_span(code)))
        elif tag == "span":
            self._span(node, style, out, in_li=in_li)
        elif tag == "dt":
            out.newline()
            out.write(_wrap(self._inline(node), "**"))
            out.newline()
        elif tag == "dd":
            out.newline()
            out.write(self._inline(node).strip())
            out.newline()
        else:
            # font, u, ins, sup, sub, small, big, abbr, q, dl, caption, …:
            # the text matters, the styling has no Markdown form.
            self._children(node, out, in_li=in_li)

    def _line_block(self, node: Node, style: str, out: _Out, *, in_li: bool) -> None:
        # yarle test-noteWithCodeBlock.enex (Evernote 7: "-en-codeblock:true")
        # and test-checklist.enex (Evernote 10: "--en-codeblock:true").
        if "-en-codeblock:true" in style.replace(" ", ""):
            self._code_block(node, out)
            return
        # Joplin test tasks.enex: an Evernote 10 task group is a placeholder
        # div; the tasks themselves are <task> elements of the note.
        if "--en-task-group:true" in style.replace(" ", ""):
            match = _TASK_GROUP_ID_RE.search(style)
            tasks = self.hooks.task_group(match.group(1)) if match else ""
            if tasks:
                out.blank_line()
                out.write(tasks)
                out.blank_line()
            return
        # Evernote writes one <div> per line; <div><br/></div> is an empty line.
        out.newline()
        inner = self._inline(node, in_li=in_li)
        out.write(inner.strip(" "))
        out.newline()

    def _span(self, node: Node, style: str, out: _Out, *, in_li: bool) -> None:
        inner = self._inline(node, in_li=in_li, after=out)
        if _HIGHLIGHT_RE.search(style):
            inner = _wrap(inner, "==")
        if _BOLD_RE.search(style):
            inner = _wrap(inner, "**")
        if _ITALIC_RE.search(style):
            inner = _wrap(inner, "*")
        if _STRIKE_RE.search(style):
            inner = _wrap(inner, "~~")
        out.write(inner)

    def _link(self, node: Node, out: _Out) -> None:
        href = node.attrs.get("href", "").strip()
        inner = self._inline(node, after=out)
        text = " ".join(inner.split())
        # What the link shows, as plain text: the title a note link names.
        shown = " ".join(_code_text(node).split())
        if not href:
            out.write(_spaced(inner, text))
            return
        if href.lower().startswith("evernote:"):
            # An ENEX export carries no note ids, so a note link can only
            # be matched by the title it shows (obsidian-importer, locale
            # "importer.evernote.msg-unresolved-links").
            rendered = self.hooks.note_link(shown, href)
            if rendered is not None:
                out.write(_spaced(inner, rendered))
                return
        if not text or shown == href:
            out.write(_spaced(inner, f"<{href}>"))
            return
        destination = f"<{href}>" if any(char in href for char in " ()") else href
        out.write(_spaced(inner, f"[{text}]({destination})"))

    @staticmethod
    def _image(node: Node, out: _Out) -> None:
        src = node.attrs.get("src", "").strip()
        alt = " ".join(node.attrs.get("alt", "").split())
        if not src:
            return
        if src.lower().startswith("data:"):
            out.write(f"(inline image{': ' + alt if alt else ''}, not imported)")
            return
        out.write(f"![{alt}]({src})")

    def _encrypted(self, node: Node, out: _Out) -> None:
        # ENML DTD: en-crypt hint/cipher/length; the ciphertext is the
        # element's text. Nothing here can decrypt it; keep it verbatim.
        hint = " ".join(node.attrs.get("hint", "").split())
        cipher = "".join(child for child in node.children if isinstance(child, str)).strip()
        out.blank_line()
        out.write(f"Encrypted Evernote content{f' (hint: {hint})' if hint else ''}, not decrypted:")
        out.blank_line()
        out.write(_fence(cipher))
        out.blank_line()

    def _code_block(self, node: Node, out: _Out) -> None:
        code = _code_text(node).strip("\n")
        out.blank_line()
        out.write(_fence(code))
        out.blank_line()

    # -- lists and tables ------------------------------------------------

    def _list(self, node: Node) -> str:
        """A list as Markdown lines, without indentation of its own.

        Evernote nests a sub-list as a sibling of the items
        (``<ul><li>a</li><ul><li>b</li></ul></ul>``, yarle
        test-checklist.enex); such a list is indented under the item before
        it. A checklist is ``<ul style="--en-todo:true;">`` with
        ``<li style="--en-checked:true|false;">``.
        """
        ordered = node.tag == "ol"
        checklist = "--en-todo:true" in node.attrs.get("style", "").replace(" ", "")
        try:
            number = int(node.attrs.get("start", "1"))
        except ValueError:
            number = 1
        lines: list[str] = []
        indent = 2
        for child in node.children:
            if isinstance(child, str):
                if child.strip():
                    lines.append(escape_text(" ".join(child.split()), line_start=True))
                continue
            if child.tag in ("ul", "ol"):
                nested = self._list(child)
                lines.extend(f"{' ' * indent}{line}" if line else "" for line in nested.split("\n"))
                continue
            if child.tag != "li":
                text = _tidy(self._inline(Node("div", {}, [child])))
                if text:
                    lines.extend(f"{' ' * indent}{line}" for line in text.split("\n"))
                continue
            marker = f"{number}. " if ordered else "- "
            number += 1
            indent = len(marker)
            item_style = child.attrs.get("style", "").replace(" ", "")
            if "--en-checked:true" in item_style:
                marker += "[x] "
            elif "--en-checked:false" in item_style or checklist:
                marker += "[ ] "
            content = _tidy(self._inline(child, in_li=True))
            first, *rest = content.split("\n") if content else [""]
            lines.append(f"{marker}{first}".rstrip())
            lines.extend(f"{' ' * indent}{line}" if line else "" for line in rest)
        return "\n".join(lines)

    def _table(self, node: Node) -> str:
        rows: list[list[str]] = []
        for row in _descendants(node, "tr", stop={"table"}):
            cells = [
                _cell(self._inline(cell))
                for cell in row.children
                if isinstance(cell, Node) and cell.tag in ("td", "th")
            ]
            if cells:
                rows.append(cells)
        if not rows:
            return ""
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        lines = [_row(rows[0]), _row(["---"] * width)]
        lines.extend(_row(row) for row in rows[1:])
        return "\n".join(lines)


def _descendants(node: Node, tag: str, *, stop: set[str]) -> list[Node]:
    """Every ``tag`` below ``node``, not looking into nested ``stop`` elements."""
    found: list[Node] = []
    for child in node.children:
        if not isinstance(child, Node):
            continue
        if child.tag == tag:
            found.append(child)
        elif child.tag not in stop:
            found.extend(_descendants(child, tag, stop=stop))
    return found


def _code_text(node: Node) -> str:
    """The verbatim text of a code block: one line per ``div``/``p``, ``br``
    as a line break, whitespace kept, formatting dropped."""
    parts: list[str] = []

    def walk(current: Node) -> None:
        for child in current.children:
            if isinstance(child, str):
                if child.strip() or "\n" not in child:
                    parts.append(child.replace(" ", " "))
                continue
            if child.tag == "br":
                parts.append("\n")
            elif child.tag in ("div", "p", "li"):
                if parts and not parts[-1].endswith("\n"):
                    parts.append("\n")
                walk(child)
                if parts and not parts[-1].endswith("\n"):
                    parts.append("\n")
            elif child.tag not in _SKIP:
                walk(child)

    walk(node)
    return "".join(parts)


def _fence(code: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{code}\n{fence}"


def escape_text(text: str, *, line_start: bool) -> str:
    """Note text as Markdown that shows exactly that text (see the module
    doc); ``line_start``: the text starts a line, where block syntax counts."""
    escaped = _INLINE_SYNTAX_RE.sub(lambda match: "\\" + match.group(0), text)
    if line_start:
        escaped = _LINE_START_SYNTAX_RE.sub(_escape_line_start, escaped)
    return escaped


def _escape_line_start(match: re.Match[str]) -> str:
    syntax = match.group(0)
    if syntax[0].isdigit():
        # "1. " / "1) " is an ordered item: escape its delimiter.
        return syntax + "\\"
    return "\\" + syntax


def _spaced(inner: str, rendered: str) -> str:
    """``rendered`` with the space ``inner`` starts or ends with kept outside
    it: ``see<a> link</a>`` is ``see [link](…)``, not ``see[link](…)``."""
    lead = " " if inner[:1].isspace() else ""
    trail = " " if inner[-1:].isspace() and inner.strip() else ""
    return f"{lead}{rendered}{trail}"


def _code_span(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        return ""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    ticks = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def _wrap(text: str, marker: str) -> str:
    """``marker`` around each non-empty line of ``text``, spaces kept outside."""
    lines = []
    for line in text.split("\n"):
        core = line.strip()
        if not core:
            lines.append(line)
            continue
        lead = line[: len(line) - len(line.lstrip())]
        trail = line[len(line.rstrip()) :]
        lines.append(f"{lead}{marker}{core}{marker}{trail}")
    return "\n".join(lines)


def _cell(text: str) -> str:
    lines = [line.strip() for line in _tidy(text).split("\n") if line.strip()]
    return "<br>".join(lines).replace("|", "\\|")


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _tidy(text: str) -> str:
    """Trailing spaces off, at most one blank line in a row outside code
    fences (inside them every line is kept), no blank lines at either end."""
    out: list[str] = []
    fence: str | None = None
    blank = 0
    for line in text.split("\n"):
        marker = _FENCE_RE.match(line)
        if fence is not None:
            out.append(line.rstrip())
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
            blank = 0
            continue
        if marker:
            fence = marker.group(1)
        if not line.strip():
            blank += 1
            if blank == 1:
                out.append("")
            continue
        blank = 0
        out.append(line.rstrip())
    return "\n".join(out).strip("\n")


def enml_to_markdown(content: str, hooks: Hooks) -> str:
    """Convert one note's ENML ``content`` to Markdown."""
    return _tidy(_Renderer(hooks).render(parse_enml(content)))


__all__ = ["MAX_DEPTH", "Hooks", "Node", "enml_to_markdown", "escape_text", "parse_enml"]
