import base64, datetime, hashlib, json, sys, tempfile, unittest
from pathlib import Path

import numpy as np
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image

REPO_ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO_ROOT))
sys.path.insert(0,str(REPO_ROOT/"packages"))
from cirvanna_visual_intelligence.attestations import canonical_json
from tools.model_training.virtual_try_on.validate_dataset import (
    validate_dataset, split_manifest_digest,
)

ROLES=("person_image","garment_image","target_image","person_mask","garment_mask","target_garment_mask","pose_heatmap")


class VirtualTryOnDatasetTests(unittest.TestCase):
    def _rights(self,root:Path,name:str,*,personal:bool,consent:str,scope="virtual_try_on_training"):
        evidence=root/f"{name}-evidence.txt"; evidence.write_text(f"rights evidence for {name}")
        value={
            "schema_version":"1.0","approval_status":"approved","scope":scope,
            "reviewed_by":"reviewer-1","reviewer_role":"data-rights-owner",
            "reviewed_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "source_provenance":f"approved {name} fixture","evidence_path":str(evidence),
            "evidence_sha256":hashlib.sha256(evidence.read_bytes()).hexdigest(),
            "commercial_evaluation_permitted":True,"human_review_permitted":True,
            "retention_until":(datetime.date.today()+datetime.timedelta(days=30)).isoformat(),
            "contains_personal_images":personal,"depicted_person_consent_status":consent
        }
        path=root/f"{name}-rights.json"; path.write_text(json.dumps(value))
        return path

    def _fixture(
        self,root:Path,*,subject_leak=False,garment_leak=False,face_masked=True,
        pose_channels=17,garment_personal=False,garment_consent="not_applicable",
        path_traversal=False,preprocessing_path_traversal=False,
        attestation_overrides=None,duplicate_receipt=False,
    ):
        media_root=root/"media"; media_root.mkdir()
        attestation_root=media_root/"attestations"; attestation_root.mkdir()
        private=Ed25519PrivateKey.generate()
        public=private.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        self._privacy_public_key_b64=base64.b64encode(public).decode("ascii")
        self._privacy_private_key=private
        rows=[]
        for index,split in enumerate(("train","validation","test")):
            media={}
            for role_index,role in enumerate(ROLES):
                name=f"{split}-{role}"
                path=media_root/(name+(".npz" if role=="pose_heatmap" else ".png"))
                if role=="pose_heatmap":
                    np.savez_compressed(path,heatmaps=np.zeros((pose_channels,64,64),dtype=np.float32))
                elif role.endswith("_mask"):
                    Image.new("L",(256,256),(index*50+role_index*11)%256).save(path)
                else:
                    Image.new("RGB",(256,256),(30+index*50,50+role_index*7,80)).save(path)
                media[role]={"path":path.name,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
            if path_traversal and index==0:
                media["person_image"]["path"]="../escape.png"
            subject_cluster="shared-subject" if subject_leak and split in {"train","validation"} else f"subject-{split}"
            row={
                "sample_id":f"sample-{split}","subject_cluster_id":subject_cluster,
                "garment_product_id":f"product-{split}",
                "garment_family_id":"shared-family" if garment_leak and split in {"train","validation"} else f"family-{split}",
                "split":split,"preprocessing_manifest_path":f"attestations/{split}.json",
                "preprocessing_manifest_sha256":"0"*64,
                "subgroups":{"lighting":"controlled","garment_category":"tops"},"media":media
            }
            now=datetime.datetime.now(datetime.timezone.utc)
            attestation={
                "schema_version":"1.0","key_id":"training-privacy-key",
                "purpose":"virtual_try_on_training","consent_scope":"virtual_try_on_training",
                "consent_policy_version":"cal-v1","consent_status":"active",
                "revocation_status":"not_revoked","revocation_epoch":3,
                "receipt_id":"receipt-duplicate" if duplicate_receipt else f"receipt-{split}",
                "subject_binding_sha256":hashlib.sha256(subject_cluster.encode("utf-8")).hexdigest(),
                "asset_sha256":{role:value["sha256"] for role,value in media.items()},
                "face_masked_before_training":face_masked,
                "garment_face_masked_before_training":True,
                "mask_protocol_id":"garment-mask-v1",
                "preprocessing_pipeline_revision":"a"*40,
                "masking_model_id":"cirvanna-face-masker",
                "masking_model_revision":"b"*40,
                "masking_model_sha256":"c"*64,
                "masking_report_sha256":"d"*64,
                "issued_at":now.isoformat(),
                "expires_at":(now+datetime.timedelta(hours=1)).isoformat()
            }
            if attestation_overrides:
                attestation.update(attestation_overrides)
            attestation["signature_base64"]=base64.b64encode(private.sign(canonical_json(attestation))).decode("ascii")
            attestation_path=attestation_root/f"{split}.json"
            attestation_path.write_text(json.dumps(attestation,sort_keys=True,separators=(",",":")),encoding="utf-8")
            row["preprocessing_manifest_sha256"]=hashlib.sha256(attestation_path.read_bytes()).hexdigest()
            if preprocessing_path_traversal and index==0:
                row["preprocessing_manifest_path"]="../escape.json"
            rows.append(row)
        person_rights=self._rights(root,"person",personal=True,consent="verified")
        garment_rights=self._rights(root,"garment",personal=garment_personal,consent=garment_consent)
        annotations=root/"annotations.jsonl"
        def write_rows():
            annotations.write_text("".join(json.dumps(row,sort_keys=True)+"\n" for row in rows),encoding="utf-8")
        write_rows()
        attestation_digests=sorted(row["preprocessing_manifest_sha256"] for row in rows)
        manifest={
            "schema_version":"1.0","dataset_id":"cvi-vton-synthetic",
            "person_rights_manifest_sha256":hashlib.sha256(person_rights.read_bytes()).hexdigest(),
            "garment_rights_manifest_sha256":hashlib.sha256(garment_rights.read_bytes()).hexdigest(),
            "annotations_sha256":hashlib.sha256(annotations.read_bytes()).hexdigest(),
            "sample_count":len(rows),"pose_protocol_id":"pose-17-v1","mask_protocol_id":"garment-mask-v1",
            "split_manifest_sha256":split_manifest_digest(rows),
            "preprocessing_attestation_key_id":"training-privacy-key",
            "preprocessing_attestation_count":len(attestation_digests),
            "preprocessing_attestations_sha256":hashlib.sha256(json.dumps(attestation_digests,separators=(",",":")).encode()).hexdigest()
        }
        manifest_path=root/"dataset.json"; manifest_path.write_text(json.dumps(manifest))
        result=validate_dataset(
            manifest_path,annotations,media_root,person_rights,garment_rights,
            self._privacy_public_key_b64,"training-privacy-key"
        )
        return result,rows,manifest_path,annotations,media_root,person_rights,garment_rights

    def _validate_again(self,manifest_path,annotations,media_root,person_rights,garment_rights,public_key=None,key_id="training-privacy-key"):
        return validate_dataset(
            manifest_path,annotations,media_root,person_rights,garment_rights,
            self._privacy_public_key_b64 if public_key is None else public_key,key_id
        )

    def test_validates_two_rights_domains_and_signed_preprocessing_attestations(self):
        with tempfile.TemporaryDirectory() as temp:
            result,*_=self._fixture(Path(temp))
            self.assertEqual(result["status"],"validated_for_try_on_training_input_only")
            self.assertEqual(result["split_counts"],{"test":1,"train":1,"validation":1})
            self.assertEqual(result["preprocessing_attestation_count"],3)
            self.assertEqual(result["preprocessing_attestation_key_id"],"training-privacy-key")

    def test_rejects_subject_and_garment_family_split_leakage(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"subject clusters leak"):
                self._fixture(Path(temp),subject_leak=True)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"garment-family clusters leak"):
                self._fixture(Path(temp),garment_leak=True)

    def test_requires_signed_face_masking_and_valid_pose_channels(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"face masking"):
                self._fixture(Path(temp),face_masked=False)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"17 finite channels"):
                self._fixture(Path(temp),pose_channels=16)

    def test_rejects_unconsented_persons_in_garment_catalogue_images(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"depicted-person consent"):
                self._fixture(Path(temp),garment_personal=True,garment_consent="unknown")

    def test_rejects_media_and_attestation_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"traversal"):
                self._fixture(Path(temp),path_traversal=True)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"traversal"):
                self._fixture(Path(temp),preprocessing_path_traversal=True)

    def test_rejects_wrong_purpose_key_and_mask_protocol(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"purpose or consent scope"):
                self._fixture(Path(temp),attestation_overrides={"purpose":"virtual_try_on_inference"})
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"signing key ID"):
                self._fixture(Path(temp),attestation_overrides={"key_id":"untrusted-key"})
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"mask protocol"):
                self._fixture(Path(temp),attestation_overrides={"mask_protocol_id":"other-protocol"})

    def test_rejects_asset_and_subject_binding_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"exact dataset assets"):
                self._fixture(Path(temp),attestation_overrides={"asset_sha256":{"person_image":"e"*64}})
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"subject binding"):
                self._fixture(Path(temp),attestation_overrides={"subject_binding_sha256":"f"*64})

    def test_rejects_expired_and_duplicate_preprocessing_receipts(self):
        now=datetime.datetime.now(datetime.timezone.utc)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"expired or outside"):
                self._fixture(Path(temp),attestation_overrides={
                    "issued_at":(now-datetime.timedelta(days=2)).isoformat(),
                    "expires_at":(now-datetime.timedelta(days=1)).isoformat()
                })
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"receipt IDs must be unique"):
                self._fixture(Path(temp),duplicate_receipt=True)

    def test_dataset_manifest_binds_preprocessing_receipt_digest_and_count(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            _,_,manifest,annotations,media,person_rights,garment_rights=self._fixture(root)
            value=json.loads(manifest.read_text())
            value["preprocessing_attestations_sha256"]="f"*64
            manifest.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError,"dataset manifest preprocessing attestation digest mismatch"):
                self._validate_again(manifest,annotations,media,person_rights,garment_rights)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            _,_,manifest,annotations,media,person_rights,garment_rights=self._fixture(root)
            value=json.loads(manifest.read_text())
            value["preprocessing_attestation_count"]=False
            manifest.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError,"dataset manifest preprocessing attestation count mismatch"):
                self._validate_again(manifest,annotations,media,person_rights,garment_rights)

    def test_rejects_revoked_preprocessing_consent(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"consent is inactive or revoked"):
                self._fixture(Path(temp),attestation_overrides={"revocation_status":"revoked"})

    def test_rejects_tampered_attestation_and_untrusted_public_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            _,_,manifest,annotations,media,person_rights,garment_rights=self._fixture(root)
            attestation=media/"attestations"/"train.json"
            attestation.write_text(attestation.read_text()+" ")
            with self.assertRaisesRegex(ValueError,"attestation digest mismatch"):
                self._validate_again(manifest,annotations,media,person_rights,garment_rights)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            _,_,manifest,annotations,media,person_rights,garment_rights=self._fixture(root)
            other=Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
            with self.assertRaisesRegex(ValueError,"Ed25519 signature verification failed"):
                self._validate_again(manifest,annotations,media,person_rights,garment_rights,base64.b64encode(other).decode("ascii"))

    def test_requires_trusted_training_attestation_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            _,_,manifest,annotations,media,person_rights,garment_rights=self._fixture(root)
            with self.assertRaisesRegex(ValueError,"trusted training privacy-attestation public key"):
                validate_dataset(manifest,annotations,media,person_rights,garment_rights,"","")

if __name__=="__main__": unittest.main()
