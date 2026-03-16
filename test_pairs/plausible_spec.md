# Plausible Analytics — Product Spec
Sources: https://plausible.io/privacy-focused-web-analytics + https://plausible.io/simple-web-analytics + https://plausible.io/open-source-website-analytics
App: https://plausible.io/plausible.io

---

## What It Is

Plausible Analytics is an open-source, privacy-first web analytics platform built as a deliberate alternative to Google Analytics. It measures what matters without collecting personal data, using cookies, or requiring GDPR consent banners. Built and hosted in the EU, funded entirely by subscriptions — no investors, no advertising business model, no data monetization.

## Target User

Website owners and developers who want meaningful traffic data without participating in surveillance capitalism. Small to mid-size teams, indie developers, content creators, and privacy-conscious organizations who are frustrated by Google Analytics' complexity or uncomfortable with its data practices.

## Core Value Proposition

**Simple, not simplified.** Google Analytics has 125+ navigation items across 40+ subsections tracking 290+ metrics. Plausible puts everything on a single page — the metrics you actually act on, nothing else. No training required, no custom reports to configure.

**75x lighter.** The Plausible tracking script is 75 times smaller than a typical Google Analytics script. Faster page loads, less impact on Core Web Vitals.

**No consent banner required.** Because Plausible collects no personal data and uses no cookies, sites using it don't need cookie consent popups under GDPR, CCPA, or PECR. Privacy compliance is the default, not a configuration option.

## Privacy Architecture

Plausible's privacy protections are structural, not policy-based:

- **No cookies or persistent identifiers** — unique visitors are counted using daily-reset random strings, not persistent cookies or fingerprints
- **No personal data collected** — no IP addresses stored, no fingerprinting
- **Aggregated data only** — you see traffic patterns, not individual user behavior
- **No cross-site, cross-device, or cross-day tracking** — data is scoped to your site
- **EU-only infrastructure** — hosted on Hetzner servers in Germany; data never leaves Europe
- **100% data ownership** — data is not shared, sold, or sent to third parties
- **Not blocked by ad blockers** — because Plausible is not part of the adtech industry, most ad blockers don't block it
- **Automatically excludes ~32,000 data center IP ranges** — improves accuracy vs. GA4, which struggles here
- **GDPR-safe by default** — multiple European data protection authorities have ruled that Google Analytics violates GDPR for cross-border data transfers; Plausible's EU-only architecture avoids this entirely

## Dashboard Metrics

Everything on one page, no submenus:

- **Traffic overview**: unique visitors, sessions, pageviews, bounce rate, visit duration
- **Traffic sources**: referrers, UTM campaigns, search keywords
- **Top pages**: most visited pages and entry/exit pages
- **Geography**: country, region, city
- **Devices**: browser, OS, screen size
- **Goals and events**: custom event tracking, goal conversion rates, revenue tracking

## Metrics Definitions

- **Unique Visitors** — People who visited the site; counted separately per device and day, without cookies
- **Sessions (Total Visits)** — A set of actions taken on the site; session ends after 30 minutes of inactivity
- **Pageviews** — Total pages loaded
- **Bounce Rate** — Visitors who leave without viewing a second page or triggering a custom event
- **Visit Duration** — Time spent on site; 0 seconds for single-page visits
- **Current Visitors** — People on the site in the last 5 minutes (unaffected by dashboard filters)
- **Entry/Exit Pages** — First and last pages of a session
- **Exit Rate** — Exits divided by total pageviews for a specific page
- **Conversion Rate (CR)** — Unique conversions for a goal ÷ unique visitors
- **Channels** — High-level traffic source buckets: Organic Social, Paid Search, Email, etc.
- **Direct / None** — Direct URL entry, email clicks, or visits with missing referrer headers
- **File Downloads** — Auto-tracked when enabled
- **404 Error Pages** — Auto-tracked when enabled
- **Average Revenue** — Average order value from revenue attribution tracking

## How It Works

Install: paste a single `<script>` tag into your HTML. No configuration required. Works alongside existing analytics tools — no need to remove Google Analytics first (during trial or permanently).

## Open Source

Source code is on GitHub under AGPLv3. Anyone can inspect the code, audit the privacy claims, or self-host for free. The cloud product and the self-hosted version are the same codebase.

## Business Model

Subscription-only. No advertising, no data sales, no venture capital. Founded and bootstrapped by a small independent team. Revenue comes entirely from subscribers who value privacy-respecting analytics.

## How It Compares to Google Analytics

| | Plausible | Google Analytics |
|---|---|---|
| Script size | ~1KB | ~75KB |
| Data model | Aggregated only | Individual user tracking |
| Cookies | None | Yes (requires consent) |
| GDPR compliance | Built-in | Requires configuration |
| Dashboard | Single page | 125+ nav items, 290+ metrics |
| Business model | Subscription | Advertising / data |
| Data location | EU | Google infrastructure |
| Pricing | From ~$9/mo | Free |

## Pricing

Starts at ~$9/month (billed yearly) based on pageview volume. Free 30-day trial, no credit card required. Self-hosted version is free.
