# Contextual Review

An updated account of the literature and practice that informed this project. It is
not a repeat of the proposal's review: the project's direction changed substantially
during development, and this document records how the reading changed with it.

---

## How the context shifted

The proposal framed this project as an AI tool for financial decision-making, and the
reading behind it reflected that: commercial AI advisory products, the literature on
AI-assisted financial decisions, and general guidance on building data-driven systems.

Interviews with a financial advisor during the development stage narrowed the scope
sharply — from small businesses in general to restaurants specifically, and from broad
advisory output to a single measurable loop: read a receipt, update the ingredient
cost, recompute the margin, alert on the ones that moved.

That narrowing changed what counted as relevant literature. The question stopped being
"how should an AI advise on financial decisions" and became "how do you extract
structured line items from a photographed receipt reliably enough to write them into
someone's spreadsheet". The financial sources still motivate the problem — why a small
business needs current cost visibility at all — but they no longer inform the method.
The methodological literature is document AI: layout-aware language models, key
information extraction, and the evaluation of both.

Recording that shift honestly matters more than presenting a tidy bibliography. The
proposal's sources were appropriate to the proposal. They stopped being sufficient the
moment the artefact became a document-understanding system.

---

## Document understanding and layout-aware models

**Xu, Y., Li, M., Cui, L., Huang, S., Wei, F. and Zhou, M. (2020) 'LayoutLM:
Pre-training of Text and Layout for Document Image Understanding', *Proceedings of the
26th ACM SIGKDD International Conference on Knowledge Discovery & Data Mining*,
pp. 1192–1200. Available at: https://arxiv.org/abs/1912.13318**

This is the paper that established the family of models used here. Its contribution is
to treat spatial position as a first-class input rather than a preprocessing detail:
each token carries 2D positional embeddings derived from its bounding box, so where a
word sits on the page is part of what the model learns from.

That matters for receipts specifically. A receipt communicates through position — the
description sits left, the quantity centre, the price right — and a text-only model
reading the same tokens as a flat sequence loses exactly the signal that distinguishes
a unit price from a line total. The structure of the document is the information.

**Huang, Y., Lv, T., Cui, L., Lu, Y. and Wei, F. (2022) 'LayoutLMv3: Pre-training for
Document AI with Unified Text and Image Masking', *Proceedings of the 30th ACM
International Conference on Multimedia*, pp. 4083–4091. doi:10.1145/3503161.3548112.
Available at: https://arxiv.org/abs/2204.08387**

The model fine-tuned in this project. LayoutLMv3 pre-trains a multimodal Transformer
with unified text and image masking, plus a word-patch alignment objective that
predicts whether the image patch corresponding to a text word has been masked.

v3 was chosen over its predecessors for two practical reasons. It is the current
version of the family and reports the strongest results on the document understanding
benchmarks. And it represents document images as linear patches rather than requiring
a separate CNN visual backbone, which makes it lighter to fine-tune — a real constraint
when training runs on a laptop GPU with 6 GB of memory.

The model is used with a token classification head over 11 BIO labels, which is what
allows a receipt to be read as a sequence of typed spans rather than a block of text.

**Jaume, G., Ekenel, H.K. and Thiran, J.-P. (2019) 'FUNSD: A Dataset for Form
Understanding in Noisy Scanned Documents', *ICDARW*, vol. 2, pp. 1–6. Available at:
https://arxiv.org/abs/1905.13538**

FUNSD is useful here less as a resource than as a framing. Its premise is that document
understanding research had largely worked with clean documents, while real ones are
noisy — skewed, low-contrast, poorly scanned.

That describes this project's input exactly. The receipts are photographed on a phone
rather than scanned flat, and the resulting rotation is the direct cause of the
row-merging failure documented in the evaluation: when a receipt is slightly tilted,
tokens from adjacent rows overlap in vertical position and the grouping stage fuses
them. FUNSD makes clear that this is a known, general condition of the problem rather
than a defect in this particular dataset.

---

## Receipt extraction as a defined task

**Huang, Z., Chen, K., He, J., Bai, X., Karatzas, D., Lu, S. and Jawahar, C.V. (2019)
'ICDAR2019 Competition on Scanned Receipt OCR and Information Extraction', *ICDAR*,
pp. 1516–1520. Available at: https://arxiv.org/abs/2103.10213**

The closest published analogue to this project's task. SROIE established a standardised
dataset of 1000 scanned receipt images with annotations, across three tasks: text
localisation, OCR, and key information extraction. Each receipt carries around four key
text fields, such as goods name, unit price and total cost — closely matching the DESC,
PRICE and TOTAL labels used here.

Two findings from this paper directly informed how the artefact is evaluated and
designed.

**On evaluation.** SROIE's Task 3 protocol marks an extraction correct only if both the
content and the category match the ground truth, and ranks by F1 computed over those
field-level judgements. It does not score per token. This is the same distinction this
project arrived at independently: a token-level accuracy figure rewards a model for
correctly labelling the thousands of `O` tokens on a receipt, and can sit at 99% while
most line items go unextracted. The pipeline-level measurement used here — what
proportion of receipts yield a usable description-and-price pair — is an analogue of
SROIE's field-level scoring, applied to an unannotated corpus.

The two are not directly comparable, and the difference is worth stating. SROIE scores
against ground truth; this project's measure asks only whether a usable pair emerged,
which is a weaker claim. SROIE also targets four header-level fields, whereas this
project extracts repeated line items, where the number of correct answers per document
is itself unknown in advance.

