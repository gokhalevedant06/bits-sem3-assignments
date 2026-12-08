# Assignment 1A Starter Pack — Variant 5: IT Helpdesk

## Recommended variant
**Variant 5 — IT Helpdesk & Incident Resolution Bot** is the recommended option. It has practical enterprise value, abundant public documentation, concrete troubleshooting workflows, and straightforward qualitative evaluation. This starter pack uses Ubuntu Server/Linux topics so that commands can be verified against official documentation.

## What is included
- `IT_Helpdesk_CPT_QLoRA.ipynb` — end-to-end notebook for extraction, cleaning, tokenization, CPT, perplexity, forgetting checks, QLoRA, and comparison.
- `instruction_dataset.jsonl` — 48 starter instruction/response pairs, with exactly two keys per record.
- `instruction_dataset_train.jsonl` — 38 records for training (pre-generated deterministic split).
- `instruction_dataset_eval.jsonl` — 10 records for evaluation.
- `dataset_metadata.csv` — topic/source mapping for the 48 examples.
- `seed_corpus/` — 8 short, paraphrased reference notes derived from the official sources in `dataset_sources.md`.
- `raw_pdfs/` — put your collected official source PDFs here.
- `outputs/`, `extracted_text/`, and `domain_corpus/` — notebook output folders.

## Important academic note
The seed corpus and 48 pairs are starter assets, not a substitute for your own PDF collection and extraction. The notebook extracts each PDF page-by-page, combines the extracted text with the seed notes, cleans the combined corpus, and writes `domain_corpus/*.txt`. For the final report, collect a larger set of official PDFs, keep the source documents, and rerun the notebook. The supplied seed corpus is deliberately small and only sufficient to test the pipeline.

Do not claim that the seed notes were PDF-extracted. Do not invent training results: run CPT/QLoRA on your chosen GPU and report the actual loss curves, perplexity, and model outputs.

## Run instructions
1. Extract this ZIP and open the project folder in Google Colab or a Linux Jupyter environment.
2. Add official domain PDFs to `raw_pdfs/`.
3. Run the notebook from top to bottom.
4. For a T4, keep FP16 enabled (the notebook auto-detects this), use the default 0.5B model, and start with `SEQ_LEN=512`.
5. The default `CPT_MAX_STEPS=30` is a smoke-test budget for the tiny starter corpus. After adding more PDFs, increase CPT steps based on corpus size and GPU memory; monitor the loss curve for instability.
6. If memory permits, increase the sequence length and/or choose a larger model only after testing a small run.
7. After execution, review the evaluation tables and export the notebook to HTML.

## Model and adapter choices
- Model: `Qwen/Qwen2.5-0.5B-Instruct` (same tokenizer throughout). Its model card reports 0.49B parameters, 24 layers, and a built-in chat template.
- CPT: full-model causal language-model training on packed domain tokens.
- QLoRA: Balanced Adapter B from the assignment — rank 16, alpha 32, target modules `q_proj` and `v_proj`.
- Compute: FP16 on T4; BF16 only when the detected GPU supports it.

## Suggested domain source expansion
Prioritize the Ubuntu Server areas in `dataset_sources.md` first. Then add relevant Red Hat, Microsoft Learn, and ServiceNow public docs to broaden the corpus beyond Ubuntu. Prefer official vendor docs, avoid duplicate versions, and record document title, version/release, URL, and retrieval date in your report.

## Dataset provenance
Instruction responses are manually curated and paraphrased from public documentation concepts. They are not generated from live production tickets and do not contain organisation-specific SOPs. Check commands and security-sensitive steps against the source version you actually collect before submission.
