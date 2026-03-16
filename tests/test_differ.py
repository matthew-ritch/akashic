"""Tests for akashic.spec.differ — structural diff and holistic LLM analysis."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from akashic.models import (
    EmotionalRegister,
    FeaturePriority,
    FieldDiff,
    ImplicitSpec,
    Journey,
    Onboarding,
    PerPageCheck,
    ProductIdentity,
    SectionDiff,
    Source,
    SpecDiff,
    TargetUser,
    ValueHierarchy,
    Workflows,
)
from akashic.spec.differ import (
    _SKIP_DIFF_FIELDS,
    _collect_nontrivial_fields,
    _diff_field,
    _diff_section,
    _extract_json_array,
    _is_empty,
    analyze_diff,
    diff_specs,
)


# ── _is_empty ────────────────────────────────────────────────────────────


class TestIsEmpty:
    def test_none(self):
        assert _is_empty(None) is True

    def test_empty_string(self):
        assert _is_empty("") is True

    def test_whitespace_string(self):
        assert _is_empty("  ") is True

    def test_nonempty_string(self):
        assert _is_empty("hello") is False

    def test_empty_list(self):
        assert _is_empty([]) is True

    def test_nonempty_list(self):
        assert _is_empty(["a"]) is False

    def test_empty_dict(self):
        assert _is_empty({}) is True

    def test_nonempty_dict(self):
        assert _is_empty({"a": "b"}) is False

    def test_zero_int(self):
        assert _is_empty(0) is False

    def test_nonzero_int(self):
        assert _is_empty(5) is False


# ── _diff_field ──────────────────────────────────────────────────────────


class TestDiffField:
    def test_both_empty(self):
        d = _diff_field("", "")
        assert d.status == "both_empty"

    def test_both_empty_none(self):
        d = _diff_field(None, None)
        assert d.status == "both_empty"

    def test_both_empty_list(self):
        d = _diff_field([], [])
        assert d.status == "both_empty"

    def test_missing_intended(self):
        d = _diff_field("", "some value")
        assert d.status == "missing_intended"

    def test_missing_implicit(self):
        d = _diff_field("some value", "")
        assert d.status == "missing_implicit"

    def test_aligned_strings(self):
        d = _diff_field("same", "same")
        assert d.status == "aligned"

    def test_aligned_lists(self):
        d = _diff_field(["a", "b"], ["a", "b"])
        assert d.status == "aligned"

    def test_drift_strings(self):
        d = _diff_field("intended value", "implicit value")
        assert d.status == "drift"

    def test_drift_lists(self):
        d = _diff_field(["a", "b"], ["a", "c"])
        assert d.status == "drift"

    def test_drift_dicts(self):
        d = _diff_field({"a": "1"}, {"a": "2"})
        assert d.status == "drift"

    def test_preserves_values(self):
        d = _diff_field("foo", "bar")
        assert d.intended == "foo"
        assert d.implicit == "bar"

    def test_int_aligned(self):
        d = _diff_field(3, 3)
        assert d.status == "aligned"

    def test_int_drift(self):
        d = _diff_field(2, 5)
        assert d.status == "drift"

    def test_none_vs_populated(self):
        d = _diff_field(None, "value")
        assert d.status == "missing_intended"

    def test_populated_vs_none(self):
        d = _diff_field("value", None)
        assert d.status == "missing_implicit"


# ── _diff_section ────────────────────────────────────────────────────────


class TestDiffSection:
    def test_identical_sections(self):
        a = ProductIdentity(jtbd="Find docs", description="A search tool")
        b = ProductIdentity(jtbd="Find docs", description="A search tool")
        sd = _diff_section(a, b)
        assert sd.fields["jtbd"].status == "aligned"
        assert sd.fields["description"].status == "aligned"

    def test_drift_in_section(self):
        a = ProductIdentity(jtbd="Minimize search time", description="Search tool")
        b = ProductIdentity(jtbd="Maximize search accuracy", description="Search tool")
        sd = _diff_section(a, b)
        assert sd.fields["jtbd"].status == "drift"
        assert sd.fields["description"].status == "aligned"

    def test_flags_separate(self):
        a = ProductIdentity(flags=["⚠ unclear brand"])
        b = ProductIdentity(flags=["⚠ missing logo"])
        sd = _diff_section(a, b)
        assert "flags" not in sd.fields
        assert sd.flags.status == "skipped"
        assert sd.flags.intended == ["⚠ unclear brand"]
        assert sd.flags.implicit == ["⚠ missing logo"]

    def test_empty_flags_both(self):
        a = ProductIdentity()
        b = ProductIdentity()
        sd = _diff_section(a, b)
        assert sd.flags.status == "skipped"

    def test_skipped_fields_not_diffed(self):
        a = TargetUser(terms_recognized=["API", "SDK"], terms_present=["endpoint"])
        b = TargetUser(terms_recognized=["REST", "gRPC"], terms_present=["payload"])
        sd = _diff_section(a, b)
        assert sd.fields["terms_recognized"].status == "skipped"
        assert sd.fields["terms_present"].status == "skipped"
        # Values are still preserved for display
        assert sd.fields["terms_recognized"].intended == ["API", "SDK"]
        assert sd.fields["terms_recognized"].implicit == ["REST", "gRPC"]

    def test_list_of_models_serialized(self):
        a = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Search", prominence="high", kano="must-have")]
        )
        b = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Search", prominence="high", kano="must-have")]
        )
        sd = _diff_section(a, b)
        assert sd.fields["feature_stack"].status == "aligned"

    def test_list_of_models_drift(self):
        a = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Search", prominence="high")]
        )
        b = ValueHierarchy(
            feature_stack=[FeaturePriority(feature="Export", prominence="low")]
        )
        sd = _diff_section(a, b)
        assert sd.fields["feature_stack"].status == "drift"


# ── diff_specs ───────────────────────────────────────────────────────────


class TestDiffSpecs:
    def test_identical_specs(self, minimal_spec):
        diff = diff_specs(intended=minimal_spec, implicit=minimal_spec)
        assert isinstance(diff, SpecDiff)
        assert diff.product_identity.fields["jtbd"].status == "aligned"
        assert diff.target_user.fields["role"].status == "aligned"
        assert diff.value_hierarchy.fields["value_prop"].status == "aligned"

    def test_all_sections_present(self, minimal_spec):
        diff = diff_specs(intended=minimal_spec, implicit=minimal_spec)
        assert diff.product_identity is not None
        assert diff.target_user is not None
        assert diff.value_hierarchy is not None
        assert diff.workflows is not None
        assert diff.onboarding is not None
        assert diff.emotional_register is not None

    def test_empty_intended_vs_populated_implicit(self, minimal_spec):
        empty = ImplicitSpec()
        diff = diff_specs(intended=empty, implicit=minimal_spec)
        assert diff.product_identity.fields["jtbd"].status == "missing_intended"
        assert diff.target_user.fields["role"].status == "missing_intended"

    def test_populated_intended_vs_empty_implicit(self, minimal_spec):
        empty = ImplicitSpec()
        diff = diff_specs(intended=minimal_spec, implicit=empty)
        assert diff.product_identity.fields["jtbd"].status == "missing_implicit"
        assert diff.target_user.fields["role"].status == "missing_implicit"

    def test_both_empty_specs(self):
        diff = diff_specs(intended=ImplicitSpec(), implicit=ImplicitSpec())
        assert diff.product_identity.fields["jtbd"].status == "both_empty"
        assert diff.emotional_register.fields["primary_emotion"].status == "both_empty"

    def test_mixed_statuses(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(
                jtbd="Minimize search time",
                description="A search tool",
            ),
            target_user=TargetUser(role="Developer"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(
                jtbd="Maximize search accuracy",
                description="A search tool",
            ),
            target_user=TargetUser(role=""),
        )
        diff = diff_specs(intended=intended, implicit=implicit)
        assert diff.product_identity.fields["jtbd"].status == "drift"
        assert diff.product_identity.fields["description"].status == "aligned"
        assert diff.target_user.fields["role"].status == "missing_implicit"

    def test_serializes_to_json(self, minimal_spec):
        diff = diff_specs(intended=minimal_spec, implicit=minimal_spec)
        json_str = diff.model_dump_json(indent=2)
        assert "aligned" in json_str
        assert "product_identity" in json_str

    def test_workflows_journeys_drift(self):
        intended = ImplicitSpec(
            workflows=Workflows(
                journeys=[Journey(name="Search", steps=["Type query", "Read results"])]
            )
        )
        implicit = ImplicitSpec(
            workflows=Workflows(
                journeys=[Journey(name="Browse", steps=["Click category", "Scroll"])]
            )
        )
        diff = diff_specs(intended=intended, implicit=implicit)
        assert diff.workflows.fields["journeys"].status == "drift"

    def test_onboarding_clicks_null_vs_int(self):
        intended = ImplicitSpec(
            onboarding=Onboarding(time_to_value_clicks=None)
        )
        implicit = ImplicitSpec(
            onboarding=Onboarding(time_to_value_clicks=2)
        )
        diff = diff_specs(intended=intended, implicit=implicit)
        assert diff.onboarding.fields["time_to_value_clicks"].status == "missing_intended"


# ── _extract_json_array ──────────────────────────────────────────────────


class TestExtractJsonArray:
    def test_plain_array(self):
        result = _extract_json_array('[{"key": "a"}]')
        assert result == [{"key": "a"}]

    def test_array_in_code_fence(self):
        result = _extract_json_array('```json\n[{"key": "a"}]\n```')
        assert result == [{"key": "a"}]

    def test_array_with_prose(self):
        result = _extract_json_array('Here are the results:\n[{"key": "a"}]\nDone.')
        assert result == [{"key": "a"}]

    def test_empty_string(self):
        assert _extract_json_array("") is None

    def test_no_brackets(self):
        assert _extract_json_array("no array here") is None

    def test_invalid_json(self):
        assert _extract_json_array("[not valid json]") is None

    def test_no_array_at_top_level(self):
        assert _extract_json_array('{"key": "value"}') is None

    def test_multiple_entries(self):
        text = '[{"key": "a", "status": "aligned"}, {"key": "b", "status": "major_drift"}]'
        result = _extract_json_array(text)
        assert len(result) == 2
        assert result[1]["status"] == "major_drift"


# ── _collect_nontrivial_fields ──────────────────────────────────────────


class TestCollectNontrivialFields:
    def test_collects_drift_fields(self):
        diff = SpecDiff(
            product_identity=SectionDiff(
                fields={
                    "jtbd": FieldDiff(intended="a", implicit="b", status="drift"),
                    "description": FieldDiff(intended="same", implicit="same", status="aligned"),
                },
            ),
        )
        nontrivial = _collect_nontrivial_fields(diff)
        assert len(nontrivial) == 1
        assert nontrivial[0][0] == "product_identity.jtbd"

    def test_collects_missing_fields(self):
        diff = SpecDiff(
            product_identity=SectionDiff(
                fields={
                    "jtbd": FieldDiff(intended="a", implicit="", status="missing_implicit"),
                    "description": FieldDiff(intended="", implicit="b", status="missing_intended"),
                },
            ),
        )
        nontrivial = _collect_nontrivial_fields(diff)
        keys = [k for k, _ in nontrivial]
        assert "product_identity.jtbd" in keys
        assert "product_identity.description" in keys

    def test_collects_from_multiple_sections(self):
        diff = SpecDiff(
            product_identity=SectionDiff(
                fields={"jtbd": FieldDiff(intended="a", implicit="b", status="drift")},
            ),
            target_user=SectionDiff(
                fields={"role": FieldDiff(intended="Dev", implicit="PM", status="drift")},
            ),
        )
        nontrivial = _collect_nontrivial_fields(diff)
        keys = [k for k, _ in nontrivial]
        assert "product_identity.jtbd" in keys
        assert "target_user.role" in keys

    def test_skips_flags(self):
        """Flags are always skipped, even if they differ."""
        diff = SpecDiff(
            product_identity=SectionDiff(
                fields={},
                flags=FieldDiff(intended=["⚠ a"], implicit=["⚠ b"], status="skipped"),
            ),
        )
        nontrivial = _collect_nontrivial_fields(diff)
        assert len(nontrivial) == 0

    def test_skips_trivial_statuses(self):
        diff = SpecDiff(
            product_identity=SectionDiff(
                fields={
                    "jtbd": FieldDiff(intended="a", implicit="a", status="aligned"),
                    "description": FieldDiff(intended="", implicit="", status="both_empty"),
                },
            ),
            target_user=SectionDiff(
                fields={
                    "terms_recognized": FieldDiff(
                        intended=["x"], implicit=["y"], status="skipped",
                    ),
                },
            ),
        )
        nontrivial = _collect_nontrivial_fields(diff)
        assert len(nontrivial) == 0

    def test_empty_when_all_aligned(self, minimal_spec):
        diff = diff_specs(intended=minimal_spec, implicit=minimal_spec)
        nontrivial = _collect_nontrivial_fields(diff)
        assert len(nontrivial) == 0


# ── analyze_diff ────────────────────────────────────────────────────────


def _make_llm_response(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


class TestAnalyzeDiff:
    @pytest.mark.asyncio
    async def test_refines_drift_to_major(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="Minimize search time"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="Maximize team collaboration"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        llm_response = json.dumps([{
            "key": "product_identity.jtbd",
            "status": "major_drift",
            "note": "Completely different optimization targets.",
        }])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        assert result.product_identity.fields["jtbd"].status == "major_drift"
        assert "different" in result.product_identity.fields["jtbd"].note.lower()

    @pytest.mark.asyncio
    async def test_refines_drift_to_aligned(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(description="A doc search tool"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(description="A documentation search tool"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        llm_response = json.dumps([{
            "key": "product_identity.description",
            "status": "aligned",
            "note": "Same meaning, slightly different wording.",
        }])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        assert result.product_identity.fields["description"].status == "aligned"

    @pytest.mark.asyncio
    async def test_no_nontrivial_fields_skips_llm(self, minimal_spec):
        diff = diff_specs(intended=minimal_spec, implicit=minimal_spec)

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock()

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, minimal_spec, minimal_spec, api_key="k", model="m",
            )

        mock_llm.chat.assert_not_called()

    @pytest.mark.asyncio
    async def test_invalid_llm_response_keeps_prepass(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="a"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="b"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response("not json at all"))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        # Status stays as "drift" when LLM response is unparseable
        assert result.product_identity.fields["jtbd"].status == "drift"

    @pytest.mark.asyncio
    async def test_invalid_status_ignored(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="a"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="b"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        llm_response = json.dumps([{
            "key": "product_identity.jtbd",
            "status": "banana",  # invalid status
            "note": "Some note.",
        }])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        # Invalid status keeps original "drift"
        assert result.product_identity.fields["jtbd"].status == "drift"
        # But note is still applied
        assert result.product_identity.fields["jtbd"].note == "Some note."

    @pytest.mark.asyncio
    async def test_multiple_fields_batched(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="a", description="c"),
            target_user=TargetUser(role="Dev"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="b", description="d"),
            target_user=TargetUser(role="PM"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        llm_response = json.dumps([
            {"key": "product_identity.jtbd", "status": "major_drift", "note": "Different."},
            {"key": "product_identity.description", "status": "aligned", "note": "Same."},
            {"key": "target_user.role", "status": "minor_drift", "note": "Close."},
        ])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        # Single LLM call for all nontrivial fields
        assert mock_llm.chat.call_count == 1
        assert result.product_identity.fields["jtbd"].status == "major_drift"
        assert result.product_identity.fields["description"].status == "aligned"
        assert result.target_user.fields["role"].status == "minor_drift"

    @pytest.mark.asyncio
    async def test_prompt_includes_full_specs(self):
        intended = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="search", description="A tool"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(jtbd="browse", description="A tool"),
        )
        diff = diff_specs(intended=intended, implicit=implicit)

        llm_response = json.dumps([
            {"key": "product_identity.jtbd", "status": "major_drift", "note": "Different."},
        ])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            await analyze_diff(diff, intended, implicit, api_key="k", model="m")

        # Verify both full specs are in the prompt
        call_args = mock_llm.chat.call_args
        user_msg = call_args.kwargs["messages"][0]["content"]
        assert "Full Specification" in user_msg
        assert "Full Product Reality" in user_msg
        assert '"jtbd": "search"' in user_msg
        assert '"jtbd": "browse"' in user_msg

    @pytest.mark.asyncio
    async def test_missing_field_can_be_reclassified(self):
        """LLM can reclassify missing_implicit to aligned if content is elsewhere."""
        intended = ImplicitSpec(
            product_identity=ProductIdentity(description="Privacy-first analytics"),
            target_user=TargetUser(role="Developer"),
        )
        implicit = ImplicitSpec(
            product_identity=ProductIdentity(description="Privacy-first analytics"),
            target_user=TargetUser(role=""),  # missing here...
            # ...but maybe mentioned in another section
        )
        diff = diff_specs(intended=intended, implicit=implicit)
        assert diff.target_user.fields["role"].status == "missing_implicit"

        # LLM says it's actually covered in another section
        llm_response = json.dumps([
            {"key": "target_user.role", "status": "aligned",
             "note": "Role 'Developer' is addressed in product_identity description context."},
        ])

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(llm_response))

        with patch("akashic.spec.differ.create_llm_client", return_value=mock_llm):
            result = await analyze_diff(
                diff, intended, implicit, api_key="k", model="m",
            )

        # LLM can override structural pre-pass
        assert result.target_user.fields["role"].status == "aligned"
