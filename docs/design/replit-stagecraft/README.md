# Replit StageCraft design — review only

This folder preserves the UI/UX prototype created in Replit for [US-10 (#23)](https://github.com/tkg9/656Final-daunting-horizon/issues/23).

[Open the original interactive design in Replit](https://replit.com/replid/e27799a8-be2b-47bb-bafa-6a8f85c255cf) and select Design mode. The project contains desktop and mobile frames, a role selector, fictional sample data, and a reference of the earlier home page. Replit account access may be required.

## What is included

- `source/Workspace.tsx` and `source/_group.css`: the original interactive prototype.
- `source/Current.tsx` and `source/_current.css`: the earlier homepage reference.
- `handoff.md`: Replit's original workflow and permission mapping.

These are source snapshots from Replit's React mockup sandbox, not standalone Django templates or a complete React application. They rely on React, lucide-react, and the Replit preview environment. No dependencies or application routes are added to StageCraft by this PR. Use Replit to run the original preview.

## Review boundaries

The existing Glow Tape brand from tkg9 remains the site's design. This proposal is an alternative design reference only: its colors, typography, icon library, and sample role selector are not approved production changes. The repository's AGENTS.md and docs/building-pages.md remain authoritative for any future implementation.

The original handoff predates the Glow Tape integration, so its description of the current homepage is historical. Any future adaptation must use the current brand tokens and template tags, real Django data and forms, and existing server permissions. No sample authentication, simulated AI output, or preview role selector belongs in production.

This folder does not change the live site, GitHub deployment settings, or Render. It does not complete US-10 or the separate mobile-first usability backlog ticket. Review any useful interaction ideas before considering implementation.
