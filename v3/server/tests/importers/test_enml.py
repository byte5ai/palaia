"""ENML to Markdown (``importers/enml.py``), the converter the Evernote source uses.

Each case is a shape Evernote writes (sources in the module's docstring and
in ``fixtures/import-evernote/README.md``) and the Markdown it must become.
"""

from __future__ import annotations

import pytest

from palaia_hub.importers.enml import MAX_DEPTH, Hooks, enml_to_markdown

HEAD = (
    '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
    '<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">'
)


def _hooks(
    *,
    links: dict[str, str] | None = None,
    groups: dict[str, str] | None = None,
) -> Hooks:
    return Hooks(
        media=lambda attrs: f"(media {attrs.get('hash', '?')})",
        note_link=lambda text, _href: (links or {}).get(text),
        task_group=lambda group: (groups or {}).get(group, ""),
    )


def _md(body: str, hooks: Hooks | None = None) -> str:
    return enml_to_markdown(f"{HEAD}<en-note>{body}</en-note>", hooks or _hooks())


def test_divs_are_lines_and_inline_styles_become_markdown() -> None:
    body = (
        "<div>Plain <b>bold</b> <i>italic</i> <s>gone</s> <u>under</u></div>"
        '<div><span style="font-weight: bold;">styled bold</span>'
        ' <span style="text-decoration: line-through;">struck</span></div>'
        "<div><br/></div><div>after a blank line</div>"
    )
    assert _md(body) == (
        "Plain **bold** *italic* ~~gone~~ under\n**styled bold** ~~struck~~\n\nafter a blank line"
    )


def test_headings_paragraphs_and_rules() -> None:
    assert _md("<h1>Title</h1><p>One</p><hr/><h3>Sub</h3><div>text</div>") == (
        "# Title\n\nOne\n\n---\n\n### Sub\n\ntext"
    )


def test_checklists_and_todos() -> None:
    # Evernote 10 checklist (Joplin checklist.enex) and legacy en-todo.
    body = (
        '<ul style="--en-todo:true;">'
        '<li style="--en-checked:true;"><div>Done</div></li>'
        '<li style="--en-checked:false;"><div>Open</div></li>'
        # An item without a state in a checklist is an open one.
        "<li><div>No state</div></li></ul>"
        '<div><en-todo checked="true"/>Old style</div>'
        '<ul><li><div><en-todo checked="false"/>In a list</div></li></ul>'
    )
    assert _md(body) == (
        "- [x] Done\n- [ ] Open\n- [ ] No state\n\n- [x] Old style\n\n- [ ] In a list"
    )


def test_nested_lists_indent_under_their_item_without_a_blank_line() -> None:
    body = (
        "<ul><li><div>a</div><ol><li><div>one</div></li><li><div>two</div></li></ol></li>"
        "<li><div>b</div></li>"
        # Evernote also nests a list as a sibling of the items (yarle).
        "<ul><li><div>under b</div></li></ul></ul>"
    )
    assert _md(body) == "- a\n  1. one\n  2. two\n- b\n  - under b"


def test_ordered_list_keeps_its_start_number() -> None:
    assert _md('<ol start="3"><li>c</li><li>d</li></ol>') == "3. c\n4. d"


def test_table_escapes_pipes_and_line_breaks() -> None:
    body = (
        "<table><tr><th>Key</th><th>Value</th></tr>"
        "<tr><td>a|b</td><td>line<br/>two</td></tr><tr><td>short</td></tr></table>"
    )
    assert _md(body) == ("| Key | Value |\n| --- | --- |\n| a\\|b | line<br>two |\n| short |  |")


@pytest.mark.parametrize("style", ["--en-codeblock:true;", "-en-codeblock:true;"])
def test_code_blocks_of_evernote_7_and_10(style: str) -> None:
    body = f'<div style="box-sizing: border-box; {style}"><div>a = 1</div><div>  b()</div></div>'
    assert _md(body) == "```\na = 1\n  b()\n```"


def test_code_fence_outgrows_backticks_inside_the_code() -> None:
    body = '<div style="--en-codeblock:true;"><div>```</div><div>x</div></div>'
    assert _md(body) == "````\n```\nx\n````"


def test_inline_code_keeps_its_text() -> None:
    assert _md("<div>run <code>make *all*</code> now</div>") == "run `make *all*` now"


@pytest.mark.parametrize(
    "style",
    [
        "-evernote-highlight:true; background-color:#FFFFB0;",  # Evernote 7
        "--en-highlight:yellow;background-color: rgb(255, 239, 158);",  # Evernote 10
    ],
)
def test_highlights_of_evernote_7_and_10(style: str) -> None:
    assert _md(f'<div>an <span style="{style}">important</span> word</div>') == (
        "an ==important== word"
    )


