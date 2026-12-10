"""Kubeflow Pipelines (KFP v2) version of the training workflow.

    prepare -> train -> evaluate -> [quality gate] -> register

Compile to YAML for a Kubeflow cluster:
    python pipelines/kubeflow/pipeline.py --compile pipelines/kubeflow/readmission_pipeline.yaml
Run locally with the KFP Docker runner (each step runs in its own container):
    python pipelines/kubeflow/pipeline.py --run-local
"""

import argparse
import os

from kfp import compiler, dsl

IMAGE = os.environ.get("PIPELINE_IMAGE", "readmission-pipeline:local")
DATA_URL = ("https://archive.ics.uci.edu/static/public/296/"
            "diabetes+130-us+hospitals+for+years+1999-2008.zip")


@dsl.container_component
def prepare_op(data_url: str, processed: dsl.Output[dsl.Dataset]):
    return dsl.ContainerSpec(image=IMAGE, command=["python", "-m", "readmission.prepare"],
                             args=["--input", data_url, "--output", processed.path])


@dsl.container_component
def train_op(processed: dsl.Input[dsl.Dataset], model: dsl.Output[dsl.Model], max_iter: int):
    return dsl.ContainerSpec(image=IMAGE, command=["python", "-m", "readmission.train"],
                             args=["--processed", processed.path, "--model-dir", model.path,
                                   "--max-iter", max_iter])


@dsl.container_component
def evaluate_op(processed: dsl.Input[dsl.Dataset], model: dsl.Input[dsl.Model],
                evaluation: dsl.Output[dsl.Artifact], passed: dsl.OutputPath(str), min_auc: float):
    return dsl.ContainerSpec(image=IMAGE, command=["python", "-m", "readmission.evaluate"],
                             args=["--processed", processed.path, "--model-dir", model.path,
                                   "--output", evaluation.path, "--min-auc", min_auc, "--passed-file", passed])


@dsl.container_component
def register_op(model: dsl.Input[dsl.Model], evaluation: dsl.Input[dsl.Artifact],
                registered: dsl.Output[dsl.Model]):
    return dsl.ContainerSpec(image=IMAGE, command=["python", "-m", "readmission.register"],
                             args=["--model-dir", model.path, "--evaluation", evaluation.path,
                                   "--registry", registered.path])


@dsl.pipeline(name="readmission-training", description="Hospital readmission model: train, gate, register")
def readmission_pipeline(data_url: str = DATA_URL, max_iter: int = 300, min_auc: float = 0.65):
    prep = prepare_op(data_url=data_url)
    train = train_op(processed=prep.outputs["processed"], max_iter=max_iter)
    ev = evaluate_op(processed=prep.outputs["processed"], model=train.outputs["model"], min_auc=min_auc)
    with dsl.If(ev.outputs["passed"] == "true", name="quality-gate"):
        register_op(model=train.outputs["model"], evaluation=ev.outputs["evaluation"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--compile", metavar="YAML")
    ap.add_argument("--run-local", action="store_true")
    ap.add_argument("--submit", metavar="KFP_HOST", help="e.g. http://localhost:8080 (port-forwarded ml-pipeline-ui)")
    ap.add_argument("--wait", action="store_true", help="with --submit: block until the run finishes")
    a = ap.parse_args()
    if a.submit:
        import kfp

        client = kfp.Client(host=a.submit)
        run = client.create_run_from_pipeline_func(readmission_pipeline, arguments={},
                                                   experiment_name="readmission", run_name="readmission-training")
        print("submitted run", run.run_id)
        if a.wait:
            result = client.wait_for_run_completion(run.run_id, timeout=1800)
            print("run state:", result.state)
    if a.compile:
        compiler.Compiler().compile(readmission_pipeline, a.compile)
        print("compiled ->", a.compile)
    if a.run_local:
        from kfp import local

        local.init(runner=local.DockerRunner(), pipeline_root="./local_outputs")
        readmission_pipeline()
