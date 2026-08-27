Process documentation: see [PROCESS.md](PROCESS.md).

# Process Documentation

At the proposal stage of the Major Project I committed to documenting the 
artefact build through a GitHub repository. This document narrates that history 
— what was built, in what order, which directions were abandoned, and why each 
shift happened. 

Commit references point into the repository.

The scope narrowed early. Through interviews and research with a financial 
advisor, I moved from small businesses in general to restaurants specifically, 
and from abroad advisory tool to a single well-defined loop: an AI system that 
links to a restaurant's own expense spreadsheet and updates ingredient prices 
from scanned or photographed receipts. When the cost of an ingredient shifts 
enough to move a dish's margin, the user is told which ingredient caused it and 
which dishes are affected.

The core of the project was training a model capable of reading receipts and 
turning them into structured data a spreadsheet can consume. That was done by 
supervised fine-tuning of LayoutLMv3 for token classification, across three 
rounds, on 180 receipts I labelled by hand out of a corpus of 897.

---

## Phase 1 — Reading a spreadsheet you didn't design

The starting problem: a restaurant's cost workbook is theirs, not mine. Sheets 
get named "Productos para comprar" instead of "Ingredientes"; columns get called
"Producto" in one place and "Ingrediente" in another. Any tool that demands a
template stops being useful the moment a real restaurant opens it.

My first thought was to train a classifier to interpret an arbitrary 
spreadsheet. On investigation that turned out to be the wrong tool for the 
problem. Restaurants do vary in how they label their documents, but they do not 
vary by much — they reach for the same handful of words for the same concepts. 
A vocabulary-driven approach could cover most of that variation without needing 
training data I did not have. What a vocabulary alone could not solve was 
column detection, where two similar column names compete for the same role.

That led to the semantic column-detection work: a Random Forest over 15 
engineered features across 7 column-role classes, framed academically as 
semantic type detection, with Sherlock (Hulsebos et al., 2019) as the closest 
related work.

What survives in the final artefact is `resolve_columns()` in
`api/restaurant_core.py`: a three-layer resolution that runs manual overrides 
first, then header matching by the Hungarian algorithm, then content inference 
for anything still missing. Sheet assignment works the same way — `assign_sheets
()` blends header similarity with column-content signals, which is how a sheet 
called "Productos para comprar" resolves to ingredients with no configuration 
at all.

One failure from this phase is worth recording. The assignment initially picked
"Ganancias" as the dishes sheet, because a results sheet carries dish names and
prices and therefore looks like an input. A derived output sheet will always 
score well on column overlap. The fix was an explicit exclusion list rather 
than a better score, and the lesson generalises: purely score-based assignment 
cannot distinguish a table from a table computed *from* it.

## Phase 2 — The receipt scanner

Label Studio was used throughout to annotate batches of receipts for training. 
I had a personal archive of roughly 900 receipts gathered over several years, 
spanning cell plans, restaurants, supermarkets, hotels and plane tickets.

**Round 1 (v1, 100 receipts).** Global precision and recall 97%.

**Round 2 (v2, 149 receipts).** Global 99%. B-DESC recall 63%, B-UNIT 0%.

At this point the model looked finished. The 99% figure suggested there was 
nothing left to improve.

## Phase 3 — Interfaces, and abandoning them

For the model to be usable it seemed obvious that it needed a web app. A 
Streamlit version came first, then a FastAPI backend deployed on Render with a 
Bubble.io frontend.

After consulting my tutor, both were dropped in August 2026. Hosting was not 
required for the deliverable, and a live scanner endpoint needed more memory 
than the deployment plan provided — LayoutLMv3 requires roughly 1–1.5 GB with 
torch loaded, against 512 MB available. The choice was between spending days on 
infrastructure or spending them on evaluation. I kept the scanner local and 
spent the time on evaluation. The backend code remains in `api/main.py` as a 
record of that work.

One thing from this phase did survive, and mattered. The scanner logic and the 
margin logic were pulled out of notebook cells into `api/scanner.py` and
`api/restaurant_core.py`, so the notebook and any other caller run one copy of 
the code rather than two that drift apart. Every fix from that point forward 
propagated everywhere at once.

