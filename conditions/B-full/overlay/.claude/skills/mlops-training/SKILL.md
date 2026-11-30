---
name: mlops-training
description: Reference architecture and reference implementation for training an ML model reproducibly with versioned data (LakeFS on an S3-compatible object store, SeaweedFS by default), experiment tracking and champion selection (MLflow) and a model registry with a champion alias. Use when asked to version data, train and track a model, select or register a champion, or export a registered model.
---

# MLOps training blueprint

The directory `blueprint/model_training/` contains a complete, tested training
workflow for an image classifier. Read `blueprint/model_training/README.md` first.

The scripts put their parent directory on `sys.path` and import each other as the
package `model_training`, so the directory has to keep exactly that name. Copy the
whole directory as `<somewhere>/model_training/` and put your data under
`model_training/data/train`, `data/val` and `data/test` (one directory per class;
`train.py` needs all three).

## How to run the workflow

1. Infrastructure: `blueprint/model_training/infra/docker-compose.yml` starts SeaweedFS
   (S3-compatible object storage, Compose profile `local-s3`), LakeFS (data versioning on
   top of the object store) and an MLflow tracking server with model registry. Copy it to
   the project root as `docker-compose.yml` (or merge its services into your own compose
   file there) and start it from the project root with
   `docker compose --profile local-s3 up -d --wait`; do not start it inside `blueprint/`
   (no `-p`; the project name comes from `COMPOSE_PROJECT_NAME`). Without the profile only
   LakeFS and MLflow start, against an existing S3 configured by the `S3_*` variables of
   `infra/.env.example` (`S3_ENDPOINT`, `S3_REGION`, `S3_ACCESS_KEY_ID`,
   `S3_SECRET_ACCESS_KEY`, `S3_FORCE_PATH_STYLE`, `S3_PRESIGNED_ENDPOINT`); the defaults
   fit the bundled store. Ports: MLflow 5000, LakeFS 8000, S3 (SeaweedFS) 8333.
2. Create a virtual environment and install `blueprint/model_training/requirements.txt`
   (includes `boto3`, which creates the bucket). The LakeFS helpers need only the CLI
   `lakectl` (https://github.com/treeverse/lakeFS/releases) on `PATH`; no S3 client CLI is
   needed. `lakectl local` requires the working directory to be a git repository.
3. Copy `model_training/.env.example` to `model_training/.env`. It configures
   `TRACKING_URI=http://127.0.0.1:5000`, `EXPERIMENT_NAME`, `CHAMPION_METRIC=validation_accuracy`,
   `MODEL_NAME`, `MODEL_ALIAS=champion`, the `LAKECTL_*` client variables and the
   host-side S3 settings `S3_HOST_ENDPOINT=http://127.0.0.1:8333`, `S3_REGION`,
   `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET` and `LAKEFS_REPO`.
4. Run, from the directory that contains `model_training/`:
   - `python model_training/setup_lakefs.py` (bucket, repository, initial data commit)
   - `python model_training/prepare_lakefs_branch.py` (branch `augmented`, local checkout)
   - `python model_training/data_augmentation.py` (5 augmented images per original)
   - `python model_training/commit_lakefs.py` (commits the data version; writes `data/.lakefs_ref.yaml`)
   - `python model_training/train.py` (MLflow run with autolog, logs the LakeFS commit as
     dataset input, tags the best run by `validation_accuracy` as champion)
   - `python model_training/mlflow_registry.py` (registers the champion, sets the alias)
   - `python model_training/export_champion.py --output-dir output` (`model.keras`,
     `classes.json`, `MODEL_CARD.md`)

## Small-data variant (repository-based, no server)

For small tabular or time-series data the blueprint's selection rule points to the
variant under `blueprint/model_training_small/`: a DVC pipeline (`dvc.yaml`: preprocess,
train, evaluate) with parameters in `params.yaml`, metrics and plots from DVCLive under
`dvclive/`, the raw file versioned with `dvc add`, experiments compared with
`dvc exp run --set-param train.epochs=15 --name more-epochs` and `dvc exp show`, the chosen
experiment applied with `dvc exp apply <name>`. `predict.py` scores raw rows with the trained
model and the persisted scaler (`models/scaler.joblib`). See its README.

## Architecture summary

Raw data -> LakeFS repository (S3 blockstore: SeaweedFS or an existing S3), branch per data change, commit id as the
data version -> training run in MLflow with parameters, metrics, dataset input (LakeFS commit)
and the model artifact -> champion selection by an independent validation metric, enforced
by `champion_validation.py` -> Model Registry version with alias `champion` -> export for
deployment (`model_deployment/` consumes the registry or the exported file). Tools are
configured by environment variables, not by editing code.

## Architecture documentation

Requirements, architecture, design decisions and limitations of this part of the blueprint are
described in `blueprint/docs/training-architecture.md`. Read it to understand what the implementation
is meant to achieve and why; use this skill and the code under `blueprint/` to realise it.
