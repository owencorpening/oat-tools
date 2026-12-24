# Blockiness scores, before and after the script fixes

Measured 2026-12-24 for [oat-tools #3](https://github.com/owencorpening/oat-tools/issues/3), on oat-content `main` at `060b3ff`. 84 articles: 24 in `published/`, 60 in `drafts/`.

## Summary

- **The old scores did mislead.** 43 of the 84 articles score lower now and none scores higher. The other 41 are unchanged.
- **Biggest moves:** The Difference Between a Genome and DNA (202 to 56, rank 2 to 30), They've Already Been Doing It (236 to 135), water Part II (182 to 90), The Sequencer in Your Doctor's Pocket (170 to 92), water Part XII (111 to 44) and water Part X (114 to 49).
- **Rework first, published:** They've Already Been Doing It (360 words of unbroken prose), then Skillsinator (319). They are the only two published articles over the 300-word line, and none is over the 800-word image-gap line. Both are in [oat-content #166](https://github.com/owencorpening/oat-content/issues/166).
- **Rework first, drafts:** nine are over 300 words. Water Part XI matters most, because it is being prepared for publishing: 329 words in its closing section and 1,683 words without an image. The worst scores are pipeline-lies (645 words), the Statesman op-ed (596; it's for a newspaper, so the line may not matter) and VC_over_time (420).
- **Just inside the line:** water Part II has a 294-word run. One more moved card would fail it.
- **Images:** 35 drafts have more than 800 words without an image.

"Old" is the script as first written (`404e8a7`), just before the fix. "New" is the script in the pull request that adds this file. Both read the same articles as they are today, so edits to the articles play no part. No saved list of old scores was found in the history or issues of oat-tools, oat-content or oat-standards; the only old figure is Part X's 124 to 71. Part X has been edited since, so it now goes from 114 to 49.

## Which script change moved what

| Commit | Change | Articles moved | Largest |
|---|---|---:|---|
| `c77cca7` | `<figure>` and `<img>` count as breaks | 34 | dna-and-genome -146, Part II -90, sequencer -78 |
| `f3603b8` | A bold label glued to its list is a list, not prose | 12 | decade_restoration -38, engineering_unleashed -36, Part X -30 |
| `e733ce3` | Substack's linked images count as images | 2 | Part IX -7, Part II -2 |
| `0314872` | `<details>` counts as a break | 6 | Part XII -67, They've Already -56, Part XIII -49, Part XI -31 |
| `c5feebd` | `--max-run` | 0 | |
| this pull request | HTML comments aren't prose; `<img` alone on its line is an image | 2 | VC_over_time -8, CNG Part 6 -1 |

## Checked by hand

The longest run was read, block by block, in ten articles that moved a lot or sit near a line (dna-and-genome, They've Already, Part II, the sequencer, Parts X to XIII, the CNG Manifesto, Skillsinator) and in the other eight failing drafts. Every run is prose a reader meets with nothing to break it, with two exceptions:

- **Counted wrongly, fixed here:** status notes and TODOs in HTML comments counted as prose, and one image in CNG Part 1 wasn't recognised. Every article was then searched for other blocks read wrongly; none was left.
- **Part XIII:** its longest run (151 words) is Owen's production notes, which are visible text in the draft. The score is right for the file, but it will change once they go.

A list neither breaks a run nor adds to it. So Part X's longest run (175 words) crosses a numbered list, as the script intends.

## Every article

FAIL is over 300 words of unbroken prose, or over 800 words without an image ([the SOP](https://github.com/owencorpening/oat-standards/blob/main/sops/guardrails/sop-pullquote-selection.md)). Equal scores share a rank.

| New rank | Old rank | New score | Old score | Longest prose run (300) | Longest image gap (800) | Article |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 3 | 195 | 200 | 645 **FAIL** | 2322 **FAIL** | `drafts/standalone/pipeline-lies.md` |
| 2 | 5 | 178 | 178 | 596 **FAIL** | 672 pass | `drafts/standalone/statesman-oped-water.md` |
| 3 | 7 | 150 | 158 | 420 **FAIL** | 409 pass | `drafts/standalone/VC_over_time.md` |
| 4 | 1 | 135 | 236 | 360 **FAIL** | 775 pass | `published/standalone/already-doing-it/already-doing-it.md` |
| 5 | 8 | 131 | 134 | 417 **FAIL** | 3054 **FAIL** | `drafts/water-series/yemen-water-runs-downhill/Yemen Arrange It So the Water Runs Downhill.md` |
| 6 | 10 | 106 | 121 | 376 **FAIL** | 2450 **FAIL** | `drafts/CNG/cng-part-06-california/cng-part-06-california.md` |
| 7 | 15 | 103 | 111 | 304 **FAIL** | 789 pass | `drafts/family-history/armand-bayou-protest.md` |
| 8 | 18 | 100 | 104 | 359 **FAIL** | 2540 **FAIL** | `drafts/standalone/medi-ai-hearing-context-aware-attenuation/medi-ai-hearing-context-aware-attenuation.md` |
| 9 | 21 | 98 | 98 | 288 pass | 743 pass | `drafts/family-history/childhood/the-garage-on-tanglewood.md` |
| 10 | 22 | 97 | 97 | 349 **FAIL** | 2091 **FAIL** | `drafts/conquestGenetics/article1/neanderthalAbsorptionParadox.md` |
| 11 | 17 | 95 | 106 | 283 pass | 799 pass | `drafts/family-history/christmasFinal.md` |
| 12 | 6 | 92 | 170 | 232 pass | 388 pass | `drafts/standalone/sequencer-in-your-doctors-pocket/sequencer-in-your-doctors-pocket.md` |
| 13 | 9 | 91 | 126 | 329 **FAIL** | 1683 **FAIL** | `drafts/water-series/part-11-institutional-architecture/water-doctrine-part-11-institutional-architecture.md` |
| 13 | 18 | 91 | 104 | 288 pass | 3159 **FAIL** | `drafts/water-series/aquifer-recalcitrant-story/aquifer-recalcitrant-story.md` |
| 15 | 4 | 90 | 182 | 294 pass | 625 pass | `published/water-series/part-02-last-mile/water-doctrine-part-02-last-mile.md` |
| 16 | 22 | 88 | 97 | 319 **FAIL** | 486 pass | `published/standalone/skillsinator-in-a-day/skillsinator-in-a-day.md` |
| 17 | 27 | 84 | 84 | 298 pass | 2374 **FAIL** | `drafts/water-series/implementations/arabian-peninsula/water-arabian-peninsula-gcc-railway.md` |
| 18 | 29 | 82 | 82 | 298 pass | 1146 **FAIL** | `drafts/water-series/implementations/mexico-aquifer/water-mexico-aquifer-part-02-four-leg-stool.md` |
| 19 | 24 | 76 | 96 | 276 pass | 705 pass | `published/water-series/part-04-watersheds/water-doctrine-part-04-watersheds.md` |
| 20 | 11 | 74 | 116 | 261 pass | 627 pass | `drafts/family-history/tomAndShirleyTokyo.md` |
| 20 | 20 | 74 | 100 | 255 pass | 255 pass | `published/standalone/universalCode/universalCode.md` |
| 22 | 31 | 72 | 74 | 254 pass | 1472 **FAIL** | `drafts/Engineered Adequacy/ever_wish_the_dot_was_notified.md` |
| 22 | 31 | 72 | 74 | 235 pass | 2563 **FAIL** | `drafts/water-series/aquifer-restoration-doctrine/aquifer-restoration-doctrine.md` |
| 24 | 11 | 71 | 116 | 254 pass | 761 pass | `published/CNG/CNG Manifesto.md` |
| 25 | 34 | 69 | 69 | 250 pass | 681 pass | `published/water-series/part-03-neutrality/water-doctrine-part-03-neutrality.md` |
| 26 | 13 | 66 | 114 | 228 pass | 768 pass | `drafts/water-series/dispatches/water-dispatch-one-year-at-a-time.md` |
| 27 | 36 | 64 | 64 | 224 pass | 999 **FAIL** | `drafts/CNG/cng-refinery-restructuring/cng-refinery-restructuring.md` |
| 27 | 36 | 64 | 64 | 230 pass | 419 pass | `published/water-series/part-01-foundation/water-doctrine-part-01-foundation.md` |
| 29 | 38 | 63 | 63 | 227 pass | 843 **FAIL** | `drafts/water-series/water-doctrine-appendix-b-flood.md` |
| 30 | 2 | 56 | 202 | 158 pass | 168 pass | `published/family-history/dna-and-genome.md` |
| 30 | 38 | 56 | 63 | 203 pass | 918 **FAIL** | `drafts/water-series/appendix-e-cyber-scada-doctrine.md` |
| 32 | 46 | 55 | 55 | 189 pass | 381 pass | `drafts/standalone/gemini-code-1783728800841.md` |
| 33 | 48 | 54 | 54 | 192 pass | 1401 **FAIL** | `drafts/standalone/medi-ai-liver-visual-screening/medi-ai-liver-visual-screening.md` |
| 33 | 48 | 54 | 54 | 197 pass | 484 pass | `published/water-series/part-05-triage/water-doctrine-part-05-triage.md` |
| 35 | 25 | 53 | 91 | 191 pass | 758 pass | `published/CNG/decade_restoration.md` |
| 35 | 43 | 53 | 57 | 188 pass | 1583 **FAIL** | `drafts/Engineered Adequacy/education_followup.md` |
| 37 | 33 | 52 | 71 | 163 pass | 1137 **FAIL** | `drafts/standalone/substack_article_draft.md` |
| 37 | 35 | 52 | 67 | 182 pass | 624 pass | `published/water-series/water-manifesto.md` |
| 37 | 42 | 52 | 58 | 182 pass | 992 **FAIL** | `drafts/standalone/the-forty-year-mistake.md` |
| 40 | 52 | 51 | 51 | 183 pass | 819 **FAIL** | `drafts/water-series/implementations/baja/water-baja-part-01-smr-barge.md` |
| 41 | 43 | 50 | 57 | 181 pass | 396 pass | `published/water-series/part-09-corridors/water-doctrine-part-09-corridors.md` |
| 41 | 50 | 50 | 53 | 180 pass | 684 pass | `published/water-series/water-doctrine-roadmap.md` |
| 41 | 53 | 50 | 50 | 174 pass | 960 **FAIL** | `drafts/standalone/lithospheric_blueprint.md` |
| 44 | 13 | 49 | 114 | 175 pass | 741 pass | `published/water-series/part-10-gwetc-execution/water-doctrine-part-10-gwetc-execution.md` |
| 44 | 54 | 49 | 49 | 174 pass | 1146 **FAIL** | `drafts/water-series/implementations/baja/water-baja-part-06-regional-architecture.md` |
| 46 | 55 | 48 | 48 | 173 pass | 844 **FAIL** | `drafts/water-series/implementations/baja/water-baja-part-04-rail-gauge.md` |
| 47 | 28 | 47 | 83 | 159 pass | 366 pass | `drafts/Engineered Adequacy/The_Year_America_Breathed_Again.md` |
| 47 | 57 | 47 | 47 | 166 pass | 1145 **FAIL** | `drafts/water-series/implementations/mexico-aquifer/water-mexico-aquifer-part-01-foundation.md` |
| 49 | 58 | 45 | 45 | 43 pass | 150 pass | `drafts/standalone/Exciting Advances.md` |
| 50 | 15 | 44 | 111 | 151 pass | 1437 **FAIL** | `drafts/water-series/part-12-geophysical-baseline/water-doctrine-part-12-geophysical-baseline.md` |
| 51 | 59 | 43 | 43 | 153 pass | 692 pass | `published/water-series/part-06-velocity/water-doctrine-part-06-velocity.md` |
| 52 | 25 | 42 | 91 | 151 pass | 852 **FAIL** | `drafts/water-series/part-13-capstone.md` |
| 52 | 30 | 42 | 78 | 145 pass | 1718 **FAIL** | `drafts/Engineered Adequacy/engineering_unleashed.md` |
| 54 | 50 | 41 | 53 | 147 pass | 1238 **FAIL** | `drafts/water-series/implementations/vlcc/water-vlcc-first-responder.md` |
| 54 | 61 | 41 | 41 | 146 pass | 715 pass | `drafts/water-series/implementations/baja/water-baja-part-02-cedros-terminal.md` |
| 54 | 61 | 41 | 41 | 147 pass | 871 **FAIL** | `drafts/water-series/implementations/baja/water-baja-part-05-pipeline-aquifer.md` |
| 57 | 63 | 40 | 40 | 139 pass | 890 **FAIL** | `drafts/standalone/Neanderthal won the battles but lost the Genome.md` |
| 58 | 46 | 39 | 55 | 139 pass | 659 pass | `published/standalone/image-attribution-bookmarklet.md` |
| 58 | 64 | 39 | 39 | 139 pass | 586 pass | `drafts/Engineered Adequacy/Stabilization.md` |
| 60 | 60 | 37 | 42 | 133 pass | 1022 **FAIL** | `drafts/standalone/distributed-solar-energy-strategy.md` |
| 61 | 40 | 35 | 62 | 123 pass | 991 **FAIL** | `drafts/CNG/cng_conversion_analysis.md` |
| 61 | 41 | 35 | 61 | 121 pass | 2861 **FAIL** | `drafts/Engineered Adequacy/refinery_part1.md` |
| 61 | 66 | 35 | 35 | 126 pass | 765 pass | `drafts/water-series/water-doctrine-appendix-a-sidc-ger.md` |
| 64 | 55 | 34 | 48 | 111 pass | 376 pass | `drafts/standalone/sop-is-the-program/sop-is-the-program.md` |
| 65 | 45 | 33 | 56 | 117 pass | 5216 **FAIL** | `drafts/CNG/The Refinery Restructuring Plan.md` |
| 65 | 67 | 33 | 33 | 117 pass | 722 pass | `published/CNG/CNG_Conversion_Nobody_Talking_About.md` |
| 65 | 67 | 33 | 33 | 119 pass | 587 pass | `published/water-series/part-08-mobilization/water-doctrine-part-08-mobilization.md` |
| 68 | 69 | 32 | 32 | 114 pass | 521 pass | `drafts/standalone/Neanderthal Extinction.md` |
| 68 | 69 | 32 | 32 | 115 pass | 711 pass | `published/CNG/charity_carwash_collapse.md` |
| 70 | 71 | 31 | 31 | 101 pass | 774 pass | `published/CNG/CNG_Sequel_Ultimate_Geopolitical_Shield.md` |
| 71 | 65 | 29 | 36 | 102 pass | 829 **FAIL** | `drafts/water-series/implementations/baja/water-baja-part-03-truck-distribution.md` |
| 71 | 72 | 29 | 29 | 104 pass | 1317 **FAIL** | `drafts/CNG/cng_full_doc.md` |
| 71 | 72 | 29 | 29 | 101 pass | 256 pass | `drafts/family-history/thereWentTheNeighborhood.md` |
| 74 | 74 | 27 | 27 | 94 pass | 360 pass | `drafts/standalone/youtube reality filter.md` |
| 75 | 75 | 24 | 24 | 80 pass | 367 pass | `drafts/Engineered Adequacy/Doctrine of Engineered Adequacy.md` |
| 75 | 75 | 24 | 24 | 84 pass | 218 pass | `drafts/family-history/graniteFallsDidntHold.md` |
| 77 | 77 | 22 | 22 | 77 pass | 356 pass | `drafts/standalone/siberia-governance.md` |
| 78 | 77 | 21 | 22 | 76 pass | 513 pass | `published/water-series/part-07-surge/water-doctrine-part-07-surge.md` |
| 78 | 79 | 21 | 21 | 71 pass | 463 pass | `drafts/standalone/siberia-transformation.md` |
| 80 | 80 | 15 | 15 | 52 pass | 792 pass | `drafts/standalone/diagnosticDoctrine/diagnosticDoctrine.md` |
| 81 | 81 | 13 | 13 | 45 pass | 375 pass | `published/water-series/water-doctrine-index.md` |
| 82 | 82 | 11 | 11 | 36 pass | 262 pass | `drafts/CNG/CNG_Trade_Policy_Rec.md` |
| 82 | 82 | 11 | 11 | 36 pass | 460 pass | `published/standalone/coding-1989/tech_disappeared_final.md` |
| 84 | 84 | 1 | 1 | 0 pass | 413 pass | `drafts/water-series/implementations/haiti/water-haiti-rescue.md` |

## Run it again

The articles scored are listed in [`blockiness-rescore-files.txt`](blockiness-rescore-files.txt). From the oat-tools folder, with oat-content at `060b3ff`:

```bash
# The table above
node tools/blockiness/compare-scores.js 404e8a7 docs/blockiness-rescore-files.txt ~/dev/oat-content

# Pass or fail on each line, for today's published articles
npm run report:blockiness -- ~/dev/oat-content/published --max-run=300
npm run report:blockiness -- ~/dev/oat-content/published --image-gaps --limit=800
```

The last two also score the snapshots, carousels and LinkedIn posts left out here. `--classify-lists` wasn't used.

## Left out

184 of the 268 Markdown files in the two folders:

- **102:** `_archive/`, `_as-published/`, `*-as-live.md` snapshots, carousels and LinkedIn posts.
- **32 stubs, outlines, concept notes and project plans.** That includes the healthcare personnel piece (`oat-personnel-pipeline-stub.md`), which still has outline-only sections.
- **22 `header-*.md` files:** the text for header images.
- **17 repo and working files:** READMEs, setup notes, pull quote lists, channel scripts, the Baja index and teaser, the Engagement Plan, and the two system architecture diagrams.
- **10 research, reference and data files.**
- **1 exact copy:** `Engineered Adequacy/refinery_restructuring.md` is the same file as `CNG/The Refinery Restructuring Plan.md`.
