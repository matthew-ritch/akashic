"""Tests for akashic.report.renderer — HTML/CLI rendering and citation handling."""

from __future__ import annotations

from io import StringIO

import pytest
from rich.console import Console

from akashic.models import (
    CogWalkthroughStep,
    FeaturePriority,
    ImplicitSpec,
    Journey,
    Onboarding,
    ScanMeta,
    Source,
    TargetUser,
    ValueHierarchy,
    Workflows,
)
from akashic.report.renderer import (
    _build_thumb_map,
    _cite,
    _html_escape,
    _html_field,
    _html_flags,
    render_cli_output,
    render_html_report,
)


def capture_cli(result: dict) -> str:
    """Run render_cli_output and capture output as a plain string."""
    buf = StringIO()
    console = Console(file=buf, no_color=True, highlight=False, width=200)
    render_cli_output(result, console)
    return buf.getvalue()


# ── _html_escape ─────────────────────────────────────────────────────────


class TestHtmlEscape:
    def test_ampersand(self):
        assert _html_escape("Tom & Jerry") == "Tom &amp; Jerry"

    def test_less_than(self):
        assert _html_escape("<script>") == "&lt;script&gt;"

    def test_greater_than(self):
        assert _html_escape(">") == "&gt;"

    def test_double_quote(self):
        assert _html_escape('"hello"') == "&quot;hello&quot;"

    def test_clean_string_unchanged(self):
        assert _html_escape("Hello, world!") == "Hello, world!"

    def test_multiple_special_chars(self):
        result = _html_escape('<a href="x&y">link</a>')
        assert "&lt;" in result
        assert "&amp;" in result
        assert "&quot;" in result


# ── _html_field ──────────────────────────────────────────────────────────


class TestHtmlField:
    def test_with_label(self):
        html = _html_field("JTBD", "Minimize time to find docs")
        assert "field-label" in html
        assert "JTBD" in html
        assert "Minimize time to find docs" in html

    def test_without_label(self):
        html = _html_field("", "some value")
        assert "field-label" not in html
        assert "some value" in html

    def test_with_note(self):
        html = _html_field("Field", "value", note="extra context")
        assert "field-note" in html
        assert "extra context" in html

    def test_html_characters_in_value_not_escaped(self):
        # _html_field expects pre-escaped value
        html = _html_field("Label", "<b>bold</b>")
        assert "<b>bold</b>" in html

    def test_label_is_escaped(self):
        html = _html_field("A & B", "value")
        assert "&amp;" in html


# ── _html_flags ──────────────────────────────────────────────────────────


class TestHtmlFlags:
    def test_empty_flags_returns_empty(self):
        assert _html_flags([]) == ""

    def test_single_flag(self):
        html = _html_flags(["⚠ Something is broken"])
        assert "flag" in html
        assert "Something is broken" in html
        assert "⚠" in html

    def test_strips_leading_warning_symbol(self):
        html = _html_flags(["⚠ my flag"])
        # The raw "⚠" prefix from the string should be stripped before re-adding
        assert html.count("⚠") == 1  # only the re-added one

    def test_multiple_flags(self):
        html = _html_flags(["⚠ Flag A", "⚠ Flag B"])
        assert "Flag A" in html
        assert "Flag B" in html

    def test_flags_wrapped_in_flags_div(self):
        html = _html_flags(["⚠ test"])
        assert 'class="flags"' in html

    def test_html_special_chars_in_flag_escaped(self):
        html = _html_flags(["⚠ <script>alert(1)</script>"])
        assert "&lt;script&gt;" in html


# ── _build_thumb_map ──────────────────────────────────────────────────────


