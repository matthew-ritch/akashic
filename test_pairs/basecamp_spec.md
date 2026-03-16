# Basecamp — Product Spec (Shape Up methodology)
Sources: https://basecamp.com/shapeup/1.1-chapter-02 + https://basecamp.com/shapeup/0.3-chapter-01
App: https://basecamp.com (free trial)

---

## What Basecamp Is

Project management and team communication software. The team that builds Basecamp also published "Shape Up" — their internal methodology for building software — which serves as a detailed product philosophy doc and the canonical articulation of how Basecamp thinks about product development.

## Origin Story

Basecamp started in 2003 as an internal tool for 37signals, then a web design consultancy. Information kept getting lost in the game of telephone between clients, designers, and project managers. They needed a centralized place where all parties could see the work, discuss it, and know what to do next.

Jason Fried led design. David Heinemeier Hansson programmed it — and created Ruby on Rails as a by-product. DHH worked only ten hours a week during the build. That constraint forced intense focus: every hour had to count. The practice of "hammering scope to fit a time budget" was born there.

From first prototype (July 2003) to launch (February 2004): seven months, part-time. 37signals has been profitable every year since. Zero debt, privately held, no outside investors.

## The Core Problem Shape Up Solves

Most software teams struggle with two failure modes:

**Running without a system.** Teams are either scattered across too many tools (half in GitHub issues, half in Slack, decisions lost in email threads) or suffer from the opposite extreme: a heavy Scrum or Jira process that generates overhead without progress. Neither produces the feeling of "making it" — shipping meaningful work on a consistent cadence.

**Six-week cycles.** Basecamp uses six-week build cycles instead of two-week sprints. Six weeks is long enough to build something meaningful end-to-end, but short enough that the deadline is always visible and creates healthy urgency. After each cycle, there is a one-to-two week cool-down period — no scheduled work — when teams do whatever they want: fix bugs, explore ideas, check in with customers. The next cycle is not planned during the current cycle; planning happens during cool-down.

**Making teams responsible.** Rather than assigning tasks to individuals, Basecamp gives an entire problem to a small integrated team (one designer, one or two programmers). The team has full responsibility and full authority: they define their own tasks, make design decisions on the fly, and own the outcome. No one is handing them a spec or a Figma file to implement. This is intentional — it means the people closest to the work are the ones making tradeoffs.

**Targeting risk.** The biggest risk in product development is building the wrong thing or building the right thing too slowly. Shape Up targets both: the shaping process (done upfront, before a project is committed to) de-risks the idea, and the fixed time budget means teams cannot expand scope infinitely. If something doesn't fit in the appetite, it ships as a smaller version or doesn't ship at all.

## Core Product Philosophy: Shape Up

### The Problem with Extremes

**Wireframes are too concrete.** When product managers deliver high-fidelity mockups directly, they eliminate designer flexibility and create estimation difficulties. Over-specification leads to hidden complexities. Without variable scope, teams cannot reconsider design decisions that prove costlier than anticipated.

**Words are too abstract.** Vague directives like "build a calendar view" leave team members without sufficient context for making trade-offs. Under-specified projects grow uncontrolled due to absent boundaries defining what's out of scope.

### What Good Shaped Work Looks Like

Three properties:

1. **It's rough.** Unfinished work clearly signals where contributions will fit. Overly refined early concepts commit teams to incorrect details.
2. **It's solved.** Despite roughness, the core elements connect coherently. Main questions receive answers, reducing project risk.
3. **It's bounded.** Shaped work specifies what to exclude, establishing clear stopping points. A fixed appetite demands scope limitation and deliberate omissions.

### The Dot Grid Calendar Case Study

Basecamp's third version lacked a calendar feature. Building a full calendar could consume six months due to drag-and-drop, multi-day event wrapping, multiple view options. With only a six-week appetite, the team built one-tenth of a traditional calendar: a read-only, two-month grid displaying dots for events, with a scrollable list below. The rough sketch left room for designer interpretation while remaining explicit about functionality and exclusions.

### How Shaping Works

- Shaping and building operate on **separate tracks**
- During any six-week cycle, teams build previously shaped work while shapers develop concepts for future cycles
- Shaped work remains private until commitment occurs
- **Four steps:** Set boundaries → Rough out elements → Address risks and rabbit holes → Write the pitch

### Who Shapes

Shaping demands combining interface design, technical understanding, and business priorities. You need technical literacy (understanding what's feasible) and strategic thinking (what problem exists, why it matters, what constitutes success, which customers are affected).

### The Betting Table

Shaped pitches go to a "betting table" — a small group of senior stakeholders who decide what gets built next cycle. There is no backlog. Unselected pitches simply expire. If an idea is important enough, it will be re-pitched. This forces continuous prioritization rather than a queue of old ideas that quietly accumulates and never gets revisited.

## Basecamp as a Product

Basecamp organizes work around **projects** — each project has its own message board, to-do lists, file storage, schedule, and group chat (Campfire). The goal is to avoid tool sprawl: one place for everything related to a piece of work, rather than decisions scattered across Slack, Notion, Jira, and email.

**Message board** — For announcements, decisions, and discussions that don't need to be real-time. Posts have full formatting and can be commented on. This replaces email threads and Slack scrollback for anything that needs to persist.

**To-do lists** — Created by the team, not assigned top-down. Tasks are grouped into named lists. Anyone can create to-dos; the team manages their own list rather than receiving tasks from a project manager.

**Campfire (group chat)** — Per-project chat room for loose, real-time communication. Not the same as a company-wide Slack channel; scoped to the people working on the project.

**Schedule** — Milestone dates and events relevant to the project, visible to the whole team.

**Automatic check-ins** — Basecamp sends periodic "what did you work on today?" prompts that aggregate into a project timeline, replacing the overhead of daily standups.

**Reports** — Shows actual work and progress evidence rather than abstract metrics: overdue items, time spent, responsibility across projects.

**Visualizations** — Lineup (project timeline view), Mission Control (cross-project overview), and Hill Charts (progress states — "uphill" for unknown work, "downhill" for execution) give visual representations of status without status meetings.

**Hey! and Pings** — The Hey! menu centralizes all notifications. Pings are direct messages between individuals or small groups. Both are scoped to reduce noise.

## Key Methodology Features

- Six-week build cycles (not sprints)
- Pitches replace traditional PRDs — a formal summary for a "betting table"
- Fixed appetite (time budget) determines scope, not the other way around
- Teams work autonomously within shaped boundaries — no micromanagement
- Scope is variable, time is fixed
- No backlog — unselected pitches expire; re-pitch if still relevant
- **Circuit breaker** — if a project runs over, it doesn't get an extension by default; over-budget projects go back to shaping
- Cool-down between cycles for bugs, exploration, rest

## Target User

Software product teams at established companies — particularly those burned by Jira's complexity or the chaos of Slack + email + spreadsheet coordination. Basecamp markets itself to teams that want fewer meetings, less process overhead, and a clear cadence of meaningful shipments rather than an endless stream of micro-tasks.

## Pricing

**Basecamp — $299/month flat**, unlimited users. No per-seat pricing. This is explicitly positioned as anti-enterprise-SaaS: one price, everyone in, no negotiation.
