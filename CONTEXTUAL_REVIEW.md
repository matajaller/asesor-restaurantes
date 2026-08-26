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

---

## Document understanding and layout-aware models

**Xu, Y. et al. (2020) 'LayoutLM: Pre-training of Text and Layout for Document Image
Understanding', *KDD*.**

[Your annotation: what does LayoutLM contribute, and why does treating layout as a
first-class input matter for receipts specifically?]

**Huang, Y., Lv, T., Cui, L., Lu, Y. and Wei, F. (2022) 'LayoutLMv3: Pre-training for
Document AI with Unified Text and Image Masking', *Proceedings of the 30th ACM
International Conference on Multimedia*, pp. 4083–4091. doi:10.1145/3503161.3548112.**

The model fine-tuned in this project. LayoutLMv3 pre-trains a multimodal Transformer
with unified text and image masking, plus a word-patch alignment objective that
predicts whether the image patch corresponding to a text word has been masked.

[Your annotation: why did you choose v3 over v1 or v2? What did you learn from the
paper that shaped how you used it — the token classification head, the 0–1000 bounding
box normalisation, the 512-token limit?]

**Jaume, G., Ekenel, H.K. and Thiran, J.-P. (2019) 'FUNSD: A Dataset for Form
Understanding in Noisy Scanned Documents', *ICDARW*.**

[Your annotation: relevance of the "noisy scanned" framing to your own photographed
receipts, where rotation and uneven lighting caused row merging.]

**Hong, T. et al. (2022) 'BROS: A Pre-Trained Language Model Focusing on Text and
Layout for Better Key Information Extraction from Documents', *AAAI*.**

[Your annotation.]

---

## Receipt extraction as a defined task

**Huang, Z., Chen, K., He, J., Bai, X., Karatzas, D., Lu, S. and Jawahar, C.V. (2019)
'ICDAR2019 Competition on Scanned Receipt OCR and Information Extraction', *ICDAR*,
pp. 1516–1520.**

The closest published analogue to this project's task. SROIE established a
standardised dataset of 1000 scanned receipt images with annotations, across three
tasks: text localisation, OCR, and key information extraction. Each receipt carries
around four key text fields, such as goods name, unit price and total cost — closely
matching the DESC, PRICE and TOTAL labels used here.

Two findings from this paper directly informed how the artefact is evaluated and
designed.

**On evaluation.** SROIE's Task 3 protocol marks an extraction correct only if both
the content and the category match the ground truth, and ranks by F1 computed over
those field-level judgements. It does not score per token. This is the same distinction
this project arrived at independently: a token-level accuracy figure rewards a model
for correctly labelling the thousands of `O` tokens on a receipt, and can sit at 99%
while most line items go unextracted. The pipeline-level measurement used here — what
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

**Park, S. et al. (2019) 'CORD: A Consolidated Receipt Dataset for Post-OCR Parsing',
*Document Intelligence Workshop at NeurIPS*.**

[Your annotation: CORD is 1000 receipt images from Indonesian shops and restaurants —
closer to this project's domain than SROIE. Worth noting whether a public dataset could
have substituted for hand-labelling, and why it couldn't: Mexican receipts, Spanish
product names, and matching against a specific restaurant's ingredient list.]

---

## The alternative architecture not taken

**Kim, G. et al. (2022) 'OCR-free Document Understanding Transformer', *ECCV 2022*,
pp. 498–517.**

Donut removes the OCR stage entirely, mapping document images directly to structured
output. That is directly relevant to this project's principal failure mode. The
pipeline here runs OCR first and labels its output second, so an OCR error propagates
into the labelling stage with no way back — and the diagnosis in this project was that
descriptions fail far more often than prices, at the labelling stage rather than the
OCR stage.

[Your annotation: would an OCR-free approach have avoided the row-merging problem?
What would it have cost — training data, compute, the ability to inspect intermediate
output? The debugging in this project depended heavily on being able to dump OCR
tokens and model labels separately, which an end-to-end model would not permit.]

---

## Semantic type detection

**Hulsebos, M. et al. (2019) 'Sherlock: A Deep Learning Approach to Semantic Data Type
Detection', *KDD*.**

The closest related work to the spreadsheet-interpretation component. Sherlock treats
identifying the semantic type of a column as a learned classification problem.

[Your annotation: this shaped the Random Forest column-detection work. Why did the
final artefact use vocabulary matching and the Hungarian algorithm instead of a learned
classifier? The reasoning recorded in the process documentation is that variation
between real restaurants proved narrow enough to cover by hand, and that a learned
approach would have needed training data that did not exist.]

---

## The problem domain

The following sources informed the original framing and continue to motivate the
problem, though not the method.

**Hilary, G. and McLean, D. (2023) *Handbook of Financial Decision Making*. Edward
Elgar Publishing.**

[Your annotation: what does this contribute to justifying why cost visibility matters
to a small business?]

**Bayly-Castaneda, K. and Ramirez-Montoya, M.-S. (2025) 'Empowering Financial
Decision-Making With AI Agents: A Case Study on Critical Thinking Development', *IEEE
Revista Iberoamericana de Tecnologias del Aprendizaje*, 20, pp. 220–226.
doi:10.1109/RITA.2025.3600114.**

[Your annotation.]

**Silber, D., Hoffmann, A. and Belli, A. (2025) 'Embracing AI advisors for making
(complex) financial decisions: an experimental investigation of the role of a maximizing
decision-making style', *International Journal of Bank Marketing*.
doi:10.1108/ijbm-10-2024-0647.**

[Your annotation: relevant to the trust question — this artefact proposes price changes
and asks the user to confirm rather than writing silently. That design choice has a
literature behind it.]

**Deloitte (2024) *Leveraging AI for Financial Planning*. Available at:
https://www.deloitte.com/ch/en/services/consulting/perspectives/leveraging-ai-for-financial-planning.html**

[Your annotation, if retained.]

---

## What the reading changed

[Your section. Some threads worth drawing together:]

- [The evaluation insight — did SROIE confirm something you had already found, or would
  reading it earlier have saved you the detour?]
- [The hybrid architecture — did the SROIE results change your confidence in the
  vocabulary approach, or just justify it after the fact?]
- [What you would read first if starting again.]