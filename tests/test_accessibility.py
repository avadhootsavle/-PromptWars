import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MarkupAudit(HTMLParser):
    VOID = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self):
        super().__init__()
        self.stack = []
        self.controls = []
        self.labels_for = set()
        self.ids = []
        self.mains = []
        self.navs = []
        self.dialogs = []
        self.tables = []
        self.headers = []

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "label":
            if attrs.get("for"):
                self.labels_for.add(attrs["for"])
            self.stack.append(tag)
        if tag in {"input", "select", "textarea"}:
            self.controls.append(
                {
                    "id": attrs.get("id"),
                    "labelled": bool(
                        attrs.get("aria-label")
                        or attrs.get("aria-labelledby")
                        or "label" in self.stack
                    ),
                    "hidden": "hidden" in attrs or attrs.get("type") == "hidden",
                }
            )
        if tag == "main":
            self.mains.append(attrs)
        if tag == "nav":
            self.navs.append(attrs)
        if tag == "dialog":
            self.dialogs.append(attrs)
        if tag == "table":
            self.tables.append({"caption": False, "headers": []})
        elif tag == "caption" and self.tables:
            self.tables[-1]["caption"] = True
        elif tag == "th" and self.tables:
            self.tables[-1]["headers"].append(attrs.get("scope"))
        if tag not in self.VOID and tag != "label":
            self.stack.append(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index] == tag:
                del self.stack[index:]
                break


def contrast_ratio(foreground, background):
    def luminance(color):
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


class AccessibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "dist" / "index.html").read_text()
        cls.css = (ROOT / "dist" / "style.css").read_text()
        cls.js = (ROOT / "dist" / "app.js").read_text()
        cls.compact_js = re.sub(r"\s+", "", cls.js).replace('"', "'")
        cls.audit = MarkupAudit()
        cls.audit.feed(cls.html)

    def test_login_and_workspace_have_skip_targets(self):
        self.assertEqual(
            [main.get("id") for main in self.audit.mains], ["auth", "app-main"]
        )
        self.assertIn('href="#auth"', self.html)
        self.assertIn("$('#skip-link').href='#app-main'", self.compact_js)
        self.assertIn('tabindex="-1"', self.html)
        self.assertIn(
            "body:not(.signed-in)>aside,body:not(.signed-in)>main#app-main{display:none}",
            self.css,
        )

    def test_navigation_and_dialogs_have_accessible_names(self):
        self.assertTrue(self.audit.navs)
        self.assertTrue(
            all(
                nav.get("aria-label") or nav.get("aria-labelledby")
                for nav in self.audit.navs
            )
        )
        ids = set(self.audit.ids)
        self.assertTrue(
            all(
                dialog.get("aria-label") or dialog.get("aria-labelledby") in ids
                for dialog in self.audit.dialogs
            )
        )
        self.assertIn('aria-current="page"', self.html)
        self.assertIn("b.setAttribute('aria-current','page')", self.compact_js)

    def test_visible_form_controls_have_labels(self):
        missing = [
            control
            for control in self.audit.controls
            if not control["hidden"]
            and not control["labelled"]
            and control["id"] not in self.audit.labels_for
        ]
        self.assertEqual(missing, [])

    def test_tables_have_captions_and_column_scopes(self):
        self.assertGreaterEqual(len(self.audit.tables), 5)
        for table in self.audit.tables:
            self.assertTrue(table["caption"])
            self.assertTrue(table["headers"])
            self.assertTrue(all(scope == "col" for scope in table["headers"]))
        self.assertIn("Daily cash activity details.", self.js)

    def test_focus_contrast_and_reduced_motion_are_defined(self):
        self.assertRegex(self.css, r":focus-visible\s*\{[^}]*outline:3px solid")
        self.assertIn("prefers-reduced-motion:reduce", self.css)
        tokens = dict(
            re.findall(r"--(ink|surface|muted|accent):\s*(#[0-9a-fA-F]{6})", self.css)
        )
        self.assertGreaterEqual(contrast_ratio(tokens["ink"], tokens["surface"]), 4.5)
        self.assertGreaterEqual(contrast_ratio(tokens["muted"], tokens["surface"]), 4.5)
        self.assertGreaterEqual(
            contrast_ratio(tokens["accent"], tokens["surface"]), 4.5
        )


if __name__ == "__main__":
    unittest.main()
