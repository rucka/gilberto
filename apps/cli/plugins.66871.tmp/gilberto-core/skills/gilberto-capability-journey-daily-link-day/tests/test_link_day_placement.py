import datetime
import re

from ld_helpers import entity

D = "2026-03-05"
NOTE = f"journey/2026/03/{D}.md"
S, E = "<!-- gilberto:day-links -->", "<!-- /gilberto:day-links -->"
FM = '---\ntype: "journey-day"\ntopics: []\ncreated: "2026-03-05"\nupdated: "2026-03-05"\n---\n'


def _run(linkday, dvault, body, eol="\n"):
    note = dvault / NOTE
    note.parent.mkdir(parents=True)
    note.write_bytes((FM + body).replace("\n", eol).encode())
    entity(dvault, "projects/a/a.md")
    code, out, _ = linkday(f"--date={D}")
    assert code == 0 and out["status"] == "ok"
    new = note.read_bytes().decode()
    today = datetime.date.today().isoformat()
    return new.replace(f'updated: "{today}"', 'updated: "2026-03-05"', 1)


def test_links_not_last_section_block_inside_links(linkday, dvault):
    new = _run(linkday, dvault, "\n## Briefing\n\n## Links\n\n## Summary\n\nmy summary\n")
    head, tail = new.split("## Summary\n", 1)
    assert tail == "\nmy summary\n"
    assert "## Links\n" in head and head.index("## Links") < head.index(S) < head.index(E)
    assert "- [[projects/a/a|a]]" in head and head.startswith(FM + "\n## Briefing\n\n## Links\n")
    assert new.count(S) == 1 and new.count(E) == 1


def test_links_with_content_before_next_heading(linkday, dvault):
    new = _run(linkday, dvault, "\n## Links\n\nmy link note\n\n## Summary\n\ns\n")
    head, tail = new.split("## Summary\n", 1)
    assert tail == "\ns\n"
    assert head.startswith(FM + "\n## Links\n\nmy link note\n")
    assert head.index("my link note") < head.index(S) < head.index(E)


def test_no_links_heading_appends_heading_then_block(linkday, dvault):
    body = "\n## Briefing\n\n## Summary\n\nmy summary\n"
    new = _run(linkday, dvault, body)
    assert new.startswith(FM + body)
    rest = new[len(FM + body):]
    assert rest.count("## Links") == 1 and rest.index("## Links") < rest.index(S) < rest.index(E)
    assert "## Links" not in new[: len(FM + body)]


def test_control_links_last_section_block_at_end(linkday, dvault):
    body = "\n## Briefing\n\n## Links\n"
    new = _run(linkday, dvault, body)
    assert new.startswith(FM + body) and new.index("## Links") < new.index(S) < new.index(E)
    assert new.count("## Links") == 1


def test_crlf_links_not_last_section(linkday, dvault):
    crlf = "\r\n"
    new = _run(linkday, dvault, "\n## Briefing\n\n## Links\n\n## Summary\n\nmy summary\n", crlf)
    assert not re.search(r"(?<!\r)\n", new)
    head, tail = new.split("## Summary\r\n", 1)
    assert tail == "\r\nmy summary\r\n"
    assert head.startswith((FM + "\n## Briefing\n\n## Links\n").replace("\n", crlf))
    assert head.index("## Links") < head.index(S) < head.index(E)
    assert "- [[projects/a/a|a]]" in head and new.count(S) == 1


def test_crlf_no_links_heading(linkday, dvault):
    crlf = "\r\n"
    body = "\n## Briefing\n\n## Summary\n\nmy summary\n"
    new = _run(linkday, dvault, body, crlf)
    assert not re.search(r"(?<!\r)\n", new)
    pre = (FM + body).replace("\n", crlf)
    assert new.startswith(pre)
    rest = new[len(pre):]
    assert rest.count("## Links") == 1 and rest.index("## Links") < rest.index(S) < rest.index(E)
    assert "- [[projects/a/a|a]]" in rest