class TestBuildThumbMap:
    def test_basic_mapping(self):
        sources = [
            Source(detail="First", url="https://example.com", screenshot=1),
            Source(detail="Second", url="https://example.com"),
            Source(detail="Third", url="https://example.com", screenshot=2),
        ]
        paths = ["/scans/screenshots/01_home.png", "/scans/screenshots/02_about.png"]
        result = _build_thumb_map(sources, paths)
        assert result[1] == "screenshots/01_home.png"
        assert result[3] == "screenshots/02_about.png"
        assert 2 not in result  # source 2 has no screenshot

    def test_empty_sources(self):
        assert _build_thumb_map([], ["/path/to/img.png"]) == {}

    def test_empty_paths(self):
        sources = [Source(detail="test", url="", screenshot=1)]
        assert _build_thumb_map(sources, []) == {}

    def test_screenshot_number_out_of_range(self):
        sources = [Source(detail="test", url="", screenshot=5)]
        paths = ["/img1.png", "/img2.png"]  # only 2 paths
        result = _build_thumb_map(sources, paths)
        assert result == {}

    def test_each_screenshot_number_used_once(self):
        """Two sources referencing the same screenshot — first one wins."""
        sources = [
            Source(detail="First", url="", screenshot=1),
            Source(detail="Second", url="", screenshot=1),  # same screenshot
        ]
        paths = ["/scans/screenshots/01.png"]
        result = _build_thumb_map(sources, paths)
        # Screenshot 1 is used by citation 1 (first source)
        assert 1 in result
        # Citation 2 should NOT get a thumbnail since screenshot 1 is already used
        assert 2 not in result

    def test_uses_filename_only(self):
        sources = [Source(detail="test", url="", screenshot=1)]
        paths = ["/some/deep/path/to/screenshot_01.png"]
        result = _build_thumb_map(sources, paths)
        assert result[1] == "screenshots/screenshot_01.png"


# ── _cite ─────────────────────────────────────────────────────────────────


class TestCite:
    def test_no_citation_markers_unchanged(self):
        result = _cite("Hello, world!")
        assert result == "Hello, world!"

    def test_citation_without_sources(self):
        result = _cite("Some text [1] and [2]")
        assert '<sup class="cite">' in result
        # Raw markers are replaced — now wrapped in <sup> anchor links
        assert 'href="#src-1"' in result
        assert 'href="#src-2"' in result

    def test_citation_with_sources(self):
        sources = [Source(detail="Homepage hero text", url="https://example.com")]
        result = _cite("Some text [1]", sources=sources)
        assert "Homepage hero text" in result
        assert 'href="https://example.com"' in result
        assert 'target="_blank"' in result

    def test_citation_with_anchor_fallback(self):
        result = _cite("Text [2]", sources=[Source(detail="only one source", url="")])
        # [2] is out of range, falls back to #src-2
        assert 'href="#src-2"' in result

    def test_citation_with_thumbnail(self):
        sources = [Source(detail="Screenshot evidence", url="", screenshot=1)]
        thumb_citations = {1: "screenshots/01.png"}
        result = _cite("See [1]", sources=sources, thumb_citations=thumb_citations)
        assert "data-thumb=" in result
        assert "screenshots/01.png" in result
        assert "▣" in result  # thumbnail icon

    def test_citation_without_url_uses_anchor(self):
        sources = [Source(detail="No URL", url="")]
        result = _cite("Text [1]", sources=sources)
        assert 'href="#src-1"' in result
        assert "target" not in result  # no external link

    def test_multiple_citations(self):
        sources = [
            Source(detail="First", url="https://a.com"),
            Source(detail="Second", url="https://b.com"),
        ]
        result = _cite("Fact A [1] and fact B [2]", sources=sources)
        assert "First" in result
        assert "Second" in result

    def test_citation_escapes_special_chars_in_detail(self):
        sources = [Source(detail='Say "hello" & more', url="https://example.com")]
        result = _cite("Text [1]", sources=sources)
        # Detail appears in data-detail attribute — must be escaped
        assert '"hello"' not in result.split("data-detail")[1].split(">")[0]

    def test_repeated_same_citation_number(self):
        sources = [Source(detail="Cited twice", url="https://example.com")]
        result = _cite("First [1] and second [1]", sources=sources)
        # Both should be replaced
        assert result.count('<sup class="cite">') == 2


