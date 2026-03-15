"""Tests for akashic.spec.synthesizer — JSON extraction, normalization, and helpers."""

from __future__ import annotations

import json

import pytest

from akashic.spec.synthesizer import (
    _extract_json,
    _format_site_map,
    _merge_duplicate_keys,
    _normalize_spec_data,
)


# ── _extract_json ─────────────────────────────────────────────────────────


class TestExtractJson:
    def test_plain_json(self):
        text = '{"key": "value"}'
        result = _extract_json(text)
        assert result == {"key": "value"}

    def test_json_in_code_fence(self):
        text = '```json\n{"key": "value"}\n```'
        result = _extract_json(text)
        assert result == {"key": "value"}

    def test_json_in_plain_fence(self):
        text = '```\n{"key": "value"}\n```'
        result = _extract_json(text)
        assert result == {"key": "value"}

    def test_json_with_leading_prose(self):
        text = 'Here is the result:\n{"key": "value"}'
        result = _extract_json(text)
        assert result == {"key": "value"}

    def test_json_with_trailing_prose(self):
        text = '{"key": "value"}\nThat was the JSON.'
        result = _extract_json(text)
        assert result == {"key": "value"}

    def test_nested_json(self):
        text = '{"outer": {"inner": [1, 2, 3]}}'
        result = _extract_json(text)
        assert result["outer"]["inner"] == [1, 2, 3]

    def test_empty_string_returns_none(self):
        assert _extract_json("") is None

    def test_no_braces_returns_none(self):
        assert _extract_json("no json here") is None

    def test_unclosed_brace_returns_none(self):
        assert _extract_json('{"key": "value"') is None

    def test_invalid_json_returns_none(self):
        assert _extract_json('{"key": "value",}') is None

    def test_uses_merge_duplicate_keys_hook(self):
        # duplicate "flags" keys should be collected in _flags_groups
        text = '{"flags": ["a", "b"], "flags": ["c", "d"]}'
        result = _extract_json(text)
        # With the custom hook, duplicate list flags are stored in _flags_groups
        assert result is not None
        assert "_flags_groups" in result
        assert ["a", "b"] in result["_flags_groups"]
        assert ["c", "d"] in result["_flags_groups"]

    def test_single_flags_key_kept_as_is(self):
        text = '{"flags": ["only one"]}'
        result = _extract_json(text)
        assert result == {"flags": ["only one"]}


# ── _merge_duplicate_keys ─────────────────────────────────────────────────


class TestMergeDuplicateKeys:
    def test_no_duplicates(self):
        pairs = [("a", 1), ("b", 2)]
        result = _merge_duplicate_keys(pairs)
        assert result == {"a": 1, "b": 2}

    def test_single_flags_key_kept_inline(self):
        pairs = [("flags", ["a", "b"])]
        result = _merge_duplicate_keys(pairs)
        # Only one flags → kept as-is
        assert result == {"flags": ["a", "b"]}

    def test_multiple_flags_list_values_collected(self):
        pairs = [("flags", ["a"]), ("flags", ["b"]), ("flags", ["c"])]
        result = _merge_duplicate_keys(pairs)
        assert "_flags_groups" in result
        assert len(result["_flags_groups"]) == 3
        assert ["a"] in result["_flags_groups"]

    def test_non_list_duplicate_keeps_last(self):
        pairs = [("name", "first"), ("name", "second")]
        result = _merge_duplicate_keys(pairs)
        assert result["name"] == "second"

    def test_mixed_flags_list_and_non_list(self):
        # One non-list flags value, one list — only list-type duplicates get collected
        pairs = [("flags", ["a", "b"]), ("flags", "not a list")]
        result = _merge_duplicate_keys(pairs)
        # flags_count counts only list values; "not a list" is not a list
        # so flags_count < 2, inline behavior applies
        # The last value wins
        assert result.get("flags") == "not a list"


# ── _normalize_spec_data ──────────────────────────────────────────────────


