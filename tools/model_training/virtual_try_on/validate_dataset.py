#!/usr/bin/env python3
"""Validate rights-cleared paired person/garment/target data for CVI Try-On."""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from PIL import Image

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"packages"))
from tools.model_evaluation.fashion_retrieval.data_rights import load_and_validate_data_rights_manifest
from cirvanna_visual_intelligence.attestations import signed_payload, verify_ed25519_signature

SHA256=re.compile(r"^[0-9a-f]{64}$")
REQUIRED_SPLITS={"train","validation","test"}
IMAGE_ROLES=("person_image","garment_image","target_image","person_mask","garment_mask","target_garment_mask","pose_heatmap")
MAX_FILE_BYTES=25*1024*1024
MAX_PIXELS=20_000_000
POSE_CHANNELS=17
MAX_PREPROCESSING_ATTESTATION_BYTES=32*1024
MAX_PREPROCESSING_ATTESTATION_TTL_SECONDS=24*60*60
GIT_SHA=re.compile(r"^[0-9a-f]{40}$")
REQUIRED_PREPROCESSING_ATTESTATION_FIELDS={
    "schema_version","key_id","purpose","consent_scope","consent_policy_version",
    "consent_status","revocation_status","revocation_epoch","receipt_id",
    "subject_binding_sha256","asset_sha256","face_masked_before_training",
    "garment_face_masked_before_training","mask_protocol_id",
    "preprocessing_pipeline_revision","masking_model_id","masking_model_revision",
    "masking_model_sha256","masking_report_sha256","issued_at","expires_at",
    "signature_base64"
}

def sha256_file(path:Path)->str:
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()

def safe_path(root:Path,relative:Any)->Path:
    if not isinstance(relative,str) or not relative.strip() or "\\" in relative:
        raise ValueError("media path must be a non-empty POSIX relative path")
    candidate=Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("media path traversal is forbidden")
    resolved_root=root.resolve(); lexical=resolved_root
    for part in candidate.parts:
        lexical=lexical/part
        if lexical.is_symlink(): raise ValueError("symlink media paths are forbidden")
    resolved=lexical.resolve()
    if resolved_root not in resolved.parents or not resolved.is_file():
        raise ValueError("media path must resolve to a regular file inside media root")
    if resolved.stat().st_size>MAX_FILE_BYTES: raise ValueError("media file exceeds byte limit")
    return resolved

def validate_sample(row:Any,line:int)->dict[str,Any]:
    if not isinstance(row,dict): raise ValueError(f"line {line}: sample must be an object")
    for key in ("sample_id","subject_cluster_id","garment_product_id","garment_family_id","split","preprocessing_manifest_path","preprocessing_manifest_sha256"):
        if not isinstance(row.get(key),str) or not row[key].strip(): raise ValueError(f"line {line}: {key} is required")
    if row["split"] not in REQUIRED_SPLITS: raise ValueError(f"line {line}: invalid split")
    if not SHA256.fullmatch(row["preprocessing_manifest_sha256"]): raise ValueError(f"line {line}: preprocessing manifest digest is invalid")
    if not isinstance(row.get("subgroups"),dict) or not row["subgroups"]:
        raise ValueError(f"line {line}: non-empty evaluation subgroup metadata is required")
    media=row.get("media")
    if not isinstance(media,dict) or set(media)!=set(IMAGE_ROLES): raise ValueError(f"line {line}: media must bind every required image/mask/pose role")
    for role,value in media.items():
        if not isinstance(value,dict) or not isinstance(value.get("path"),str) or not value["path"].strip():
            raise ValueError(f"line {line}: media role {role} path is required")
        if not isinstance(value.get("sha256"),str) or not SHA256.fullmatch(value["sha256"]):
            raise ValueError(f"line {line}: media role {role} SHA-256 is invalid")
    return row