**On architecture.** The three top-ranked Task 3 submissions all pair a learned
component with hand-built rules: the winning entry used a lexicon built from the
training set together with per-field regular expressions; the second combined an entity
detector with an RNN-based text classifier; the third used a BiGRU-CNN-CRF structure
with hand-designed constraint rules to correct outputs.

That precedent supports two decisions taken here that might otherwise look like
shortcuts. The vocabulary-driven approach to sheet and column identification is a
lexicon in the same sense as the winning SROIE entry's. The ambiguity guard in
`best_match_unambiguous()` — refusing a match when the top two candidates score too
closely — is a hand-written constraint over model output, the same shape of solution as
the third-ranked entry's correction rules.

The caveat is that this competition predates LayoutLM, so it reflects the state of the
art in 2019 rather than now. It is precedent for hybrid design, not proof that hybrid
design remains optimal.

---

## The alternative architecture not taken

**Kim, G. et al. (2022) 'OCR-free Document Understanding Transformer', *ECCV 2022*,
pp. 498–517. Available at: https://arxiv.org/abs/2111.15664**

Donut removes the OCR stage entirely, mapping document images directly to structured
output. That is directly relevant to this project's architecture, which runs OCR first
and labels its output second, so an OCR error propagates into the labelling stage with
no way back.

It is plausible that an OCR-free approach would have avoided the row-merging failure
altogether, since there would be no separate grouping stage to merge anything. That
possibility is worth stating rather than dismissing: it may well be the better
architecture for this task.

It was not pursued for two reasons. The first is cost — an end-to-end model of this
kind needs substantially more training data and compute than 180 hand-labelled receipts
on a single laptop GPU. The second is inspectability, and it mattered more than
expected. The central diagnosis in this project — that descriptions fail at the
labelling stage rather than at OCR — was only possible because the OCR tokens and the
model's labels could be dumped and compared separately. On an end-to-end model, a
missing description looks identical whether OCR failed, the model failed, or the
grouping failed. Being able to see between the stages is what made the failure
tractable.

---

## Semantic type detection

**Hulsebos, M. et al. (2019) 'Sherlock: A Deep Learning Approach to Semantic Data Type
Detection', *KDD*. Available at: https://arxiv.org/abs/1905.10688**

The closest related work to the spreadsheet-interpretation component. Sherlock treats
identifying the semantic type of a column as a learned classification problem, trained
over a large corpus of real tables.

This framing shaped the early Random Forest column-detection work in this project — 15
engineered features across 7 column-role classes. The approach was ultimately replaced
by vocabulary matching combined with the Hungarian algorithm, for a reason specific to
the domain rather than a fault in Sherlock's method. Sherlock's premise is a large
corpus of labelled tables to learn from; no such corpus of restaurant cost workbooks
exists, and building one was out of scope. Restaurants also proved to vary less than
expected in how they name things, reaching for the same handful of words for the same
concepts, so hand-written vocabulary covered most of the variation that a learned
classifier would have had to discover.

What the learned approach did contribute was the framing of column identification as an
*assignment* problem rather than a series of independent guesses — which is what the
Hungarian algorithm in `resolve_columns()` solves, and why two similarly-named columns
no longer compete for the same role.

---

## The problem domain

The following sources informed the original framing and continue to motivate the
problem, though not the method.

**Hilary, G. and McLean, D. (2023) *Handbook of Financial Decision Making*. Edward
Elgar Publishing.**

The relevant argument here is that decision quality depends on the quality and currency
of the information behind it, and that the information has to be thorough, detailed and
specific to be actionable.

This validated the premise of the artefact. A restaurant's cost workbook is usually
accurate on the day it is written and progressively less so afterwards, and nobody
notices because nothing signals the drift. A tool that lowers the cost of keeping that
information current is addressing a decision-quality problem, not just an
administrative one.

**Silber, D., Hoffmann, A. and Belli, A. (2025) 'Embracing AI advisors for making
(complex) financial decisions: an experimental investigation of the role of a maximizing
decision-making style', *International Journal of Bank Marketing*.
doi:10.1108/ijbm-10-2024-0647.**

Relevant to the trust question, and it shaped a concrete design decision. This artefact
proposes price changes and asks the user to confirm them rather than writing silently:
`/scan-receipt` returns proposals with confidence scores, and only an explicit
confirmation commits them. Combined with the precision-first matching rule — refuse an
ambiguous match rather than guess — the system is designed to be trusted because it
declines to act when uncertain, not because it claims to be always right.

---

## What the reading changed

The most consequential change came from SROIE, and it was a change of measurement
rather than method. Reading that its evaluation protocol scores extractions at the field
level rather than per token confirmed a distinction this project had already stumbled
into: 99% token-level accuracy coexisting with 45% of receipts yielding nothing usable.
Having the field's own benchmark draw the same line turned an uncomfortable anomaly into
a known property of the task. Reading it earlier would have saved the detour, and that is
worth recording as a lesson about sequencing — the benchmark literature for a task is
worth reading before building the evaluation, not after being confused by it.

The second change was architectural confidence. The SROIE results showed that the
strongest receipt-extraction systems of their generation all combined learned components
with hand-built lexicons and constraint rules. That did not change the design, which was
already hybrid, but it changed how defensible the design felt — from a compromise made
under data constraints to a pattern the field arrived at independently.

If starting again, the reading order would be reversed: benchmark and evaluation
literature first, model architecture second. The choice of LayoutLMv3 was
straightforward and could have been made from its abstract. The choice of what to
measure was the decision that actually determined what this project learned, and it was
made last.