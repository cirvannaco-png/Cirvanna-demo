# Cirvanna Virtual Try-On warp-and-refine training foundation

This is the first Cirvanna-owned Try-On neural candidate. It is a custom U-Net conditioned on the source person image, target garment image, person/garment masks and 17-channel pose heatmaps. It predicts a garment sampling flow, garment blend mask and a small image-refinement residual. The garment is warped with grid sampling before the final compositing step.

The network is randomly initialized. It does not use a third-party trained Try-On model, diffusion checkpoint or pretrained perceptual backbone. PyTorch supplies tensor/optimization primitives only.

## Dataset contract

Each JSONL sample binds:
- source person image and a distinct target-worn image;
- catalogue garment image;
- person, garment and target garment masks;
- 17-channel 64x64 pose heatmap;
- subject cluster, garment product/family, split, subgroup labels and preprocessing digest.

The dataset manifest also pins the trusted preprocessing key ID, receipt count and aggregate SHA-256 over the sorted per-sample signed-attestation digests. Training, held-out evaluation and bundle assembly must all agree on those values. Contract dependencies are pinned in `requirements-test.txt`; an approved training image must additionally provide the exact approved CUDA/PyTorch runtime. The dataset requires separate person/target rights and garment catalogue rights manifests, both under virtual_try_on_training. Person imagery requires verified subject consent. Catalogue images depicting people also require verified model consent. Every sample must reference a signed, time-bounded preprocessing attestation. Unsigned face-masking booleans are not accepted. The Ed25519 attestation binds the exact seven image/mask/pose digests, pseudonymous subject-cluster digest, active consent and revocation snapshot, mask protocol, preprocessing commit, masking model revision, and masking report. The training and evaluation tools require the trusted public key and key ID from the approved privacy-governance configuration; they never accept a public key supplied by the dataset itself. Subject clusters and garment-family clusters must be disjoint across train/validation/test.

## Trusted preprocessing attestation

Before validation, install the pinned contract dependencies with `python -m pip install -r tools/model_training/virtual_try_on/requirements-test.txt` and configure `CVI_VTON_TRAINING_PRIVACY_PUBLIC_KEY_B64` and `CVI_VTON_TRAINING_PRIVACY_KEY_ID` from the approved privacy-governance key registry. The private signing key must remain inside the trusted attestation issuer and must never be stored in this repository or in the dataset. Each sample's `preprocessing_manifest_path` points to a JSON attestation under the restricted media root, and `preprocessing_manifest_sha256` must match its exact bytes. The signed attestation is scoped to `virtual_try_on_training`, binds all media-role digests and the pseudonymous subject cluster, requires active/non-revoked consent, and expires within 24 hours. Missing keys, unsigned manifests, changed assets, stale receipts, reused receipt IDs, or mismatched scope fail closed. This is a signed authorization snapshot, not independent proof that the masking model has zero false negatives; independent pixel-level masking and privacy evaluation remain mandatory.

## Validate the corpus

    python tools/model_training/virtual_try_on/validate_dataset.py \
      --manifest /restricted/try-on/dataset.manifest.json \
      --annotations /restricted/try-on/annotations.jsonl \
      --media-root /restricted/try-on/media \
      --person-rights-manifest /restricted/try-on/person-rights.manifest.json \
      --garment-rights-manifest /restricted/try-on/garment-rights.manifest.json

## Train

Use a pinned CUDA image and an approved isolated GPU worker. The current development environment has no PyTorch or visible NVIDIA GPU, so no neural training or inference has been run.

    python tools/model_training/virtual_try_on/train_warp_net.py \
      --manifest /restricted/try-on/dataset.manifest.json \
      --annotations /restricted/try-on/annotations.jsonl \
      --media-root /restricted/try-on/media \
      --person-rights-manifest /restricted/try-on/person-rights.manifest.json \
      --garment-rights-manifest /restricted/try-on/garment-rights.manifest.json \
      --output-dir /restricted/try-on/run-001 \
      --device cuda --epochs 50 --batch-size 2

The training report includes image MAE, PSNR, garment-region MAE, alpha-mask IoU and warped-garment-mask IoU on validation data. The trainer deliberately does not open the held-out test split; it records the reserved test sample count only. It also records the exact dataset/rights digests, code revision, runtime, GPU and peak allocated/reserved memory. The PyTorch allocator fraction is a soft process limit, not a substitute for container-level GPU isolation.

## Independent held-out evaluation

After training, evaluate the frozen checkpoint in the exact same clean source revision with the separate evaluator:

    python tools/model_evaluation/virtual_try_on/evaluate.py \\
      --manifest /restricted/try-on/dataset.manifest.json \\
      --annotations /restricted/try-on/annotations.jsonl \\
      --media-root /restricted/try-on/media \\
      --person-rights-manifest /restricted/try-on/person-rights.manifest.json \\
      --garment-rights-manifest /restricted/try-on/garment-rights.manifest.json \\
      --checkpoint /restricted/try-on/run-001/cvi-tryon-warp-net-state.pt \\
      --training-report /restricted/try-on/run-001/training-report.json \\
      --output /restricted/try-on/run-001/evaluation-report.json \\
      --device cuda

The evaluator requires the same trusted training-attestation public key configuration and revalidates the signed preprocessing manifests before opening the held-out test split. It loads only the frozen state dictionary with weights_only=True and evaluates only the test split. Its report binds checkpoint, training report, dataset, split and rights digests, and reports sample-macro and subgroup image MAE, PSNR, global SSIM, garment-region MAE, alpha-mask IoU, warped-mask IoU, latency and GPU memory. The metrics are research diagnostics, not an independent visual-quality or release certificate.

## Important limitations

- This v0 candidate operates at 256x256 and has no diffusion prior, high-resolution refinement or pretrained perceptual representation.
- It does not yet prove garment pattern/logo preservation, garment identity, body-shape fidelity, realistic occlusion, lighting, drape or user-perceived quality.
- Validation losses and pixel metrics are not enough for acceptance. Add garment-specific human review, LPIPS/SSIM, colour/pattern preservation, subgroup confidence intervals, latency, VRAM and failure-rate benchmarks before considering production.
- The model does not implement consent revocation, temporary asset deletion or CDN/cache invalidation. Those remain separate runtime security gates.
- No customer-facing Try-On capability is enabled by this training scaffold.

## Template files

- dataset-manifest.example.json: digest-bound corpus manifest.
- annotation-sample.example.jsonl: one paired person/garment/target record.
- person-rights.template.json: pending subject-consent evidence.
- preprocessing-attestation.example.json: unsigned schema template only; it cannot pass validation until a trusted privacy-governance service signs a complete, current manifest.
- garment-rights.template.json: pending catalogue-image commercial rights and any depicted-model consent.

The templates are intentionally unapproved and cannot pass the dataset validator until the real source rights and consent have been reviewed.