class TestNormalizeSpecData:
    def test_feature_stack_name_to_feature(self):
        data = {
            "value_hierarchy": {
                "feature_stack": [
                    {"name": "Search", "prominence": "high"},
                    {"feature": "Export", "prominence": "low"},  # already correct
                ]
            }
        }
        _normalize_spec_data(data)
        stack = data["value_hierarchy"]["feature_stack"]
        assert stack[0]["feature"] == "Search"
        assert "name" not in stack[0]
        assert stack[1]["feature"] == "Export"

    def test_color_semantics_string_becomes_dict(self):
        data = {
            "value_hierarchy": {
                "color_semantics": "green means success, red means error"
            }
        }
        _normalize_spec_data(data)
        assert data["value_hierarchy"]["color_semantics"] == {}

    def test_color_semantics_dict_unchanged(self):
        data = {
            "value_hierarchy": {
                "color_semantics": {"green": "success", "red": "error"}
            }
        }
        _normalize_spec_data(data)
        assert data["value_hierarchy"]["color_semantics"]["green"] == "success"

    def test_friction_map_list_to_dict(self):
        data = {
            "workflows": {
                "friction_map": [
                    {"step": "Sign up", "friction": "zero"},
                    {"step": "Upload file", "friction": "guided-only"},
                ]
            }
        }
        _normalize_spec_data(data)
        fm = data["workflows"]["friction_map"]
        assert isinstance(fm, dict)
        assert fm["Sign up"] == "zero"
        assert fm["Upload file"] == "guided-only"

    def test_friction_map_dict_unchanged(self):
        data = {"workflows": {"friction_map": {"Sign up": "zero"}}}
        _normalize_spec_data(data)
        assert data["workflows"]["friction_map"] == {"Sign up": "zero"}

    def test_friction_map_list_missing_friction_key(self):
        data = {
            "workflows": {
                "friction_map": [
                    {"step": "Sign up"},  # no "friction" key
                ]
            }
        }
        _normalize_spec_data(data)
        assert data["workflows"]["friction_map"]["Sign up"] == ""

    def test_cog_walkthrough_dict_flattened(self):
        data = {
            "workflows": {
                "cog_walkthrough": {
                    "Journey A": [
                        {"step": "Step 1", "will_try": "Pass"},
                        {"step": "Step 2", "will_try": "Friction"},
                    ],
                    "Journey B": [
                        {"step": "Step 3", "will_try": "Pass"},
                    ],
                }
            }
        }
        _normalize_spec_data(data)
        cw = data["workflows"]["cog_walkthrough"]
        assert isinstance(cw, list)
        assert len(cw) == 3
        steps = [entry["step"] for entry in cw]
        assert "Step 1" in steps
        assert "Step 3" in steps

    def test_cog_walkthrough_list_unchanged(self):
        data = {
            "workflows": {
                "cog_walkthrough": [
                    {"step": "Step 1", "will_try": "Pass"},
                ]
            }
        }
        _normalize_spec_data(data)
        assert len(data["workflows"]["cog_walkthrough"]) == 1

    def test_cog_walkthrough_strips_empty_reason_on_pass(self):
        data = {
            "workflows": {
                "cog_walkthrough": [
                    {"step": "Step 1", "will_try": "Pass", "reason": ""},
                    {"step": "Step 2", "will_try": "Friction", "reason": ""},
                ]
            }
        }
        _normalize_spec_data(data)
        cw = data["workflows"]["cog_walkthrough"]
        # Empty reason deleted for both (rule strips empty reason fields)
        assert "reason" not in cw[0]
        assert "reason" not in cw[1]

    def test_sources_quote_alias(self):
        data = {
            "sources": [
                {"quote": "Hero text says 'Find answers'", "url": "https://example.com"},
            ]
        }
        _normalize_spec_data(data)
        assert data["sources"][0]["detail"] == "Hero text says 'Find answers'"
        assert "quote" not in data["sources"][0]

    def test_sources_excerpt_alias(self):
        data = {"sources": [{"excerpt": "Navigation shows 5 items"}]}
        _normalize_spec_data(data)
        assert data["sources"][0]["detail"] == "Navigation shows 5 items"

    def test_sources_evidence_alias(self):
        data = {"sources": [{"evidence": "CTA button is blue"}]}
        _normalize_spec_data(data)
        assert data["sources"][0]["detail"] == "CTA button is blue"

    def test_sources_detail_not_overwritten(self):
        data = {"sources": [{"detail": "already correct", "quote": "ignored"}]}
        _normalize_spec_data(data)
        assert data["sources"][0]["detail"] == "already correct"

    def test_flat_layout_renested(self):
        """Top-level leaf keys should be moved into the correct sections."""
        data = {
            "jtbd": "Minimize time to find docs",
            "description": "A search tool",
            "role": "Developer",
            "value_prop": "Find instantly",
            "first_minute": "User sees a search bar",
            "primary_emotion": "Confident",
        }
        _normalize_spec_data(data)
        assert data["product_identity"]["jtbd"] == "Minimize time to find docs"
        assert data["target_user"]["role"] == "Developer"
        assert data["value_hierarchy"]["value_prop"] == "Find instantly"
        assert data["onboarding"]["first_minute"] == "User sees a search bar"
        assert data["emotional_register"]["primary_emotion"] == "Confident"
        # Original top-level keys should be gone
        assert "jtbd" not in data
        assert "role" not in data

    def test_flat_layout_flags_distributed(self):
        """Multiple _flags_groups should be distributed to sections in order."""
        data = {
            "jtbd": "Find docs",
            "_flags_groups": [
                ["⚠ product flag"],
                ["⚠ user flag"],
                ["⚠ value flag"],
            ],
        }
        _normalize_spec_data(data)
        assert data["product_identity"]["flags"] == ["⚠ product flag"]
        assert data["target_user"]["flags"] == ["⚠ user flag"]
        assert data["value_hierarchy"]["flags"] == ["⚠ value flag"]


# ── _format_site_map ──────────────────────────────────────────────────────


class TestFormatSiteMap:
    def test_basic_output(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Root URL: https://example.com" in result
        assert "Pages discovered: 2" in result
        assert "https://example.com/about" in result

    def test_includes_title(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Title: Example" in result

    def test_includes_meta_description(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Meta: An example site" in result

    def test_includes_buttons(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Sign up" in result

    def test_includes_nav(self, simple_site_map):
        result = _format_site_map(simple_site_map)
        assert "Nav:" in result

    def test_limits_pages_to_30(self):
        from akashic.models import PageMeta, SiteMap

        pages = [PageMeta(url=f"https://example.com/page{i}") for i in range(50)]
        sm = SiteMap(root_url="https://example.com", pages=pages)
        result = _format_site_map(sm)
        # Should contain "page29" but not "page30" (0-indexed, limit 30)
        assert "page29" in result
        assert "page30" not in result

    def test_empty_site_map(self):
        from akashic.models import SiteMap

        sm = SiteMap(root_url="https://example.com")
        result = _format_site_map(sm)
        assert "Pages discovered: 0" in result
