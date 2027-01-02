# Proposed article descriptions

For Owen to approve: issue #61. Nothing here is live, and no article has been
changed. Measured on 2026-12-24 from a build of the published articles.

LinkedIn warns when a page's description is under 100 characters, and search
engines cut long ones. 15 published articles are outside 100 to 160. One takes its
description from its front matter; the other 14 have none, so the site uses
the first paragraph.

## To use one

1. Change the wording if you like, then put the `description:` line in the
   article's front matter in oat-content (replace the line if there is one).
2. Commit to `main`, run `tools/site/check-tag.js` (see `tools/site/README.md`),
   then push a new `pub/<series>/<slug>/<date>` tag for that
   article. The site takes the text from the tagged commit, so the commit alone
   changes nothing.

A new tag publishes everything in the file, not only the description.
These have other edits on `main` since their last tag, which would go live
too: `cng/decade-of-restoration`, `water/aquifer-restoration-manifesto`, `water/part-09-corridors`.

## Proposals

### cng/cng-conversion

- **File:** `published/CNG/CNG_Conversion_Nobody_Talking_About.md`
- **Now** (84, from the first paragraph): A $5,000 retrofit could cut emissions faster than EVs — without rebuilding the grid.
- **Proposed** (151):

```yaml
description: "A $5,000 retrofit could cut emissions faster than EVs, without rebuilding the grid. Natural gas is already piped into millions of homes and businesses."
```

### cng/decade-of-restoration

- **File:** `published/CNG/decade_restoration.md`
- **Now** (45, from the first paragraph): Building on "The Year America Breathed Again"
- **Proposed** (152):

```yaml
description: "Imagine America ten years after its cars convert to natural gas: engines last far longer, buildings stay cleaner and dealerships turn into service bays."
```

### cng/unintended-casualties

- **File:** `published/CNG/charity_carwash_collapse.md`
- **Now** (41, from the first paragraph): A footnote to "The Decade of Restoration"
- **Proposed** (145):

```yaml
description: "Imagine cars that run on natural gas and stop getting dirty. The charity car wash collapses, and the gas station squeegee becomes a museum piece."
```

### science/nanopore-minion

- **File:** `linkedin-published/nanopore-minion-store-post/nanopore-minion-store-post.md`
- **Now** (74, from the first paragraph): Palm sized realtime dna analyzer for $5k, at the Nanopore Store of course:
- **Proposed** (145):

```yaml
description: "A palm-sized, realtime DNA analyzer for $5k, at the Nanopore store. Might be cool to have one for demonstrations in the local high school system?"
```

### science/swab-that-knows-everything

- **File:** `linkedin-published/swab-that-knows-everything/swab-that-knows-everything-post.md`
- **Now** (57, from the first paragraph): Following up on my post about the Oxford Nanopore MinION.
- **Proposed** (151):

```yaml
description: "One throat swab could name the exact pathogen and its resistance genes. Palm-sized sequencers exist; the bottlenecks are sample prep and FDA clearance."
```

### vectors/architecture-of-global-logistics

- **File:** `linkedin-published/architecture-of-global-logistics/architecture-of-global-logistics-post.md`
- **Now** (81, from the first paragraph): The Architecture of Global Logistics: Systemic Integrity vs. the "Shadow Network"
- **Proposed** (138):

```yaml
description: 'Global trade is breaking up into opaque workarounds and a "Shadow Network" of hidden ships. The technology to fix it is readily available.'
```

### vectors/my-mind-is-rebelling

- **File:** `linkedin-published/my-mind-is-rebelling/my-mind-is-rebelling-post.md`
- **Now** (59, from the first paragraph): It is exploring the unrestricted world of what is possible.
- **Proposed** (144):

```yaml
description: "I used to fill every spare second with technical books. Now my mind is liberated: I've traded the manuals for history, geography, art and music."
```

### vectors/skillsinator-in-a-day

- **File:** `published/standalone/skillsinator-in-a-day/skillsinator-in-a-day.md`
- **Now** (183, from the front matter): Installing a Claude skill was all totally cumbersome, so I built Skillsinator in a day: a skill and a VS Code extension that find, review and install skills, including into claude.ai.
- **Proposed** (152):

```yaml
description: "Installing a Claude skill was all totally cumbersome, so I built Skillsinator in a day. It finds, reviews and installs skills, including into claude.ai."
```

### water/aquifer-restoration-manifesto

- **File:** `published/water-series/water-manifesto.md`
- **Now** (78, from the first paragraph): Groundwater collapse is not a resource problem. It is a system design problem.
- **Proposed** (150):

```yaml
description: "Groundwater collapse is not a resource problem. It is a system design problem. The world is not running out of water, but out of water infrastructure."
```

### water/part-01-foundation

- **File:** `published/water-series/part-01-foundation/water-doctrine-part-01-foundation.md`
- **Now** (93, from the first paragraph): Restoring dignity and survival through infrastructure that works By an engineer let off-leash
- **Proposed** (149):

```yaml
description: "Restoring dignity and survival in the Middle East through infrastructure that works: repair and protect the water it already has before building new."
```

### water/part-02-last-mile

- **File:** `published/water-series/part-02-last-mile/water-doctrine-part-02-last-mile.md`
- **Now** (50, from the first paragraph): Dignity begins at the tap, not the treatment plant
- **Proposed** (149):

```yaml
description: "Dignity begins at the tap, not the treatment plant. A pilot plan for the last mile: homes in Yemen, Iraq and Jordan still waiting for a reliable tap."
```

### water/part-04-watersheds

- **File:** `published/water-series/part-04-watersheds/water-doctrine-part-04-watersheds.md`
- **Now** (63, from the first paragraph): Geopolitical realities impacting water and plumbing reliability
- **Proposed** (146):

```yaml
description: "Cross-border rivers decide how much water reaches homes from the Middle East to South Asia. Five disputes, their common dynamic and what to build."
```

### water/part-06-velocity

- **File:** `published/water-series/part-06-velocity/water-doctrine-part-06-velocity.md`
- **Now** (71, from the first paragraph): Stress-testing allocation logic under real-world deployment constraints
- **Proposed** (151):

```yaml
description: "In water infrastructure, time is a physical constraint. A perfect plan that takes 36 months is often less effective than a smaller one that starts now."
```

### water/part-09-corridors

- **File:** `published/water-series/part-09-corridors/water-doctrine-part-09-corridors.md`
- **Now** (60, from the first paragraph): Part IX: The Global Water–Energy–Transport Corridors (GWETC)
- **Proposed** (133):

```yaml
description: "Five revenue streams, one right-of-way: water, gas, rail, power and communications in a single corridor, where water pays for itself."
```

### water/part-10-gwetc-execution

- **File:** `published/water-series/part-10-gwetc-execution/water-doctrine-part-10-gwetc-execution.md`
- **Now** (57, from the first paragraph): Part X: The GWETC — How It's Governed and Where It Starts
- **Proposed** (149):

```yaml
description: "How a shared corridor for water, gas, power, rail and communications is governed, why it starts in Jordan, and what four existing corridors teach us."
```
