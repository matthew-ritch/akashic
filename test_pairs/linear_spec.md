# Linear — Product Spec
Sources: https://linear.app/method + https://linear.app/docs/conceptual-model + https://linear.app/pricing
App: https://linear.app (free tier, no credit card required)

---

## What It Is

Linear is a project management and issue tracking platform built specifically for software product teams. Tagline: "the system for product development." Opinionated by design — unlike Jira, which is infinitely configurable, Linear makes deliberate choices about workflow structure and enforces them through the product. Powers over 25,000 product teams.

## Target User

Engineering teams at software companies — from startups to mid-size tech organizations. Built with developers and PMs in mind, not operations, HR, or marketing teams. Teams that need speed, clarity, and reduced process overhead. Particularly effective for teams frustrated with Jira's complexity and slowness.

## Conceptual Model

Linear is organized in a strict hierarchy:

```
Workspace
├── Team(s)
│   ├── Issues → Workflows (status sequences)
│   ├── Cycles (time-boxed work periods)
│   └── Projects → Milestones
├── Initiatives (grouping multiple Projects)
└── Roadmaps
```

## Core Features

### Issues
The atomic unit of work. Every bug, feature, task, or technical debt item is an issue. Issues have a required title and status, plus optional properties: priority, estimate, labels, due date, assignee. Issues move through team-specific Workflows — ordered status sequences that teams define. Optional Triage status lets teams review incoming issues before accepting them into the backlog. Issues can be filtered into custom Views by any combination of label, assignee, project, cycle, or priority.

### Cycles
Linear's equivalent of sprints. Automated, recurring time-boxes (typically 1–2 weeks). Teams define start week, start day, and duration. Key behaviors: unfinished issues roll forward automatically to the next cycle; velocity is tracked so Linear can predict issue capacity; scope add/remove is tracked since cycle start. Optional cooldown period between cycles for technical debt. Cycle analytics break down workload by project, label, and assignee.

### Projects
Group issues toward a specific, time-bound deliverable (e.g., "Launch v2.0 onboarding flow"). Projects span multiple teams. Each project has its own page showing associated issues, progress graphs, and projected completion date ranges. Milestones subdivide a project into meaningful completion stages. Project Documents allow writing PRDs, briefs, specs, and other docs directly in Linear with Markdown, collaborative editing, and inline comments.

### Initiatives
Highest-level strategic layer. Groups multiple Projects into a coherent product effort or company goal (e.g., "Enterprise Readiness," "Mobile Platform Launch"). Each Initiative has an overview page for resources, documents, notes, research, and GTM planning. Displayed in a single workspace-level view, giving leadership a real-time picture of strategic progress.

### Roadmaps
Visualizes projects across long timelines, showing critical path dependencies, key dates, and whether initiatives are on track. The planning layer used for communicating product direction to stakeholders.

## Interface

Linear's UI is famously fast and minimalist. Keyboard-first — nearly every action has a keyboard shortcut, and experienced users rarely use the mouse. Near-instantaneous actions due to a local-first data architecture. Where Jira has dense nested menus and configuration screens, Linear exposes only what is immediately needed.

GitHub/GitLab integration auto-updates issue status based on PR activity (e.g., a PR merged → issue moves to "Done"). Stale issues are auto-archived to keep backlogs clean. **Linear Asks** converts requests from Slack, Zendesk, or Intercom into properly structured Linear issues, bridging customer-facing teams and engineering.

## Principles

- **Build for the creators** — Software tools should prioritize individual productivity over generating reports for managers.
- **Purpose-built** — Designed for a specific workflow, not endlessly configurable. Flexible software eventually creates chaos as teams scale.
- **Create momentum, don't sprint** — Work in cycles with healthy cadence, not rushed sprints toward a deadline.
- **Meaningful direction** — Milestones, projects, and initiatives connect daily work to long-term purpose.
- **Aim for clarity** — Don't invent new terminology. Projects are called projects.
- **Say no to busy work** — The tool should work for you, not require you to maintain it.
- **Simple first, then powerful** — Easy to start, grows with team size.

## AI Features

Teams can build and deploy AI agents to work on issues — either delegating entire issues end-to-end or collaborating step-by-step. MCP server integration supports initiatives, milestones, and project updates, allowing PMs to manage Linear from tools like Cursor and Claude Code. Triage Intelligence (Business tier) helps route and categorize incoming issues automatically.

## How It Differs from Jira

- **Opinionated vs. flexible**: Linear enforces a structured way of working; Jira is infinitely configurable.
- **Speed**: Linear is keyboard-first and near-instant; Jira is dense and layered.
- **Learning curve**: Linear is usable within hours; Jira takes weeks to configure.
- **Cross-functional**: Linear is engineering and product only; Jira serves any team (marketing, HR, legal).
- **Strategic planning**: Linear has Initiatives + Roadmaps built-in; Jira requires separate Jira Plans or Confluence.
- **Pricing**: Linear is transparent per-seat; Jira adds marketplace costs for core features.
- **Best fit**: Linear for small-to-midsize engineering orgs; Jira for large enterprise complex multi-team environments.

## Pricing Tiers

**Free — $0**: Unlimited members, 2 teams, 250 issues, Slack + GitHub integrations, AI agents.

**Basic — $10/user/month**: All Free features, 5 teams, unlimited issues, unlimited file uploads, admin roles.

**Business — $16/user/month**: All Basic features, unlimited teams, private teams, guest accounts, Triage Intelligence, Linear Insights, Linear Asks, issue SLAs, Zendesk and Intercom integrations.

**Enterprise — contact sales**: All Business features, sub-initiatives, dashboards, SAML + SCIM, advanced security, migration support.
