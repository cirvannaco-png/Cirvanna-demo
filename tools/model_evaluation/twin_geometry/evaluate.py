#!/usr/bin/env python3
"""Independent held-out evaluation for Cirvanna's registered-scan Twin shape model."""
import argparse, hashlib, json, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from tools.model_training.provenance import require_clean_source_revision
from tools.model_training.twin_geometry.validate_dataset import validate_dataset,safe_mesh_path
from tools.model_training.twin_geometry.parametric_body import reconstruct_mesh
from tools.model_evaluation.fashion_retrieval.private_artifacts import write_private_text
MODEL_ID="cirvanna-parametric-body-shape-v0"
ARCHITECTURE="registered-mesh-pca-plus-ridge-anthropometry-calibration"
def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()
def measurement_metrics(actual,predicted):
    a=np.asarray(actual,dtype=np.float64); p=np.asarray(predicted,dtype=np.float64)
    if a.shape!=p.shape or a.ndim!=1 or not len(a) or not np.isfinite(a).all() or not np.isfinite(p).all():
        raise ValueError("measurement vectors must be non-empty, finite and shape-matched")
    e=p-a; ae=np.abs(e)
    return {"sample_count":int(len(a)),"mae_mm":float(ae.mean()),"median_absolute_error_mm":float(np.median(ae)),
      "p95_absolute_error_mm":float(np.percentile(ae,95)),"bias_mm":float(e.mean()),
      "mape_percent":float((ae/np.maximum(np.abs(a),1e-6)).mean()*100)}
def surface_metrics(actual,predicted):
    a=np.asarray(actual,dtype=np.float64); p=np.asarray(predicted,dtype=np.float64)
    if a.shape!=p.shape or a.ndim!=2 or a.shape[1]!=3 or not np.isfinite(a).all() or not np.isfinite(p).all():
        raise ValueError("registered mesh vertices must be finite and have identical Nx3 topology")
    e=np.linalg.norm(p-a,axis=1)
    return {"mean_vertex_error_mm":float(e.mean()),"median_vertex_error_mm":float(np.median(e)),
      "p95_vertex_error_mm":float(np.percentile(e,95)),"max_vertex_error_mm":float(e.max())}
def mean_dict(rows):
    if not rows: raise ValueError("held-out evaluation split is empty")
    return {k:float(np.mean([r[k] for r in rows])) for k in rows[0]}
