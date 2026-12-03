# Cirvanna model mechanism-transfer dossier — 3 December 2026

- **Status:** Research synthesis; no model selected or promoted
- **Scope:** Existing Virtual Twin, Virtual Try-On, Click It and Look It capabilities only
- **Architecture policy:** No new product surface, service boundary or production model replacement is proposed
- **Governing protocol:** [AI model competition and logic transfer](ai-model-competition-and-logic-transfer.md)
- **Benchmark dependency:** [Issue #270](https://github.com/cirvannaco-png/Cirvanna-demo/issues/270)
- **Baseline reviewed:** `main` at `39cf322024b649ee370eadf064a5e6270a018332`

This dossier records what is technically distinctive in candidate models, which Cirvanna weakness each mechanism might address, and the proof required before any transfer. Public model-card claims are hypotheses, not Cirvanna evidence.

## 1. Executive decision

1. **Do not replace the current FASHN VTON 1.5 worker.** Its pixel-space MMDiT design is directly relevant to garment detail, but the complete inference stack, especially parser and pose dependencies, must be qualified and exercised on a real GPU.
2. **Prioritize the existing FashionCLIP vs Marqo FashionCLIP vs Marqo FashionSigLIP benchmark.** The runner, immutable model revisions, evaluator, CPU lock and data-rights gates already exist on main. The matched run is blocked by approved data, human qrels and compute—not by a missing benchmark framework.
3. **Evaluate Leffa's attention-flow regularization as a research challenger for garment-detail preservation.** Do not import its weights or preprocessing stack until every checkpoint, parser, pose, dataset and dependency term is cleared.
4. **Continue the existing SAM 3D Body spike only as a research geometry candidate.** It is not a calibrated measurement system, persistent Twin or fit predictor.
5. **Use TRELLIS.2 only as an optional asset-representation experiment.** Its O-Voxel/PBR pipeline may help textured garment/product assets, but it does not solve human anatomical reconstruction or fit.
6. **For Click It and Look It, separate retrieval, extraction, composition and policy.** A generated image is not proof of product identity, fit, consent, masking or publication authority.
7. **Do not add a standalone video-generation system.** Video generation is outside the current product acceptance scope and does not close a present blocker.

## 2. Candidate mechanisms and transfer hypotheses

### 2.1 Virtual Twin — body geometry, appearance and rendering

| Candidate | Mechanism worth understanding | Possible Cirvanna use | Limitation / gate |
|---|---|---|---|
| [SAM 3D Body](https://github.com/facebookresearch/sam-3d-body) | Promptable single-image human mesh recovery using Momentum Human Rig (MHR), decoupling skeletal structure and surface shape; accepts optional keypoint/mask prompts | Improve the geometry-reconstruction stage and occlusion handling in the already-existing Twin spike | SAM License applies to code and weights; legal review required. Single-view reconstruction is not calibrated scale, anatomical validation, measurements or fit accuracy |
| [SMPL-X](https://github.com/vchoutas/smplx) | Parametric body/hand/face representation with pose and shape parameters | Understand rig/parameter separation and compatibility tests | Existing candidate register marks licence as non-commercial research; no commercial use absent a separate grant |
| [TRELLIS.2](https://github.com/microsoft/TRELLIS.2) | 4B model; sparse 3D VAE and O-Voxel representation for arbitrary topology and PBR surface attributes (base colour, roughness, metallic, opacity) | Explore high-quality textured product/garment assets or reference geometry that can be rendered consistently | MIT repository licence, but dependency licences are separate. Upstream reports H100/A100-class testing and at least 24 GB GPU memory. It is not a human-body measurement or fit model |
| [Blender](https://github.com/blender/blender) | Deterministic mesh, material, rig, cloth and camera rendering | Validate repeatable Twin/garment renders and asset integrity | GPL distribution obligations must be assessed if embedding/distributing Blender components; using Blender as a separate rendering tool is a different integration pattern |

**Transfer hypothesis:** Keep geometry, physical scale, appearance and rendering as separate validation dimensions. A visually plausible mesh must never be promoted as a calibrated Twin. TRELLIS.2 may improve surface assets, but should not be used to fabricate missing anatomy or measurements.

### 2.2 Virtual Try-On — preserve garment identity

| Candidate | Mechanism worth understanding | Possible Cirvanna use | Limitation / gate |
|---|---|---|---|
| [FASHN VTON 1.5](https://github.com/fashn-AI/fashn-vton-1.5) | MMDiT, direct pixel-space generation with 12×12 patch embedding; maskless inference; model-worn and flat-lay garment inputs | Existing primary worker; investigate why pixel-space detail preservation works and improve end-to-end garment fidelity | Apache-2.0 model release does not clear every dependency. Human Parser has separate terms. Published 576×864, ~8 GB VRAM and ~5s H100 figures are vendor-reported, not Cirvanna measurements. Known risks include body-shape drift and garment-transition traces |
| [Leffa](https://github.com/franciszzj/Leffa) | Learns flow fields in attention; regularizes attention maps so target regions attend to corresponding reference-garment regions | Research whether garment logo, print, stripe and texture correspondence can be improved in Cirvanna's existing VTON output | Upstream code repository says MIT; exact checkpoint/weight and supporting-model/data terms still require independent verification. Demo uses SCHP, DensePose and Detectron2; each dependency must be inventoried |
| [CatVTON](https://github.com/Zheng-Chong/CatVTON) | Spatial concatenation of person/garment conditions with efficiency-oriented design | Study public architectural descriptions for conditioning and memory trade-offs | CC BY-NC-SA 4.0: research-only absent a separate commercial grant; do not deploy or adapt its restricted code/weights |
| [IDM-VTON](https://github.com/yisol/IDM-VTON) | Detailed garment conditioning and high-fidelity try-on pipeline | Study published failure taxonomy and evaluation dimensions | CC BY-NC-SA 4.0: research-only absent a separate commercial grant; do not deploy or adapt restricted code/weights |
| [SAM 2](https://github.com/facebookresearch/sam2) | Promptable segmentation with image/video memory | Compare garment-boundary extraction and occlusion segmentation where the existing pipeline requires masks | Apache-2.0 repository; checkpoint, data and deployment review still required. Generic segmentation is not fashion understanding or privacy authorization |

**Transfer hypothesis:** The highest-value VTON target is exact garment correspondence—not merely photorealism. Measure preservation of logos, text, pattern, fabric texture, colour, neckline, sleeve and hem. Also measure person identity/body-shape drift, category-specific failures, transition artifacts, p50/p95 latency, VRAM and OOM rate.

FASHN VTON 1.5's pixel-space design is especially relevant because it avoids the VAE encode/decode path described by the model authors. That is a plausible mechanism for preserving high-frequency garment details, but its actual benefit must be established against Cirvanna's frozen baseline on identical inputs.

Leffa is a useful second challenger because its contribution targets correspondence inside attention rather than only changing the output renderer. Its paper's claim that attention-flow regularization is model-agnostic is a research hypothesis to test, not permission to copy implementation or weights.

### 2.3 Click It — product understanding and image retrieval

| Candidate | Mechanism worth understanding | Possible Cirvanna use | Limitation / gate |
|---|---|---|---|
| [Marqo FashionSigLIP](https://huggingface.co/Marqo/marqo-fashionSigLIP) | SigLIP ViT-B/16 with Generalised Contrastive Learning (GCL) across category, style, colour, material, keywords and fine details | Improve image/text retrieval and attribute-sensitive product matching | Model card reports vendor benchmark gains; independently reproduce. Check exact revision, processor, custom code, dependencies and dataset provenance |
| [Marqo FashionCLIP](https://huggingface.co/Marqo/marqo-fashionCLIP) | Fashion-specific CLIP with multi-attribute supervision | Matched challenger to current FashionCLIP baseline | Same rights and reproducibility gates; no promotion from model-card claims |
| [SAM 2](https://github.com/facebookresearch/sam2) | Promptable object/region segmentation | Extract garment/product regions before embedding or image comparison | Segmentation quality and human labels required; never use as a face identity model or authorization control |

**Current known gap:** The current Vision Intelligence image-query route compares the query image embedding with enriched catalogue text embeddings; it does not fetch/embed catalogue product images in the existing `_rank_offers()` path. This is image-to-catalog-text, not image-to-image retrieval.

Keep two experiments separate:
- **Track A — parity:** reproduce the existing image-to-text and text-to-text ranking task.
- **Track B — image-to-image:** compare query-image embeddings against rights-cleared catalogue-product-image embeddings.

Do not combine their scores or call Track B a direct win over Track A.

### 2.4 Look It — outfit understanding and composed output

Use the same fashion-attribute representation and retrieval evidence as Click It, but keep the Look It service, permissions, consent and publication boundary independent.

Potential mechanisms:
- Attribute-aware retrieval to identify individual garments and variants before composition.
- Segmentation to isolate garments from multi-item outfit images.
- Multi-stage composition with a frozen list of product IDs, so rendering cannot silently substitute a visually similar item.
- Deterministic post-render checks for colour, logo, pattern, silhouette and item count.
- Human review for outfit coherence and policy-sensitive output.

**Hard rule:** Generative output may improve presentation, but must not invent a product, alter a merchant's source item, change a product variant, imply verified fit, or bypass CAL. If exact product identity cannot be maintained, return a non-generated product collage or fail closed rather than fabricate a match.

## 3. Benchmark plan and proof obligations

### A. Fashion retrieval (existing issue #270)

Use the already-merged runner/evaluator and exact model pins:
- Cirvanna FashionCLIP baseline: `afacf5e5851d5979ab030e228eab60e2c95a912c`
- Marqo FashionCLIP: `44f4c655124ed71e90cbf528d82f508d69d8a81b`
- Marqo FashionSigLIP: `c56244cc94f92419e8369fa71efdaf403b124ce8`

Before inference:
1. Obtain the restricted, read-only Commerce/Catalog snapshot and confirm its SHA-256, count, eligibility, order and truncation.
2. Obtain written rights approval for every query and candidate asset. Do not use unresolved LookBench/Fashion200K photographs or ZooClaw's CC BY-NC evaluation dataset for commercial work without separate permission.
3. Freeze query/candidate pools; collect two independent blinded 0–4 relevance grades and separate exclusion-violation flags; adjudicate disagreements.
4. Use the existing CPU lock for approved CPU pilot only; no paid compute without explicit budget approval. GPU benchmark needs its own locked image/driver/runtime record.
5. Preregister the final test and practical threshold before exposing final qrels.

Report nDCG@10, MRR@10, Recall@10, Precision@10, exclusion violations, uncertainty, subgroup slices, latency, peak memory, failure rate and full provenance. Similarity is not probability or fit confidence. CAL and NPL remain independent hard gates.

### B. Try-On
- Freeze current FASHN worker revision, preprocessing and output baseline.
- Run real GPU inference only after the licensed parser/pose/dependency stack and approved GPU are available.
- Compare identical person/garment pairs and categories.
- Use blinded reviewers and image-region rubrics for garment detail and body identity.
- Report quality and operational cost; synthetic/mock inference is not provider evidence.

### C. Twin
- Compare mesh geometry to independent reference scans/measurements under an approved, consented protocol.
- Validate body coverage, landmark error, scale, repeatability, topology, pose/occlusion slices and subgroup error.
- Validate appearance and rendering separately from geometry.
- Verify source-photo non-embedding, private asset provenance and deletion propagation.
- No mesh can become Registry-eligible or measurement-calibrated from model self-attestation.

### D. Click It / Look It
- Test retrieval precision and exact variant identity independently.
- Test face-mask false negatives with an independently labelled dataset; uncertain detection rejects.
- Verify separate consent scopes and separate service permissions.
- Prove no unmasked-photo escape through storage, derivatives, CDN, logs, backups, browser caches and delivery paths.
- Verify deletion and revocation against the exact source and derived asset digests.
- Never use generated image quality to waive CAL, consent, age evidence or deletion.

## 4. Licensing and provenance decision table

| Candidate | Preliminary code/model position | Cirvanna disposition |
|---|---|---|
| Marqo FashionSigLIP | Hugging Face card declares Apache-2.0; check exact checkpoint, custom code, dependencies and training-data provenance | Benchmark challenger only; no production selection |
| FASHN VTON 1.5 | Model release declares Apache-2.0; DWPose/YOLOX are separately listed; FASHN Human Parser has separate terms | Existing worker; full stack remains gated |
| Leffa | Upstream code repository declares MIT; weights, preprocessing checkpoints, SCHP, DensePose, Detectron2 and data require separate review | Research challenger; not cleared for deployment |
| SAM 3D Body | Custom SAM License covers SAM Materials, including model code and weights | Gated diligence; legal review before commercial use |
| TRELLIS.2 | Repository declares MIT; nvdiffrast/nvdiffrec and other dependencies have their own licences | Optional asset research only; not a Twin/fit replacement |
| SAM 2 | Repository declares Apache-2.0; checkpoint/data provenance still required | Segmentation challenger only |
| CatVTON / IDM-VTON | Referenced repositories use CC BY-NC-SA 4.0 | Research-only; exclude from commercial integration absent separate written rights |
| SMPL-X | Existing Cirvanna candidate register records non-commercial research terms | Exclude from commercial use absent separate written rights |

A permissive repository licence does not clear weights, datasets, parser/pose checkpoints, remote-code dependencies, training provenance, user media, generated outputs or provider contracts. Maintain component-level SBOM and model release digest before any commercial use.

## 5. Current blocker register

| Work item | Current state | Exact blocker / next action |
|---|---|---|
| Matched retrieval benchmark (#270) | BLOCKED | Approved private catalogue snapshot, rights-cleared query set, human qrels and authorized inference compute |
| Leffa challenger | REVIEW_REQUIRED | Verify exact checkpoint revision/terms, parser/pose weights and transitive dependencies; then compare on approved VTON set |
| FASHN real GPU run | BLOCKED | Qualified GPU worker and commercial clearance of complete parser/pose/dependency stack |
| SAM 3D Body | GATED_DILIGENCE | Legal approval of SAM License, full model revision/artifact hashes and real GPU validation |
| TRELLIS.2 | RESEARCH_ONLY | Determine if any real garment/product asset task justifies its 24 GB+ GPU cost; do not add to Twin path by default |
| Click It image-to-image | BLOCKED | Rights-cleared catalogue image snapshot and approved private inference run |
| Look It output | IMPLEMENTED-UNVERIFIED / BLOCKED by evidence | Human-reviewed product identity and image-fidelity evaluation; separate CAL/consent/publication proof |

## 6. Scope and promotion rules

- This dossier does not create a new product feature, service, provider or production model selection.
- Do not add video generation to the current product scope.
- Do not replace serving models during a challenger benchmark.
- Do not use non-commercial weights/code for a paid Cirvanna service.
- Do not use customer media until rights, consent, privacy, retention and deletion gates pass.
- Do not enable public image processing or publication while CAL/privacy controls are unavailable.
- A challenger win requires a separate clean-room logic-transfer experiment; only a demonstrated Cirvanna-owned improvement may be considered for integration.
- No research result changes the fixed 23 release gates or counts as production acceptance.

## 7. Primary references

- [FASHN VTON 1.5 repository](https://github.com/fashn-AI/fashn-vton-1.5) and [model card](https://huggingface.co/fashn-ai/fashn-vton-1.5)
- [Leffa repository](https://github.com/franciszzj/Leffa) and [paper](https://arxiv.org/abs/2412.08486)
- [Marqo FashionSigLIP model card](https://huggingface.co/Marqo/marqo-fashionSigLIP)
- [SAM 3D Body repository](https://github.com/facebookresearch/sam-3d-body) and [SAM License](https://github.com/facebookresearch/sam-3d-body/blob/main/LICENSE)
- [TRELLIS.2 repository](https://github.com/microsoft/TRELLIS.2)
- [SAM 2 repository](https://github.com/facebookresearch/sam2)
- [Cirvanna fashion retrieval benchmark](fashion-retrieval-challenger-benchmark.md)
- [Cirvanna candidate register](model-candidate-register.md)
- [Cirvanna Twin provider pilot scorecard](twin-provider-pilot-scorecard.md)
