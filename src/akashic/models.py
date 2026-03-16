"""Pydantic models for scan data and spec output."""

from __future__ import annotations

from pydantic import BaseModel


# ── curl recon output ──


class PageMeta(BaseModel):
    url: str
    title: str | None = None
    meta_description: str | None = None
    headings: list[str] = []
    links: list[str] = []
    nav_links: list[str] = []
    button_labels: list[str] = []
    form_fields: list[str] = []
    image_alt_texts: list[str] = []
    text_snippet: str = ""  # first ~500 chars of body text


class SiteMap(BaseModel):
    root_url: str
    pages: list[PageMeta] = []
    robots_txt: str | None = None
    sitemap_xml: str | None = None


# ── agent exploration output ──


class ExplorationAction(BaseModel):
    step: int
    action: str  # e.g. "navigate", "click", "screenshot", "extract_text"
    target: str | None = None  # URL or element description
    observation: str = ""  # agent's narrated observation
    screenshot_path: str | None = None
    screenshot_url: str | None = None  # page URL when screenshot was taken


class ExplorationLog(BaseModel):
    actions: list[ExplorationAction] = []
    total_steps: int = 0
    screenshots_taken: int = 0


# ── spec (matches spec_schema.md, observable fields only) ──


class ProductIdentity(BaseModel):
    jtbd: str = ""
    description: str = ""
    anti_goals: list[str] = []
    flags: list[str] = []


class TargetUser(BaseModel):
    role: str = ""
    work_context: str = ""
    tech_level: str = ""
    domain: str = ""
    reading_level: str = ""
    terms_recognized: list[str] = []
    terms_present: list[str] = []
    flags: list[str] = []


class PerPageCheck(BaseModel):
    page: str
    primary_element: str = ""
    user_action: str = ""


class FeaturePriority(BaseModel):
    feature: str
    prominence: str = ""  # high / med / low
    clicks_from_home: int | None = None
    kano: str = ""  # must-have / performance / delighter


class ValueHierarchy(BaseModel):
    value_prop: str = ""
    per_page: list[PerPageCheck] = []
    feature_stack: list[FeaturePriority] = []
    color_semantics: dict[str, str] = {}  # e.g. {"green": "normal", "red": "deviation"}
    flags: list[str] = []


class Journey(BaseModel):
    name: str
    steps: list[str] = []
    success_state: str = ""


class CogWalkthroughStep(BaseModel):
    step: str
    will_try: str = ""  # Pass / Friction / Fail
    will_notice: str = ""
    will_connect: str = ""
    will_see_progress: str = ""
    reason: str = ""  # explanation for any Friction/Fail ratings


class Workflows(BaseModel):
    journeys: list[Journey] = []
    cog_walkthrough: list[CogWalkthroughStep] = []
    friction_map: dict[str, str] = {}  # step -> friction level
    flags: list[str] = []


class Onboarding(BaseModel):
    first_minute: str = ""
    time_to_value: str = ""
    time_to_value_clicks: int | None = None
    assessment: str = ""
    flags: list[str] = []


class EmotionalRegister(BaseModel):
    primary_emotion: str = ""
    feels_like: str = ""
    does_not_feel_like: str = ""
    flags: list[str] = []


class Source(BaseModel):
    detail: str  # brief evidence excerpt
    url: str = ""  # page URL where observed
    screenshot: int | None = None  # screenshot number (1-based) if visual evidence


class ImplicitSpec(BaseModel):
    product_identity: ProductIdentity = ProductIdentity()
    target_user: TargetUser = TargetUser()
    value_hierarchy: ValueHierarchy = ValueHierarchy()
    workflows: Workflows = Workflows()
    onboarding: Onboarding = Onboarding()
    emotional_register: EmotionalRegister = EmotionalRegister()
    sources: list[Source] = []


# ── spec diff (same shape as ImplicitSpec, FieldDiff at each leaf) ──


class FieldDiff(BaseModel):
    """Comparison of a single field between intended and implicit specs."""
    intended: str | int | list | dict | None = None
    implicit: str | int | list | dict | None = None
    status: str = ""  # aligned | drift | missing_intended | missing_implicit | both_empty
    note: str = ""  # LLM explanation for drift fields


class SectionDiff(BaseModel):
    """Comparison of a spec section. Keys mirror the section's fields."""
    fields: dict[str, FieldDiff] = {}
    flags: FieldDiff = FieldDiff()
    score: int | None = None  # 0-4 alignment score (set by holistic analysis)


class SpecDiff(BaseModel):
    """Full spec diff — same shape as ImplicitSpec, FieldDiff at each leaf."""
    product_identity: SectionDiff = SectionDiff()
    target_user: SectionDiff = SectionDiff()
    value_hierarchy: SectionDiff = SectionDiff()
    workflows: SectionDiff = SectionDiff()
    onboarding: SectionDiff = SectionDiff()
    emotional_register: SectionDiff = SectionDiff()
    headline: str = ""  # One-sentence interpretive headline for the overall score
    tldr: list[str] = []  # 3-5 bullet key findings / tensions


# ── scan result metadata ──


class ScanMeta(BaseModel):
    timestamp: str
    target_url: str
    persona: str
    persona_description: str
    model: str
    total_steps: int = 0
    screenshots_taken: int = 0
    duration_seconds: float = 0.0
    scan_dir: str = ""
