# Excalidraw — Product Spec
Sources: https://excalidraw.com + https://plus.excalidraw.com/plus + https://plus.excalidraw.com/pricing
App: https://excalidraw.com (no sign-up required for core use)

---

## What It Is

An open-source virtual whiteboard for sketching hand-drawn style diagrams, flowcharts, wireframes, and illustrations. No account required to start drawing. End-to-end encrypted real-time collaboration via shareable links. MIT licensed, embeddable as a library — used inside Google Cloud, Meta, CodeSandbox, Obsidian, Replit, Slite, Notion, and HackerRank.

## Target User

Developers, designers, and small teams who want a fast, low-friction diagramming tool with a distinctive hand-drawn aesthetic. Also used heavily by educators and for technical documentation (architecture diagrams, flow charts, wireframes). The open-source audience skews toward developers; Excalidraw+ targets teams who need persistent storage and collaboration features on top of the free tool.

## Core Free Features

- **Infinite canvas** with hand-drawn styling — rectangles, circles, diamonds, arrows, lines, text, free-draw
- **Real-time collaboration** — shareable link, live cursors, no account required for guests
- **End-to-end encryption** on all live sessions
- **Export** to PNG, SVG, or clipboard; save as `.excalidraw` JSON files
- **Shape libraries** — community-contributed component sets (UI kits, icons, diagrams)
- **Dark mode** and image support
- **Offline PWA** — works without internet after first load, local-first autosave
- **AI tools** — Text-to-Diagram (describe → diagram) and Wireframe-to-Code (sketch → HTML/React); supports BYOK (OpenAI, Claude, Gemini, OpenRouter)
- **Embeddable library** — drop the open-source package into any web app

## Excalidraw+ (Premium)

Excalidraw+ is the hosted SaaS layer built on top of the open-source tool. Adds persistence, organization, and team collaboration without changing the drawing experience.

**What Plus adds:**
- Unlimited scenes with cloud saving and sync across devices
- Folders and workspace organization
- Access management — edit/view permissions, read-only links, embeds
- Voice hangouts and screensharing inside the whiteboard
- **Live interactive presentations** — frames become slides, laser pointer, raised-hand queue, reactions, presentation waiting room
- Comments on drawings
- Team workspaces with user and role management
- Extended AI — 100 AI requests/day (Text-to-Diagram, Wireframe-to-Code), custom BYOK workspace settings
- Advanced charts — radar charts, multi-series data visualization
- Google Drive video embeds, QR code sharing

**Pricing:**
- $7/user/month (monthly) or $6/user/month (yearly)
- 14-day free trial
- Education pricing: $3/month or $30/year
- Guests are always free

## What Makes It Different

**vs. FigJam / Miro / Mural:** Excalidraw wins on speed, simplicity, and zero-friction entry. No account required, no onboarding flow, no template browser before you can start. The hand-drawn aesthetic reduces the psychological pressure to make things "presentation-ready" — useful for rough early-stage thinking. Loses to Miro/FigJam on structured templates, enterprise integrations, and built-in facilitation tools.

**vs. draw.io / Lucidchart:** Excalidraw is not a formal diagramming tool. It prioritizes feel and speed over precise connectors, swim lanes, and UML fidelity.

## License

MIT. Funded via Excalidraw+ subscriptions and Open Collective sponsorships.