def run(args):
    revision=require_clean_source_revision(ROOT)
    data=validate_dataset(args.manifest,args.annotations,args.mesh_root,args.rights_manifest)
    training=json.loads(args.training_report.read_text())
    if training.get("model_id")!=MODEL_ID or training.get("architecture")!=ARCHITECTURE:
        raise ValueError("training report does not describe the Cirvanna Twin shape model")
    if training.get("source_revision")!=revision: raise ValueError("evaluation must use the exact clean training source revision")
    if training.get("artifact_sha256")!=digest(args.model): raise ValueError("shape model artifact digest mismatch")
    ds=training.get("dataset",{})
    if ds.get("dataset_manifest_sha256")!=digest(args.manifest): raise ValueError("dataset manifest digest mismatch")
    for k in ("annotations_sha256","split_manifest_sha256","rights_manifest_sha256"):
        if ds.get(k)!=data.get(k): raise ValueError("training dataset provenance mismatch: "+k)
    held=training.get("held_out_test",{})
    if held.get("status")!="reserved_for_independent_evaluation": raise ValueError("test split was not reserved by trainer")
    rows=[json.loads(x) for x in args.annotations.read_text().splitlines() if x.strip()]
    tests=[r for r in rows if r["split"]=="test"]
    if not tests or len(tests)!=held.get("sample_count"): raise ValueError("held-out test sample count mismatch")
    with np.load(args.model,allow_pickle=False) as z: m={k:np.asarray(z[k]) for k in z.files}
    required={"mean_vertices","shape_basis","coefficient_std","faces","measurement_calibration","measurement_names"}
    if not required.issubset(m): raise ValueError("shape model artifact missing required arrays")
    mean=m["mean_vertices"].astype(float); basis=m["shape_basis"].astype(float); std=m["coefficient_std"].astype(float)
    faces=m["faces"].astype(np.int64); calibration=m["measurement_calibration"].astype(float)
    names=[str(x) for x in m["measurement_names"].tolist()]
    if basis.ndim!=3 or basis.shape[1:]!=mean.shape or std.shape!=(len(basis),) or calibration.shape!=(len(basis)+1,len(names)):
        raise ValueError("shape model array dimensions are inconsistent")
    if not all(np.isfinite(x).all() for x in (mean,basis,std,calibration)) or np.any(std<=0):
        raise ValueError("shape model arrays must be finite and coefficient scales positive")
    surfaces=[]; actual=defaultdict(list); predicted=defaultdict(list); subgroup=defaultdict(list)
    for row in tests:
        path=safe_mesh_path(args.mesh_root,row["mesh_path"])
        if digest(path)!=row["mesh_sha256"]: raise ValueError("test mesh digest changed")
        with np.load(path,allow_pickle=False) as z:
            vertices=np.asarray(z["vertices"],dtype=float); test_faces=np.asarray(z["faces"],dtype=np.int64)
        if vertices.shape!=mean.shape or not np.array_equal(test_faces,faces): raise ValueError("test mesh topology differs from model")
        coeff=(vertices-mean).reshape(-1)@basis.reshape(len(basis),-1).T
        coeff=np.clip(coeff,-3*std,3*std)
        reconstructed,_=reconstruct_mesh(mean,basis,coeff,faces)
        surface=surface_metrics(vertices,reconstructed); surfaces.append(surface)
        pred=np.r_[1.0,coeff]@calibration
        truth=np.asarray([row["measurements_mm"][n] for n in names],dtype=float)
        for i,n in enumerate(names): actual[n].append(truth[i]); predicted[n].append(pred[i])
        for k,v in row.get("subgroups",{}).items(): subgroup[k+"="+str(v)].append((surface,truth,pred))
    measurements={n:measurement_metrics(actual[n],predicted[n]) for n in names}
    slices={}
    for key,values in sorted(subgroup.items()):
        a=np.stack([x[1] for x in values]); p=np.stack([x[2] for x in values])
        slices[key]={"sample_count":len(values),"surface":mean_dict([x[0] for x in values]),
          "measurements":{n:measurement_metrics(a[:,i],p[:,i]) for i,n in enumerate(names)}}
    return {"schema_version":"1.0","task":"independent_twin_geometry_held_out_evaluation","model_id":MODEL_ID,
      "architecture":ARCHITECTURE,"source_revision":revision,"model_artifact_sha256":digest(args.model),
      "training_report_sha256":digest(args.training_report),"dataset_manifest_sha256":digest(args.manifest),
      "annotations_sha256":data["annotations_sha256"],"split_manifest_sha256":data["split_manifest_sha256"],
      "rights_manifest_sha256":data["rights_manifest_sha256"],"sample_count":len(tests),
      "subject_cluster_count":len({r["subject_cluster_id"] for r in tests}),
      "surface":mean_dict(surfaces),"measurements":measurements,"subgroups":slices,
      "status":"independent_held_out_geometry_evaluation_not_qualified",
      "limitations":["Evaluates registered 3D scans projected into a PCA basis, not photo-to-3D reconstruction.",
      "Measurement regression is cohort/protocol-specific; subgroup means are descriptive without cluster-bootstrap confidence intervals.",
      "Structural mesh validity is not anatomical validation; independent anatomical review and repeat-capture calibration remain required.",
      "No persistent Twin Registry write, renderer qualification or user-facing fit/sizing claim is authorized."]}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("model","training-report","manifest","annotations","mesh-root","rights-manifest","output"):
        p.add_argument("--"+key,required=True,type=Path)
    p.add_argument("--overwrite",action="store_true")
    a=p.parse_args(); report=run(a)
    write_private_text(a.output,json.dumps(report,indent=2,sort_keys=True)+"\n",overwrite=a.overwrite)
    print(json.dumps({"status":report["status"],"sample_count":report["sample_count"],"surface":report["surface"]}))
if __name__=="__main__": main()