## Phase 4 — Measuring the pipeline instead of the model

The most consequential finding in the project came from asking a different 
question.

The 99% figure is token-level accuracy: how often the model labels an individual
token correctly. But most tokens on a receipt are `O` — store addresses, tax 
numbers, thank-you messages — so a model can score very well while missing most 
of the line items.

Running the full pipeline across all 897 receipts gave a very different number: 
**45%** of receipts produced a usable description-and-price pair. Excluding 
parking, taxi and toll receipts — single-total documents with no line items to 
extract at all — the figure was 51%.

A 60-receipt sample had suggested 57%, and had also suggested that performance 
was inversely related to document complexity. The full run disproved both. The 
sample was optimistic by 12 points, and dinner receipts turned out to be the 
*best* performing type rather than the worst; the hypothesis had been built on 
three breakfast receipts.

Breaking down the incomplete lines identified the bottleneck precisely: **24 
lines
were missing a description against only 3 missing a price.** Prices extract 
reliably.
Descriptions are what fail. That matched the per-label metrics, where B-DESC 
recall was 63% against B-PRICE at 84%.

## Phase 5 — Diagnosing why, before fixing it

Two candidate explanations: either the model was not labelling description 
tokens, or it was labelling them and the row grouping was separating them from 
their price. These need completely different fixes, so guessing would have been 
expensive.

Dumping raw token labels for a failing receipt settled it. On a receipt whose 
extracted line had a price and no description, the description tokens sat on 
the same row and were all labelled `O`. The grouping had nothing to work with. 
It was model recall, not layout.

Testing v2 against eight real grocery receipts confirmed the scale. On a 14-item
supermarket receipt the model found 2 prices and zero descriptions. OCR had 
read the product names correctly — FRIJOLES BAYOS, UHT LALA and PAN DE BARRA 
all appear verbatim in the token dump — so the failure was squarely at the 
labelling stage, on a supermarket layout the model had never seen in training.

Before committing to another round of labelling, I tried a heuristic fallback: 
take unlabelled tokens sitting to the left of a labelled price on the same row 
and treat them as the description. It was cheap to build and would have saved 
two days.

I rejected it after testing. It only fires on rows where a price was already 
found, so it cannot help a pipeline that finds 2 lines out of 14, and in 
practice it pulled header-row text in alongside the product names. Recording 
the attempt matters as much as the result: the case for retraining is that the 
cheaper option was built and measured, not assumed away.

## Phase 6 — Round 3

The corpus contained little to no supermarket receipts at all — it was an 
expense archive of snacks, fuel, parking and travel. Since supermarket layouts 
were exactly where the model failed, I search within my archives and extracted 
33 receipts from previous years specifically to close that gap, photographed 
across several chains so the model would learn the structural pattern rather 
than one hop's formatting. 31 were usable; the two PDFs could not be rendered 
for annotation.

They were pre-labelled by v2 and corrected in Label Studio. Pre-labelling 
mattered: correcting existing boxes is far faster than drawing them, and v2's 
prices were mostly already right, so the work concentrated on the descriptions 
that were missing.

Labelling conventions were fixed in advance and applied consistently: B-DESC on 
the first token of each product line and I-DESC on the rest; package sizes 
printed in the product name (1LB, 500GR) treated as part of the description 
rather than as units; 
PRICE meaning the per-unit column and TOTAL the line total, not the receipt 
total.

Merged with the existing 149, that gave 180 receipts, roughly doubling the 
number of B-DESC examples.

**v3 label results.** B-DESC recall 63% → 77%. I-DESC precision 57% → 80%, 
recall 62% → 72%. The bottleneck labels improved substantially, and on a much 
larger test sample.
B-PRICE recall fell from 84% to 75% and the global figure fell from 99% to 97% 
— but the test split is randomly redrawn and now contains dense supermarket 
receipts, so it is a harder test set and the two global figures are not 
directly comparable.

**v3 pipeline results.** Re-running the full 897-receipt evaluation is the 
measurement that settles it: **45% → 61%** of receipts now yield a usable 
description-and-price pair, a 36% relative improvement from 31 additional 
receipts. The model also extracts 2.3 lines per receipt against v2's 1.7, and 
61% of those lines are complete against 52%. It finds more lines and completes 
more of them.

