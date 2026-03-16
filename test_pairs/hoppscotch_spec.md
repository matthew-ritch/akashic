# Hoppscotch — Product Spec
Source: https://hoppscotch.com/features + https://hoppscotch.com/pricing
App: https://hoppscotch.io (fully functional in browser, no login for core features)

---

## What It Is

Hoppscotch is a free, open-source API development ecosystem that lets developers build, test, document, and collaborate on APIs in one place. Self-described as an open-source alternative to Postman and Insomnia. Runs as a web app (accessible in any browser, no installation), desktop app (Mac, Windows, Linux), and CLI — all from the same codebase. Over 5M+ API requests processed monthly.

## Target User

Primarily individual developers and small-to-medium engineering teams who want a fast, lightweight, privacy-respecting API client without Postman's cost and weight. Organizations requiring full data sovereignty use the self-hosted edition. Skews toward developers comfortable with open-source tooling.

## Supported Protocols

- REST (HTTP/HTTPS)
- GraphQL
- WebSocket
- Server-Sent Events (SSE)
- MQTT
- Socket.IO

## Key Features

**Request building and testing.** Full support for GET, POST, PUT, DELETE, and all standard HTTP methods. Headers, auth, query parameters, and request bodies are all configurable. Responses shown inline in real time.

**Authentication methods.** Supports Basic Auth, Bearer tokens, OAuth 2.0, API keys, and custom schemes.

**Pre- and post-request scripts.** Automate request modifications or validate responses before/after execution, similar to Postman's test scripts.

**Collections and environments.** Organize requests into collections and folders. Environment variables can be scoped to different stages (dev, staging, production) and switched instantly.

**Code snippet generation.** Generate client code for a request in multiple languages and frameworks with one click.

**Request history.** Full browsable history of past requests.

**CLI runner.** Run collections from the terminal; integrates into CI/CD pipelines.

**Real-time collaboration.** Team workspaces with shared collections, instant sync, and access controls. Members can be invited to a workspace, and all changes sync live.

**Cloud sync.** Collections, environments, and history sync across devices.

**Audit logs.** Track team activity and changes for accountability (Enterprise tier).

**Import/Export.** Import from Postman, Insomnia, and cURL formats; export collections for sharing.

**Admin dashboard.** Workspace-level admin panel for managing users and permissions (paid/self-hosted tiers).

**Single Sign-On.** SAML-based SSO and OIDC (Enterprise tier).

## What Makes It Different from Postman

Hoppscotch wins on: speed, openness, cost, protocol breadth, and self-hosting. Postman wins on: full API lifecycle management (design, mock, test, doc, monitor), enterprise integrations, and cross-functional team tooling. Core tradeoff: Hoppscotch is a powerful, fast, privacy-first request client; Postman is a full API lifecycle platform.

Key differences:
- Open source (MIT), fully self-hostable vs. Postman's closed cloud
- Browser-first, near-instant interface vs. Postman's heavy desktop app
- Free tier is fully functional for individuals; Postman limits collaboration on free
- $6/user/mo for org features vs. $14/user/mo for Postman teams
- Local-first option — no tracking on the PWA

## Pricing Tiers

**Free Cloud — $0/forever**
Unlimited workspaces, collections, requests, and CLI runners. Community support. Suitable for individuals and small teams.

**Organization Cloud — $6/user/month**
Everything in Free plus admin dashboard for managing team members, dedicated support, and custom payment options.

**Self-Hosted Community Edition — Free (MIT license)**
Deploy on your own servers via Docker. Full feature parity with cloud free tier. No seat restrictions.

**Self-Hosted Enterprise — starting ~$19/user (commercial license)**
Builds on Community Edition with SAML-based SSO, OIDC, audit logs, advanced access control, on-premise deployment support, and dedicated customer support.

## Anti-Goals

- NOT a full API lifecycle platform (no API design, mocking, or monitoring — that's Postman's territory)
- NOT a desktop-first tool — browser is the primary runtime
- NOT for teams who need deep integrations with enterprise toolchains (Jira, Confluence, ServiceNow)