# ── render_html_report ─────────────────────────────────────────────────────


class TestRenderHtmlReport:
    def test_returns_html_string(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert isinstance(html, str)
        assert "<!DOCTYPE html>" in html

    def test_contains_target_host(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "example.com" in html

    def test_contains_jtbd(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Minimize the time it takes to find documentation" in html

    def test_contains_persona(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert minimal_meta.persona in html

    def test_contains_timestamp(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert minimal_meta.timestamp in html

    def test_contains_step_count(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert str(minimal_meta.total_steps) in html

    def test_sources_section_present(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Sources" in html
        assert "Find answers instantly" in html

    def test_no_sources_section_when_empty(self, minimal_meta):
        spec = ImplicitSpec()
        html = render_html_report(spec, minimal_meta)
        # No sources section should be generated
        assert '<p class="title">Sources</p>' not in html

    def test_feature_stack_table(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Feature Stack" in html
        assert "Search" in html
        assert "must-have" in html

    def test_color_semantics_swatch(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert 'class="swatch"' in html
        assert "background:blue" in html

    def test_journey_rendered(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Find docs" in html
        assert "Found answer" in html

    def test_cognitive_walkthrough_rendered(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Cognitive Walkthrough" in html
        assert "Search" in html

    def test_friction_map_table(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Friction Map" in html
        assert "guided-only" in html

    def test_onboarding_time_to_value_clicks(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "2 clicks" in html

    def test_flags_rendered(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "unclear brand" in html

    def test_citations_converted_to_superscripts(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        # [1] citation markers should be replaced with superscript HTML
        assert '<sup class="cite">' in html

    def test_screenshot_thumbnail_in_citation(self, minimal_meta):
        spec = ImplicitSpec()
        spec.product_identity.jtbd = "Minimize time [1]"
        spec.sources = [
            Source(detail="Hero text", url="https://example.com", screenshot=1)
        ]
        paths = ["/scans/screenshots/01_home.png"]
        html = render_html_report(spec, minimal_meta, screenshot_paths=paths)
        assert "data-thumb=" in html
        assert "screenshots/01_home.png" in html

    def test_citations_become_superscript_links(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        # Citation markers should be wrapped in superscript anchor elements
        assert '<sup class="cite">' in html
        # All [N] occurrences in the HTML should be inside <sup class="cite"> wrappers.
        import re
        for m in re.finditer(r'\[(\d+)\]', html):
            start = m.start()
            # Use a wider window to accommodate long anchor attributes
            before = html[max(0, start - 500):start]
            assert 'class="cite"' in before, (
                f"Found bare citation marker '[{m.group(1)}]' at position {start}"
            )

    def test_xss_in_spec_fields_escaped(self, minimal_meta):
        spec = ImplicitSpec()
        spec.product_identity.jtbd = '<script>alert("xss")</script>'
        html = render_html_report(spec, minimal_meta)
        # The user-supplied script tag should be escaped (not executed)
        assert 'alert("xss")' not in html
        assert '&lt;script&gt;alert' in html

    def test_xss_in_meta_url_escaped(self, minimal_meta):
        minimal_meta.target_url = "https://example.com/<injected>"
        spec = ImplicitSpec()
        html = render_html_report(spec, minimal_meta)
        assert "<injected>" not in html
        assert "&lt;injected&gt;" in html

    def test_per_page_table(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Per-Page" in html
        assert "Home" in html
        assert "Search bar" in html

    def test_terms_rendered(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "API" in html
        assert "SDK" in html

    def test_emotional_register_rendered(self, minimal_spec, minimal_meta):
        html = render_html_report(minimal_spec, minimal_meta)
        assert "Confident" in html
        assert "fast, well-organized library" in html

    def test_cog_walkthrough_reason_shown(self, minimal_meta):
        from akashic.models import CogWalkthroughStep, Workflows

        spec = ImplicitSpec()
        spec.workflows = Workflows(
            cog_walkthrough=[
                CogWalkthroughStep(
                    step="Submit form",
                    will_try="Friction",
                    will_notice="Pass",
                    will_connect="Pass",
                    will_see_progress="Pass",
                    reason="CTA is not visible on mobile",
                )
            ]
        )
        html = render_html_report(spec, minimal_meta)
        assert "CTA is not visible on mobile" in html
        assert 'class="friction"' in html


# ── render_cli_output ─────────────────────────────────────────────────────


class TestRenderCliOutput:
    def test_product_identity_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "PRODUCT IDENTITY" in output
        assert "Minimize the time it takes to find documentation" in output
        assert "A documentation search tool" in output

    def test_anti_goals_shown(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "NOT a CMS" in output

    def test_flags_shown_with_warning(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "⚠" in output
        assert "unclear brand" in output

    def test_target_user_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "TARGET USER" in output
        assert "Developer" in output
        assert "Technical" in output

    def test_terminology_shown(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "API" in output
        assert "SDK" in output
        assert "endpoint" in output

    def test_value_hierarchy_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "VALUE HIERARCHY" in output
        assert "Find answers instantly" in output

    def test_feature_stack_shown(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "Search" in output
        assert "Filters" in output

    def test_feature_clicks_singular(self, minimal_meta):
        spec = ImplicitSpec()
        spec.value_hierarchy = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Search", prominence="high", clicks_from_home=1)]
        )
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        assert "1 click" in output
        assert "1 clicks" not in output

    def test_feature_clicks_plural(self, minimal_meta):
        spec = ImplicitSpec()
        spec.value_hierarchy = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Export", prominence="low", clicks_from_home=3)]
        )
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        assert "3 clicks" in output

    def test_feature_clicks_unknown(self, minimal_meta):
        spec = ImplicitSpec()
        spec.value_hierarchy = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Export", prominence="low", clicks_from_home=None)]
        )
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        assert "?" in output

    def test_color_semantics_shown(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "blue = primary action" in output

    def test_workflows_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "WORKFLOWS" in output
        assert "Find docs" in output

    def test_journey_steps_joined_with_arrow(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "Search → Browse → Read" in output

    def test_friction_map_shown(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "Search: zero" in output
        assert "Sign up: guided-only" in output

    def test_onboarding_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "ONBOARDING" in output
        assert "User understands it is a doc search tool" in output

    def test_time_to_value_with_clicks(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "2 clicks" in output

    def test_time_to_value_without_clicks(self, minimal_meta):
        spec = ImplicitSpec()
        spec.onboarding = Onboarding(time_to_value="First search result")
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        assert "First search result" in output
        assert "clicks" not in output

    def test_emotional_register_section(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert "EMOTIONAL REGISTER" in output
        assert "Confident" in output
        assert "fast, well-organized library" in output

    def test_empty_optional_fields_not_shown(self, minimal_meta):
        spec = ImplicitSpec()  # all defaults — empty strings/lists
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        # Should render without crashing; no error in output
        assert "PRODUCT IDENTITY" in output
        assert "TARGET USER" in output

    def test_persona_in_output(self, minimal_spec, minimal_meta):
        output = capture_cli({"spec": minimal_spec, "meta": minimal_meta})
        assert minimal_meta.persona in output

    def test_terminology_truncated_to_5(self, minimal_meta):
        spec = ImplicitSpec()
        spec.target_user = TargetUser(
            terms_recognized=[f"term{i}" for i in range(10)],
            terms_present=[f"present{i}" for i in range(10)],
        )
        output = capture_cli({"spec": spec, "meta": minimal_meta})
        assert "term4" in output
        assert "term5" not in output  # beyond 5
