"""Tests for akashic.models — Pydantic model validation and serialization."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from akashic.models import (
    CogWalkthroughStep,
    EmotionalRegister,
    ExplorationAction,
    ExplorationLog,
    FeaturePriority,
    ImplicitSpec,
    Journey,
    Onboarding,
    PageMeta,
    PerPageCheck,
    ProductIdentity,
    ScanMeta,
    SiteMap,
    Source,
    TargetUser,
    ValueHierarchy,
    Workflows,
)


# ── PageMeta ────────────────────────────────────────────────────────────


class TestPageMeta:
    def test_minimal(self):
        p = PageMeta(url="https://example.com")
        assert p.url == "https://example.com"
        assert p.title is None
        assert p.headings == []
        assert p.links == []
        assert p.text_snippet == ""

    def test_full(self):
        p = PageMeta(
            url="https://example.com",
            title="Home",
            meta_description="A site",
            headings=["H1", "H2"],
            links=["https://example.com/a"],
            nav_links=["Home"],
            button_labels=["Click me"],
            form_fields=["email"],
            image_alt_texts=["Logo"],
            text_snippet="Welcome to example.com",
        )
        assert p.title == "Home"
        assert p.headings == ["H1", "H2"]
        assert p.button_labels == ["Click me"]

    def test_url_required(self):
        with pytest.raises(ValidationError):
            PageMeta()  # type: ignore[call-arg]


# ── SiteMap ─────────────────────────────────────────────────────────────


class TestSiteMap:
    def test_defaults(self):
        sm = SiteMap(root_url="https://example.com")
        assert sm.pages == []
        assert sm.robots_txt is None
        assert sm.sitemap_xml is None

    def test_with_pages(self, simple_site_map):
        assert len(simple_site_map.pages) == 2
        assert simple_site_map.pages[0].url == "https://example.com"

    def test_json_round_trip(self, simple_site_map):
        data = simple_site_map.model_dump_json()
        restored = SiteMap.model_validate_json(data)
        assert restored.root_url == simple_site_map.root_url
        assert len(restored.pages) == len(simple_site_map.pages)
        assert restored.pages[0].title == simple_site_map.pages[0].title


# ── ExplorationAction / ExplorationLog ──────────────────────────────────


class TestExplorationAction:
    def test_minimal(self):
        a = ExplorationAction(step=1, action="navigate")
        assert a.target is None
        assert a.observation == ""
        assert a.screenshot_path is None

    def test_full(self):
        a = ExplorationAction(
            step=2,
            action="click",
            target="Sign up button",
            observation="Navigated to /signup",
            screenshot_path="/scans/screenshots/01.png",
            screenshot_url="https://example.com/signup",
        )
        assert a.step == 2
        assert a.screenshot_url == "https://example.com/signup"


class TestExplorationLog:
    def test_defaults(self):
        log = ExplorationLog()
        assert log.actions == []
        assert log.total_steps == 0
        assert log.screenshots_taken == 0

    def test_with_actions(self):
        log = ExplorationLog(
            actions=[ExplorationAction(step=1, action="navigate")],
            total_steps=1,
            screenshots_taken=0,
        )
        assert len(log.actions) == 1

    def test_json_round_trip(self):
        log = ExplorationLog(
            actions=[
                ExplorationAction(step=1, action="navigate", target="https://example.com"),
                ExplorationAction(step=2, action="screenshot"),
            ],
            total_steps=2,
            screenshots_taken=1,
        )
        restored = ExplorationLog.model_validate_json(log.model_dump_json())
        assert restored.total_steps == 2
        assert restored.actions[0].target == "https://example.com"


# ── Spec models ─────────────────────────────────────────────────────────


class TestProductIdentity:
    def test_defaults(self):
        pi = ProductIdentity()
        assert pi.jtbd == ""
        assert pi.anti_goals == []
        assert pi.flags == []

    def test_full(self):
        pi = ProductIdentity(
            jtbd="Minimize time to find docs",
            description="A search tool",
            anti_goals=["NOT a CMS"],
            flags=["⚠ unclear"],
        )
        assert pi.jtbd == "Minimize time to find docs"
        assert len(pi.anti_goals) == 1


class TestTargetUser:
    def test_defaults(self):
        tu = TargetUser()
        assert tu.role == ""
        assert tu.terms_recognized == []
        assert tu.flags == []

    def test_full(self):
        tu = TargetUser(
            role="Developer",
            work_context="Remote",
            tech_level="Technical",
            domain="SaaS",
            reading_level="College",
            terms_recognized=["API"],
            terms_present=["endpoint"],
            flags=["⚠ jargon heavy"],
        )
        assert tu.tech_level == "Technical"
        assert "API" in tu.terms_recognized


class TestFeaturePriority:
    def test_required_field(self):
        with pytest.raises(ValidationError):
            FeaturePriority()  # type: ignore[call-arg]

    def test_clicks_optional(self):
        f = FeaturePriority(feature="Search", prominence="high")
        assert f.clicks_from_home is None

    def test_full(self):
        f = FeaturePriority(feature="Export", prominence="low", clicks_from_home=3, kano="delighter")
        assert f.clicks_from_home == 3
        assert f.kano == "delighter"


class TestValueHierarchy:
    def test_defaults(self):
        vh = ValueHierarchy()
        assert vh.value_prop == ""
        assert vh.per_page == []
        assert vh.feature_stack == []
        assert vh.color_semantics == {}

    def test_color_semantics_dict(self):
        vh = ValueHierarchy(color_semantics={"green": "success", "red": "error"})
        assert vh.color_semantics["green"] == "success"


class TestJourney:
    def test_required_name(self):
        with pytest.raises(ValidationError):
            Journey()  # type: ignore[call-arg]

    def test_full(self):
        j = Journey(name="Sign up", steps=["Go to /signup", "Fill form", "Submit"], success_state="Account created")
        assert len(j.steps) == 3


class TestCogWalkthroughStep:
    def test_required_step(self):
        with pytest.raises(ValidationError):
            CogWalkthroughStep()  # type: ignore[call-arg]

    def test_defaults(self):
        cws = CogWalkthroughStep(step="Click Sign up")
        assert cws.will_try == ""
        assert cws.reason == ""

    def test_pass_ratings(self):
        cws = CogWalkthroughStep(
            step="Submit form",
            will_try="Pass",
            will_notice="Pass",
            will_connect="Friction",
            will_see_progress="Pass",
            reason="CTA is not clearly labeled",
        )
        assert cws.will_connect == "Friction"
        assert "CTA" in cws.reason


class TestWorkflows:
    def test_defaults(self):
        wf = Workflows()
        assert wf.journeys == []
        assert wf.cog_walkthrough == []
        assert wf.friction_map == {}


class TestOnboarding:
    def test_defaults(self):
        ob = Onboarding()
        assert ob.first_minute == ""
        assert ob.time_to_value_clicks is None

    def test_clicks(self):
        ob = Onboarding(time_to_value_clicks=5)
        assert ob.time_to_value_clicks == 5


class TestEmotionalRegister:
    def test_defaults(self):
        er = EmotionalRegister()
        assert er.primary_emotion == ""
        assert er.flags == []


class TestSource:
    def test_required_detail(self):
        with pytest.raises(ValidationError):
            Source()  # type: ignore[call-arg]

    def test_optional_fields(self):
        s = Source(detail="Hero text says 'Find answers instantly'")
        assert s.url == ""
        assert s.screenshot is None

    def test_with_screenshot(self):
        s = Source(detail="Screenshot shows nav bar", url="https://example.com", screenshot=2)
        assert s.screenshot == 2


# ── ImplicitSpec ─────────────────────────────────────────────────────────


class TestImplicitSpec:
    def test_all_defaults(self):
        spec = ImplicitSpec()
        assert spec.product_identity.jtbd == ""
        assert spec.sources == []

    def test_json_round_trip(self, minimal_spec):
        data = minimal_spec.model_dump_json(indent=2)
        restored = ImplicitSpec.model_validate_json(data)
        assert restored.product_identity.jtbd == minimal_spec.product_identity.jtbd
        assert len(restored.sources) == len(minimal_spec.sources)
        assert restored.sources[0].detail == minimal_spec.sources[0].detail

    def test_dict_round_trip(self, minimal_spec):
        d = minimal_spec.model_dump()
        restored = ImplicitSpec.model_validate(d)
        assert restored.target_user.role == "Developer"
        assert restored.value_hierarchy.feature_stack[0].feature == "Search"

    def test_nested_models_preserved(self, minimal_spec):
        assert len(minimal_spec.workflows.journeys) == 1
        assert minimal_spec.workflows.journeys[0].name == "Find docs"
        assert minimal_spec.workflows.friction_map["Search"] == "zero"

    def test_color_semantics_preserved(self, minimal_spec):
        assert minimal_spec.value_hierarchy.color_semantics["blue"] == "primary action"

    def test_sources_with_screenshot(self, minimal_spec):
        sources_with_ss = [s for s in minimal_spec.sources if s.screenshot is not None]
        assert len(sources_with_ss) == 1
        assert sources_with_ss[0].screenshot == 1


# ── ScanMeta ─────────────────────────────────────────────────────────────


class TestScanMeta:
    def test_required_fields(self):
        with pytest.raises(ValidationError):
            ScanMeta()  # type: ignore[call-arg]

    def test_full(self, minimal_meta):
        assert minimal_meta.total_steps == 10
        assert minimal_meta.duration_seconds == 45.2

    def test_json_round_trip(self, minimal_meta):
        restored = ScanMeta.model_validate_json(minimal_meta.model_dump_json())
        assert restored.target_url == minimal_meta.target_url
        assert restored.model == minimal_meta.model
