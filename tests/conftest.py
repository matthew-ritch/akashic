"""Shared fixtures for the Akashic test suite."""

from __future__ import annotations

import pytest

from akashic.models import (
    CogWalkthroughStep,
    EmotionalRegister,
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


@pytest.fixture
def minimal_spec() -> ImplicitSpec:
    return ImplicitSpec(
        product_identity=ProductIdentity(
            jtbd="Minimize the time it takes to find documentation [1]",
            description="A documentation search tool",
            anti_goals=["NOT a CMS"],
            flags=["⚠ unclear brand"],
        ),
        target_user=TargetUser(
            role="Developer",
            work_context="Remote software team",
            tech_level="Technical",
            domain="Software engineering",
            reading_level="College",
            terms_recognized=["API", "SDK"],
            terms_present=["endpoint", "payload"],
        ),
        value_hierarchy=ValueHierarchy(
            value_prop="Find answers instantly [1]",
            per_page=[PerPageCheck(page="Home", primary_element="Search bar", user_action="Search")],
            feature_stack=[
                FeaturePriority(feature="Search", prominence="high", clicks_from_home=0, kano="must-have"),
                FeaturePriority(feature="Filters", prominence="med", clicks_from_home=1, kano="performance"),
            ],
            color_semantics={"blue": "primary action", "gray": "disabled"},
        ),
        workflows=Workflows(
            journeys=[
                Journey(name="Find docs", steps=["Search", "Browse", "Read"], success_state="Found answer"),
            ],
            cog_walkthrough=[
                CogWalkthroughStep(
                    step="Search",
                    will_try="Pass",
                    will_notice="Pass",
                    will_connect="Pass",
                    will_see_progress="Pass",
                ),
            ],
            friction_map={"Search": "zero", "Sign up": "guided-only"},
        ),
        onboarding=Onboarding(
            first_minute="User understands it is a doc search tool",
            time_to_value="First search result",
            time_to_value_clicks=2,
            assessment="Guided onboarding with tooltips",
        ),
        emotional_register=EmotionalRegister(
            primary_emotion="Confident",
            feels_like="Like a fast, well-organized library [1]",
            does_not_feel_like="Does not feel like Google (blank canvas)",
        ),
        sources=[
            Source(detail="Homepage hero text says 'Find answers instantly'", url="https://example.com", screenshot=1),
            Source(detail="Search bar is the largest element above the fold", url="https://example.com"),
        ],
    )


@pytest.fixture
def minimal_meta() -> ScanMeta:
    return ScanMeta(
        timestamp="2026-03-15T07-34-51",
        target_url="https://example.com",
        persona="target",
        persona_description="I'm the intended user",
        model="claude-sonnet-4-20250514",
        total_steps=10,
        screenshots_taken=3,
        duration_seconds=45.2,
        scan_dir="/scans/2026-03-15T07-34-51_example-com_target",
    )


@pytest.fixture
def simple_site_map() -> SiteMap:
    return SiteMap(
        root_url="https://example.com",
        pages=[
            PageMeta(
                url="https://example.com",
                title="Example",
                meta_description="An example site",
                headings=["Welcome", "Features"],
                links=["https://example.com/about"],
                nav_links=["Home", "About"],
                button_labels=["Sign up", "Log in"],
            ),
            PageMeta(
                url="https://example.com/about",
                title="About",
                headings=["About us"],
            ),
        ],
    )
