# Content rules

Pages that answer engines quote are written to be lifted out in pieces: a direct answer, then the detail, each part
true on its own and backed by a source. `answerable lint` checks the rules marked (lint).

1. **Answer first** (lint). The first two or three sentences answer the page's question directly, in about 40–60
   words. Then, if useful, an "In short" list of up to three takeaways.
2. **Headings are the questions people ask.** Each H2 can stand alone: a short direct answer as its first
   paragraph, then the detail. Don't make a reader scroll for the answer.
3. **Every outside number has a source** (lint). Link the primary source in the same sentence or the next, and list
   it under Sources with "checked YYYY-MM-DD". Prefer first-hand sources: standards, regulators, the vendor's own
   page. Vendor claims are labelled as vendor claims.
4. **No invented numbers.** Example numbers are labelled "example". If a topic has too little real evidence, write
   a shorter honest page rather than pad it.
5. **Write numbers people can read.** "About 1 in every 5 visits" with a source beats an unsourced "20%".
6. **Show dates** (lint). Published and Updated, as full dates. Change Updated only after a real edit, and add a
   one-line changelog at the end.
7. **Plain language** (lint). Sentence-case headings, paragraphs of one to three sentences, no hype words
   ("game-changer", "revolutionary", "seamless", "cutting-edge", "unlock"). Configure your own banned list.
8. **Tables for comparisons and checklists.** Engines lift tables. In a comparison, every competitor cell links to
   that competitor's own page with a visible check date; no quality claims; say who each option fits, including
   when a spreadsheet or doing nothing is enough.
9. **Formats.** A how-to is numbered steps, one action each, with what you need and what good looks like. A case
   study comes only from a real customer, with written approval for every name, number and photo.
10. **One entity sentence.** Describe your organisation and each product in one fixed sentence, word for word,
    everywhere (home page, About, schema, llms.txt, listings, profiles). Consistency helps engines tie mentions to
    one entity.
11. **Link the cluster.** Each page links its hub, its pillar page, one or two siblings and one relevant product or
    contact page. One call to action near the end.
12. **Schema matches the page.** Article or BlogPosting with `datePublished` and `dateModified`, plus
    BreadcrumbList. FAQPage only when the same questions are visible. No Review or AggregateRating until there are
    real, visible reviews.

## Before publishing

Answer first · sources linked with checked dates · numbers re-checked · dates right · schema valid and matching
the visible text · links to hub and pillar · sitemap `lastmod` updated · llms.txt updated if the page belongs in it ·
`answerable lint` clean · `answerable page <url>` clean after deploy.