def test_encrypted_block_is_kept_verbatim_with_its_hint() -> None:
    body = '<en-crypt hint="usual" cipher="AES" length="128">RU5DMCR2SQ/8U0q</en-crypt>'
    assert _md(body) == (
        "Encrypted Evernote content (hint: usual), not decrypted:\n\n```\nRU5DMCR2SQ/8U0q\n```"
    )


def test_media_and_inline_images_go_through_the_hook_or_are_named() -> None:
    body = (
        '<div><en-media hash="abc" type="image/png"/></div>'
        '<div><img src="data:image/png;base64,AAAA" alt="logo"/></div>'
        '<div><img src="https://example.org/a.png" alt="web"/></div>'
    )
    assert _md(body) == (
        "(media abc)\n(inline image: logo, not imported)\n![web](https://example.org/a.png)"
    )


def test_note_links_resolve_through_the_hook_or_stay_links() -> None:
    hooks = _hooks(links={"Known": "[[imported/evernote/known-abc|Known]]"})
    body = (
        '<div><a href="evernote:///view/1/s1/x/x/">Known</a>, '
        '<a href="evernote:///view/1/s1/y/y/">Unknown</a>, '
        '<a href="https://example.org/">web</a></div>'
    )
    assert _md(body, hooks) == (
        "[[imported/evernote/known-abc|Known]], [Unknown](evernote:///view/1/s1/y/y/), "
        "[web](https://example.org/)"
    )


def test_task_group_placeholder_becomes_its_tasks() -> None:
    hooks = _hooks(groups={"g-1": "- [ ] first\n- [x] second"})
    body = (
        "<div>Before</div>"
        '<div style="--en-task-group:true; --en-id:g-1;color:#868686">'
        "<div>Content not supported</div></div><div>After</div>"
    )
    assert _md(body, hooks) == "Before\n\n- [ ] first\n- [x] second\n\nAfter"


def test_html_entities_and_whitespace() -> None:
    # The ENML DTD pulls in the XHTML entity sets; a strict XML parser
    # without the DTD would reject &nbsp; — the HTML table covers them. A
    # non-breaking space (Evernote's way to keep spaces) becomes a plain one.
    assert _md("<div>caf&eacute;&nbsp;&amp;&#160;tea   time</div>") == "café & tea time"


def test_text_that_reads_as_markup_stays_text() -> None:
    # The note shows these characters as typed; unescaped, Markdown would
    # render a tag, an entity, emphasis, a link, a list or a heading.
    body = (
        "<div>&lt;em&gt;wörtlich&lt;/em&gt;, &amp;amp;, 5 * 3, a &lt; b</div>"
        "<div>- not a list, # not a heading</div>"
        "<div>[[no link]] snake_case __init__ C:\\Users \\*</div>"
        "<div>1. not numbered</div>"
        "<ul><li>- inside an item</li></ul>"
    )
    assert _md(body) == (
        "\\<em>wörtlich\\</em>, \\&amp;, 5 \\* 3, a < b\n"
        "\\- not a list, # not a heading\n"
        "\\[\\[no link\\]\\] snake_case \\_\\_init\\_\\_ C:\\Users \\\\\\*\n"
        "1\\. not numbered\n"
        "\n"
        "- \\- inside an item"
    )


def test_escaping_leaves_code_and_note_link_titles_alone() -> None:
    hooks = _hooks(links={"Q&A *notes*": "[[imported/evernote/qa-abc|Q&A *notes*]]"})
    body = (
        "<div><code>a_b *c* &lt;d&gt;</code></div>"
        '<div><a href="evernote:///view/1/s1/q/q/">Q&amp;A *notes*</a></div>'
        '<div><a href="https://example.org/_x">https://example.org/_x</a></div>'
    )
    assert _md(body, hooks) == (
        "`a_b *c* <d>`\n[[imported/evernote/qa-abc|Q&A *notes*]]\n<https://example.org/_x>"
    )


def test_a_space_inside_an_inline_element_after_text_is_kept() -> None:
    body = (
        "<div><span>Hello</span><span> world</span></div>"
        '<div>see<a href="https://example.org/"> link</a>, then<b> bold </b>text</div>'
        "<div>run<code> make</code></div>"
        "<div><span> At the start</span></div>"
    )
    assert _md(body) == (
        "Hello world\nsee [link](https://example.org/), then **bold** text\nrun `make`\n"
        "At the start"
    )


def test_hostile_nesting_neither_recurses_nor_loses_text() -> None:
    depth = MAX_DEPTH * 5
    body = "<div>" * depth + "deep text" + "</div>" * depth
    assert _md(body) == "deep text"