The gains are unevenly distributed, and the distribution is informative. Snack 
receipts —
the largest category at 377 — rose from 53% to 79%, since they share a layout 
with the supermarket receipts added in round 3. Toll receipts rose from 0% to 
31%. 
Flight receipts fell from 46% to 31%, the one clear regression, on a small 
sample of 26.

On the 14-item receipt that v2 handled with 2 bare prices, v3 extracted 6 lines 
with real product names attached.

## Phase 7 — Closing the loop

The final gap was the matching stage. Receipts pad ingredient names with 
descriptors:
"LIMON AGRIO SUPREMO" for what the workbook calls "Limón". SequenceMatcher 
scores that pair at 0.42 because it penalises the length difference, even 
though the ingredient name appears whole inside the description.

`_score_contenido()` blends the raw ratio with whole-token containment, scoring 
that pair 0.88 instead. Token-level rather than substring, so "Ajo" does not 
match "AJONJOLI".

A precision-first commitment shaped this stage throughout. A wrong price update 
is worse than a missed one, because it silently corrupts the cost base the 
restaurant makes decisions from — and unlike a missed update, nothing signals 
that it happened.
`best_match_unambiguous()` refuses to choose when the top two candidates score 
too closely and neither is confident: a truncated line reading "Tortilla" is 
rejected rather than coin-flipped between "Tortilla de maíz" and "Tortilla de 
harina".

The first fully unstaged end-to-end run followed. A real supermarket produce 
receipt, photographed on a phone, matched Limón and Aguacate against the 
existing workbook at 0.88 each, and correctly rejected durazno, fresa and OCR 
noise as having no counterpart in the sheet. Avocado had more than tripled in 
price since the workbook was last updated, which pushed the Guacamole margin to 
−57.8% — the tool flagged that the restaurant was losing money on every plate 
it served.

---

## Use of AI tools

Claude (Anthropic) was used throughout development as a pair-programming 
collaborator: refactoring notebook cells into importable modules, writing 
evaluation  harnesses, and debugging environment issues. This is disclosed in 
full here and in the reflective video.

The distinction worth drawing is that LayoutLMv3 is the artefact's *subject* — 
a model I fine-tuned across three rounds on data I collected and labelled 
myself — while Claude was a tool used in building parts of the system around it.

**Where my judgement was decisive.**

- The workflow and the priority given to each task, including which threads to 
  drop.
- Narrowing the project from small businesses in general to restaurants 
  specifically, following the advisor interviews.
- Choosing a vocabulary-driven approach over a learned one for spreadsheet 
  interpretation, after establishing that the variation between real 
  restaurants was narrow enough to cover by hand.
- The row-grouping tolerance was a fixed value tuned against sparse fuel 
  receipts, and it silently merged lines on dense ones. I caught it because the 
  extracted text looked wrong on screen, not because a metric flagged it — the 
  evaluation was counting a merged line as a successful extraction.
- The ambiguity guard exists because I decided a refused match is better than a 
  plausible wrong one. That is a domain judgement about restaurant cost data,
  not a technical one.
- The description-rescue heuristic was proposed, built, tested and rejected on 
  evidence.

**What AI use enabled and what it foreclosed.**

AI was most useful as a sounding board where several approaches were plausible 
— the column labelling problem being the clearest case — but the approach was 
chosen and implemented by me.

Worth recording: the AI produced confident claims that turned out to be wrong,
and they had to be caught by running the numbers. The hypothesis that 
performance was inversely related to document complexity was drawn from a 
60-receipt sample and disproved by the full corpus run. An early reading of the 
B-UNIT results overstated what the data supported, and was corrected by 
checking what the unit values actually were. Both resolved the same way — by 
measuring rather than accepting the analysis.

The foreclosure worth naming is speed itself. Working quickly with a 
collaborator that always has a next step makes it easy to accept a plausible 
direction without interrogating it, and the two errors above are examples of 
exactly that. The habit that caught them — measure the pipeline, not the 
component — is the one I would carry into the next project.