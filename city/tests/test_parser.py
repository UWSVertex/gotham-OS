from django.test import SimpleTestCase

from city.models import MemoryLink, MemoryNode
from city.parser import parse_document, parse_markdown, parse_python


class MarkdownParserTests(SimpleTestCase):
    def test_frontmatter_title_and_tags(self):
        text = "---\ntitle: Oracle Core\ntags: [ai, memory]\n---\nBody #inline\n"
        doc = parse_markdown(text)
        self.assertEqual(doc.title, "Oracle Core")
        self.assertEqual(doc.frontmatter["title"], "Oracle Core")
        self.assertEqual(doc.tags, ["ai", "memory", "inline"])

    def test_invalid_frontmatter_is_ignored(self):
        doc = parse_markdown("---\n: : bad: [\n---\nhello")
        self.assertEqual(doc.frontmatter, {})

    def test_wikilinks_with_alias_and_heading(self):
        doc = parse_markdown("See [[Alfred]], [[Notes/Nightwing|the bat]] and [[Oracle#Plan]].")
        targets = [(link.target, link.label) for link in doc.links]
        self.assertEqual(
            targets,
            [("Alfred", ""), ("Notes/Nightwing", "the bat"), ("Oracle", "")],
        )
        self.assertTrue(all(link.kind == MemoryLink.Kind.WIKILINK for link in doc.links))

    def test_embed_counts_as_link(self):
        doc = parse_markdown("![[diagram]]")
        self.assertEqual([link.target for link in doc.links], ["diagram"])

    def test_code_blocks_are_ignored(self):
        text = "Real [[Keep]]\n```\n[[Hidden]] #notatag\n```\n"
        doc = parse_markdown(text)
        self.assertEqual([link.target for link in doc.links], ["Keep"])
        self.assertNotIn("notatag", doc.tags)

    def test_inline_code_is_ignored(self):
        doc = parse_markdown("Each `[[link]]` is a bridge, see [[Home]]. Use `#not-a-tag` here.")
        self.assertEqual([link.target for link in doc.links], ["Home"])
        self.assertNotIn("not-a-tag", doc.tags)

    def test_headings_are_not_tags(self):
        doc = parse_markdown("# Title\n## Section\n#real/tag")
        self.assertEqual(doc.tags, ["real/tag"])

    def test_tags_can_be_a_comma_string(self):
        doc = parse_markdown("---\ntags: alpha, beta\n---\n")
        self.assertEqual(doc.tags, ["alpha", "beta"])


class PythonParserTests(SimpleTestCase):
    def test_imports(self):
        text = "import os\nfrom city.models import MemoryNode\n  import json\n"
        doc = parse_python(text)
        self.assertEqual(
            [(link.target, link.kind) for link in doc.links],
            [
                ("os", MemoryLink.Kind.IMPORT),
                ("city.models", MemoryLink.Kind.IMPORT),
                ("json", MemoryLink.Kind.IMPORT),
            ],
        )


class DispatchTests(SimpleTestCase):
    def test_json_produces_no_links(self):
        doc = parse_document('{"a": "[[x]]"}', MemoryNode.Kind.JSON)
        self.assertEqual(doc.links, [])