def split_manifest_digest(rows:list[dict[str,Any]])->str:
    values=sorted(({"sample_id":r["sample_id"],"subject_cluster_id":r["subject_cluster_id"],"garment_family_id":r["garment_family_id"],"split":r["split"]} for r in rows),key=lambda r:r["sample_id"])
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def _validate_media(path:Path,role:str,expected_digest:str)->tuple[int,int]:
    if sha256_file(path)!=expected_digest: raise ValueError(f"{role} media digest mismatch")
    if role=="pose_heatmap":
        try:
            import numpy as np
            with np.load(path,allow_pickle=False) as archive: heatmaps=np.asarray(archive["heatmaps"],dtype=np.float32)
        except Exception as exc: raise ValueError("pose heatmap archive is invalid") from exc
        if heatmaps.ndim!=3 or heatmaps.shape[0]!=POSE_CHANNELS or not np.isfinite(heatmaps).all() or np.any(heatmaps<0) or np.any(heatmaps>1):
            raise ValueError("pose heatmaps must have 17 finite channels in [0,1]")
        return int(heatmaps.shape[2]),int(heatmaps.shape[1])
    with Image.open(path) as image:
        if min(image.width,image.height)<256: raise ValueError(f"{role} dimensions are below the 256px minimum")
        if image.width*image.height>MAX_PIXELS: raise ValueError(f"{role} exceeds pixel limit")
        image.verify()
    with Image.open(path) as image:
        if role.endswith("_mask") and image.mode not in ("L","1"):
            raise ValueError(f"{role} must be a grayscale mask")
        return image.width,image.height

def validate_training_preprocessing_attestation(
    value:Any,row:dict[str,Any],asset_digests:dict[str,str],mask_protocol_id:str,
    public_key_b64:str,key_id:str,*,now:datetime|None=None
)->str:
    if not isinstance(value,dict): raise ValueError("preprocessing attestation must be a JSON object")
    missing=sorted(REQUIRED_PREPROCESSING_ATTESTATION_FIELDS-set(value))
    if missing: raise ValueError("preprocessing attestation is incomplete: "+", ".join(missing))
    if value.get("schema_version")!="1.0": raise ValueError("preprocessing attestation schema is unsupported")
    if value.get("key_id")!=key_id: raise ValueError("preprocessing attestation signing key ID mismatch")
    if value.get("purpose")!="virtual_try_on_training" or value.get("consent_scope")!="virtual_try_on_training":
        raise ValueError("preprocessing attestation purpose or consent scope is invalid")
    if not isinstance(value.get("consent_policy_version"),str) or not value["consent_policy_version"].strip():
        raise ValueError("preprocessing attestation consent policy version is required")
    if value.get("consent_status")!="active" or value.get("revocation_status")!="not_revoked":
        raise ValueError("preprocessing attestation consent is inactive or revoked")
    epoch=value.get("revocation_epoch")
    if isinstance(epoch,bool) or not isinstance(epoch,int) or epoch<0:
        raise ValueError("preprocessing attestation revocation epoch is invalid")
    receipt=value.get("receipt_id")
    if not isinstance(receipt,str) or not receipt.strip() or len(receipt)>256:
        raise ValueError("preprocessing attestation receipt ID is invalid")
    subject_binding=hashlib.sha256(row["subject_cluster_id"].encode("utf-8")).hexdigest()
    if value.get("subject_binding_sha256")!=subject_binding:
        raise ValueError("preprocessing attestation subject binding mismatch")
    if value.get("asset_sha256")!=asset_digests:
        raise ValueError("preprocessing attestation does not bind the exact dataset assets")
    if value.get("face_masked_before_training") is not True or value.get("garment_face_masked_before_training") is not True:
        raise ValueError("signed preprocessing attestation must confirm face masking before training")
    if value.get("mask_protocol_id")!=mask_protocol_id:
        raise ValueError("preprocessing attestation mask protocol differs from the dataset manifest")
    if not isinstance(value.get("preprocessing_pipeline_revision"),str) or not GIT_SHA.fullmatch(value["preprocessing_pipeline_revision"]):
        raise ValueError("preprocessing pipeline revision must be a full commit SHA")
    if not isinstance(value.get("masking_model_id"),str) or not value["masking_model_id"].strip():
        raise ValueError("masking model ID is required")
    if not isinstance(value.get("masking_model_revision"),str) or not GIT_SHA.fullmatch(value["masking_model_revision"]):
        raise ValueError("masking model revision must be a full commit SHA")
    for field in ("masking_model_sha256","masking_report_sha256"):
        if not isinstance(value.get(field),str) or not SHA256.fullmatch(value[field]):
            raise ValueError(f"{field} must be a lowercase SHA-256 digest")
    try:
        issued=datetime.fromisoformat(str(value["issued_at"]).replace("Z","+00:00"))
        expires=datetime.fromisoformat(str(value["expires_at"]).replace("Z","+00:00"))
    except ValueError as exc:
        raise ValueError("preprocessing attestation timestamps are invalid") from exc
    current=now or datetime.now(timezone.utc)
    if issued.tzinfo is None or expires.tzinfo is None or issued>current+timedelta(seconds=5):
        raise ValueError("preprocessing attestation issue time is invalid")
    lifetime=(expires-issued).total_seconds()
    age=(current-issued).total_seconds()
    if lifetime<=0 or lifetime>MAX_PREPROCESSING_ATTESTATION_TTL_SECONDS or expires<=current or age>MAX_PREPROCESSING_ATTESTATION_TTL_SECONDS:
        raise ValueError("preprocessing attestation is expired or outside the 24-hour authorization window")
    signature=value.get("signature_base64")
    if not isinstance(signature,str): raise ValueError("preprocessing attestation signature is missing")
    verify_ed25519_signature(signed_payload(value),signature,public_key_b64)
    return receipt


