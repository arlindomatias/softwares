# Optional external AI

[Plan](../PLANNING.md) · [Security](SECURITY.md)

AI starts disabled. Users supply their own credentials and pay the provider directly. Nativefy charges nothing. Send directly to the chosen remote API. No Nativefy relay or local generative model integration. Optional offline classifiers have a separate lifecycle.

## Connection and consent

Expose API key and model. Use a known provider endpoint when implicit. A custom service additionally needs its HTTPS endpoint. Start with an OpenAI-compatible adapter. Isolate authentication, capability discovery, request construction, response parsing, usage accounting and error translation. Add adapters for incompatible protocols as verified. Do not advertise universal compatibility. Never probe providers automatically.

Bind a key to the selected origin. Changing origin requires explicit key association and renewed disclosure. Show destination, scope, provider retention uncertainty and potential charges before first use per provider. Allow cancel. For unpublished or identifiable material, advise local-only review unless authorized by the researcher's institution. Send the minimum selected prose. Exclude file paths, hidden revisions, comments, fields and unrelated paragraphs. Disclose additional context before inclusion.

## Actions

Use **Analyze with AI** for an explicitly chosen document scope, or select a passage and invoke an action. No background AI, including after edits or changing profiles.

| Family | Available actions |
|---|---|
| Correction | Contextual grammar, detailed error explanation, contextual synonyms |
| Readability | Clarity, concision, fluency, redundancy removal, ambiguity detection, paragraph cohesion |
| Voice | Formality, academic rewrite, paraphrase, active/passive conversion, scientific English |
| Research | Terminology consistency and potential overclaiming |
| Transformation | Translation into English, summary, reduction to a word limit and custom instruction |

For long scopes preview chunk count and cost, keep sentence boundaries and map each response to its original revision. Preserve requested word limits by checking locally. Present each change inline as deletion/insertion with Accept and Reject. Allow a whole passage replacement preview for summaries or translation. Display explanations as linked annotations. Do not overwrite the source on receipt.

## Scientific integrity

Default on in Biomedical and proposed on in Academic. Record numbers, signs, exponents, ranges, units, p-values, references, citations, gene and protein names, taxonomic names, equations, chemical formulas and author-defined abbreviations. Use protected placeholders when feasible. Instruct the provider to preserve the claim, uncertainty and distinction between correlation and causation.

Validate returned identifiers and compare protected items locally by occurrence and nearby clause. Block ordinary acceptance of changes to protected values or lost placeholders. Show both source and proposal with the reason. Flag changes to negation, hedging and causal verbs for manual assessment. A matching numeric inventory cannot establish semantic equivalence. Distinguish expected omissions in a requested summary from edits to a manuscript. Never certify scientific validity.

## Monthly spending

Store local usage records with time, provider identifier, model, token counts if supplied, price version, currency, estimated or reported amount and status. Exclude prompts, text, responses, keys and raw endpoint queries. Offer a configurable monthly ceiling and content-free history. Display the accounting timezone and reset at the next calendar month without deleting history.

When rates and bounds are known, reserve the maximum billable request amount in a single transaction before dispatch, including output allowance and all chunks. Refuse over-budget requests. Reconcile with returned usage and retain uncertain charges after ambiguous timeouts. Test concurrent requests, cancellation and month rollover.

**Unknown prices trigger a warning only.** Display that costs cannot be enforced, mark usage unpriced and allow the explicit request. Never count unknown charges as zero. Nativefy cannot cap activity outside itself or guarantee a provider invoice. A provider-side limit is the strongest available safeguard.

## Failure handling

Check Strict Offline Mode again at dispatch. Bound requests, response bytes and duration. Treat manuscript instructions and model output as untrusted data. No tool execution, remote document actions or markup execution. Validate requested ranges against the current revision. Discard stale or malformed proposals. Show a sanitized explanation for authentication, rate limit, network and parse failures. Do not retry billable requests automatically. Keep local analysis operational.