def validate_dataset(
    manifest_path:Path,annotations_path:Path,media_root:Path,person_rights_path:Path,
    garment_rights_path:Path,privacy_public_key_b64:str,privacy_key_id:str
)->dict[str,Any]:
    if not isinstance(privacy_public_key_b64,str) or not privacy_public_key_b64.strip() or not isinstance(privacy_key_id,str) or not privacy_key_id.strip():
        raise ValueError("trusted training privacy-attestation public key and key ID are required")
    person_rights=load_and_validate_data_rights_manifest(person_rights_path,expected_scope="virtual_try_on_training")
    garment_rights=load_and_validate_data_rights_manifest(garment_rights_path,expected_scope="virtual_try_on_training")
    if person_rights.get("contains_personal_images") is not True or person_rights.get("depicted_person_consent_status")!="verified":
        raise ValueError("person and target images require verified subject consent")
    if person_rights["manifest_sha256"]==garment_rights["manifest_sha256"]:
        raise ValueError("person and catalogue garment rights must be separately evidenced")
    if garment_rights.get("contains_personal_images") is True and garment_rights.get("depicted_person_consent_status")!="verified":
        raise ValueError("garment catalogue images depicting people require verified model consent")
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest,dict) or manifest.get("schema_version")!="1.0": raise ValueError("dataset manifest schema_version must be 1.0")
    for key in ("pose_protocol_id","mask_protocol_id"):
        if not isinstance(manifest.get(key),str) or not manifest[key].strip():
            raise ValueError(f"{key} is required")
    raw=annotations_path.read_bytes()
    annotations_digest=hashlib.sha256(raw).hexdigest()
    if manifest.get("annotations_sha256")!=annotations_digest: raise ValueError("annotation file digest mismatch")
    if manifest.get("person_rights_manifest_sha256")!=person_rights["manifest_sha256"]: raise ValueError("person rights manifest digest mismatch")
    if manifest.get("garment_rights_manifest_sha256")!=garment_rights["manifest_sha256"]: raise ValueError("garment rights manifest digest mismatch")
    rows=[]
    for line,value in enumerate(raw.decode("utf-8").splitlines(),1):
        if value.strip(): rows.append(validate_sample(json.loads(value),line))
    if not rows or manifest.get("sample_count")!=len(rows): raise ValueError("dataset sample_count mismatch or dataset empty")
    if len({r["sample_id"] for r in rows})!=len(rows): raise ValueError("sample_id values must be unique")
    if {r["split"] for r in rows}!=REQUIRED_SPLITS: raise ValueError("dataset must contain train, validation and test splits")
    subjects:dict[str,set[str]]={}; garment_families:dict[str,set[str]]={}
    product_families:dict[str,set[str]]={}; product_splits:dict[str,set[str]]={}
    image_splits:dict[str,set[str]]={}; attestation_receipts:set[str]=set(); attestation_digests=[]
    for row in rows:
        subjects.setdefault(row["subject_cluster_id"],set()).add(row["split"])
        garment_families.setdefault(row["garment_family_id"],set()).add(row["split"])
        product_families.setdefault(row["garment_product_id"],set()).add(row["garment_family_id"])
        product_splits.setdefault(row["garment_product_id"],set()).add(row["split"])
        dimensions={}
        for role,value in row["media"].items():
            path=safe_path(media_root,value["path"])
            dimensions[role]=_validate_media(path,role,value["sha256"])
            if role!="pose_heatmap":
                image_splits.setdefault(value["sha256"],set()).add(row["split"])
        if row["media"]["person_image"]["sha256"]==row["media"]["target_image"]["sha256"]:
            raise ValueError("source person and target-worn images must be distinct")
        for image_role,mask_role in (("person_image","person_mask"),("garment_image","garment_mask"),("target_image","target_garment_mask")):
            if dimensions[image_role]!=dimensions[mask_role]: raise ValueError(f"{mask_role} dimensions must match {image_role}")
        if dimensions["pose_heatmap"]!=(64,64): raise ValueError("pose heatmaps must be 64x64 with 17 channels")
        if dimensions["person_image"]!=dimensions["target_image"]: raise ValueError("person and target images must share dimensions")
        preprocessing_path=safe_path(media_root,row["preprocessing_manifest_path"])
        if preprocessing_path.stat().st_size>MAX_PREPROCESSING_ATTESTATION_BYTES:
            raise ValueError("preprocessing attestation exceeds the 32 KiB size limit")
        preprocessing_raw=preprocessing_path.read_bytes()
        preprocessing_digest=hashlib.sha256(preprocessing_raw).hexdigest()
        if preprocessing_digest!=row["preprocessing_manifest_sha256"]:
            raise ValueError("preprocessing attestation digest mismatch")
        try:
            preprocessing_value=json.loads(preprocessing_raw.decode("utf-8"))
        except (UnicodeDecodeError,json.JSONDecodeError) as exc:
            raise ValueError("preprocessing attestation JSON is invalid") from exc
        receipt=validate_training_preprocessing_attestation(
            preprocessing_value,row,{role:value["sha256"] for role,value in row["media"].items()},
            manifest["mask_protocol_id"],privacy_public_key_b64,privacy_key_id
        )
        if receipt in attestation_receipts: raise ValueError("preprocessing attestation receipt IDs must be unique")
        attestation_receipts.add(receipt)
        attestation_digests.append(preprocessing_digest)
    if any(len(splits)!=1 for splits in subjects.values()): raise ValueError("subject clusters leak across dataset splits")
    if any(len(splits)!=1 for splits in garment_families.values()): raise ValueError("garment-family clusters leak across dataset splits")
    if any(len(families)!=1 for families in product_families.values()) or any(len(splits)!=1 for splits in product_splits.values()):
        raise ValueError("garment product IDs must map to exactly one family and split")
    if any(len(splits)!=1 for splits in image_splits.values()): raise ValueError("image bytes leak across dataset splits")
    split_digest=split_manifest_digest(rows)
    if manifest.get("split_manifest_sha256")!=split_digest: raise ValueError("split manifest digest mismatch")
    attestation_digest=hashlib.sha256(json.dumps(sorted(attestation_digests),separators=(",",":")).encode()).hexdigest()
    if manifest.get("preprocessing_attestation_key_id")!=privacy_key_id:
        raise ValueError("dataset manifest preprocessing attestation key ID mismatch")
    attestation_count=manifest.get("preprocessing_attestation_count")
    if isinstance(attestation_count,bool) or not isinstance(attestation_count,int) or attestation_count!=len(attestation_digests):
        raise ValueError("dataset manifest preprocessing attestation count mismatch")
    if manifest.get("preprocessing_attestations_sha256")!=attestation_digest:
        raise ValueError("dataset manifest preprocessing attestation digest mismatch")
    return {
        "dataset_id":manifest.get("dataset_id"),"sample_count":len(rows),
        "split_counts":{s:sum(r["split"]==s for r in rows) for s in sorted(REQUIRED_SPLITS)},
        "subject_cluster_count":len(subjects),"garment_family_count":len(garment_families),
        "annotations_sha256":annotations_digest,"split_manifest_sha256":split_digest,
        "person_rights_manifest_sha256":person_rights["manifest_sha256"],
        "person_rights_evidence_sha256":person_rights["evidence_sha256"],
        "preprocessing_attestation_key_id":privacy_key_id,
        "preprocessing_attestation_count":len(attestation_digests),
        "preprocessing_attestations_sha256":attestation_digest,
        "garment_rights_manifest_sha256":garment_rights["manifest_sha256"],
        "garment_rights_evidence_sha256":garment_rights["evidence_sha256"],
        "status":"validated_for_try_on_training_input_only"
    }

def main()->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",required=True,type=Path)
    parser.add_argument("--annotations",required=True,type=Path)
    parser.add_argument("--media-root",required=True,type=Path)
    parser.add_argument("--person-rights-manifest",required=True,type=Path)
    parser.add_argument("--garment-rights-manifest",required=True,type=Path)
    args=parser.parse_args()
    print(json.dumps(validate_dataset(args.manifest,args.annotations,args.media_root,args.person_rights_manifest,args.garment_rights_manifest,os.getenv("CVI_VTON_TRAINING_PRIVACY_PUBLIC_KEY_B64",""),os.getenv("CVI_VTON_TRAINING_PRIVACY_KEY_ID","")),indent=2))
    return 0

if __name__=="__main__": raise SystemExit(main())
