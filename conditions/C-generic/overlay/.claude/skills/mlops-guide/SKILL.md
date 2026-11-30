---
name: mlops-guide
description: General guidance on MLOps good practice for training and deploying ML models, covering data versioning and lineage, experiment tracking, train/validation/test discipline, model selection, model registries, model cards, reproducibility, packaging, serving, rollout and rollback strategies, operational monitoring and drift monitoring. Use when asked to version data, train and track a model, select or register a model, document a model, or package, deploy, serve or monitor a model.
---

# MLOps practice guide

This skill points to two tool-neutral guides on good practice in the ML lifecycle. They explain
principles and trade-offs; they do not prescribe a technology stack or a concrete setup. Choose
tools according to the requirements, data volume, infrastructure and constraints of the project.

- `docs/training-practices.md` covers the path from raw data to a registered, documented model:
  data versioning approaches and their trade-offs by data size, data lineage, experiment tracking,
  train/validation/test discipline and leakage, model selection, model registries with stages or
  aliases, model cards, reproducibility and common pitfalls.
- `docs/deployment-practices.md` covers the path from a registered model to a monitored service:
  model formats and container packaging, online, batch and streaming serving, REST and gRPC
  interfaces, health and readiness signals, deployment targets (cloud, on-premises, edge),
  deployment automation, rollout strategies (blue/green, canary, shadow), rollback, operational
  monitoring, drift monitoring, security and governance, and common pitfalls.

Read the guide that matches the task before designing a solution. For work that spans both
training and deployment, read both; the handover point between them is a registered model version
with its metadata and documentation.

## Training checklist

- **Data versions are immutable.** Every dataset used for training, validation or testing has a
  version or fingerprint that cannot change afterwards.
- **Lineage is recorded.** Each derived dataset (cleaned, augmented, split) records its parent
  version and the transformation and parameters that produced it.
- **The versioning approach fits the data.** Content hashes and snapshots for small data;
  Git-based tools or versioned object stores as size, change frequency and team size grow.
- **Every run is tracked.** Parameters, per-step and final metrics, data versions, code revision,
  environment and artifacts are logged to a central tracking system.
- **Splits are fixed and leak-free.** Splits are created once, versioned with the data, respect
  groups and time where relevant, and preprocessing statistics come from training data only.
- **Selection uses validation data.** The selection metric is defined before training, fits the
  objective, and is computed on the validation set; the test set is used only for the final
  estimate.
- **The selection rule is explicit.** The rule that picks the model is documented and applied
  consistently, so the choice can be reproduced from the tracked runs.
- **Selected models are registered.** Each registered version links to its run and data version
  and carries schema, preprocessing, metrics and limitations as metadata.
- **Promotion is traceable.** An alias or stage marks the version in use; promotions record who,
  when and why, and the previous version stays available.
- **A model card exists.** It describes intended use, training data, performance, limitations and
  usage, and is stored with the model.
- **Runs are reproducible.** Seeds are set and logged, dependencies are pinned, the environment is
  defined in version control or a container image, and the resolved configuration is logged.
- **Secrets stay out of code.** Credentials for storage and tracking services come from the
  environment or a secret manager.

## Deployment checklist

- **The package is self-describing.** The model artifact comes with schema, label mapping or
  vocabulary, preprocessing and postprocessing, version and a link to its registry entry.
- **The format is validated.** Converted or compiled models are checked against the original for
  numerical agreement on held-out data.
- **The image is lean and immutable.** Pinned dependencies, a non-root user, no embedded
  credentials, and an immutable identifier recorded at deployment.
- **The serving pattern fits the consumer.** Online, batch or streaming inference is chosen from
  latency and volume needs, not by default.
- **The interface is explicit.** Requests are validated against a versioned schema, errors are
  clear, and limits are documented.
- **Health signals are honest.** Liveness, readiness and, if needed, startup checks are separate;
  readiness reports success only after the model is loaded and a test prediction succeeds; the
  running model version is queryable.
- **Capacity is measured.** Load tests establish latency percentiles and throughput; resource
  limits and autoscaling follow from these measurements.
- **The target matches the constraints.** Cloud, on-premises, edge or hybrid is chosen with data
  protection, latency, cost and operating effort in mind.
- **Rollout is automated and gradual.** A pipeline builds, tests and validates before deploying;
  blue/green, canary or shadow rollouts limit risk.
- **Rollback is tested.** The previous model and image remain available, and rollback criteria
  are defined in advance.
- **Operations are monitored.** Latency percentiles, traffic, errors and saturation are collected
  per model version, shown on dashboards and alerted on against service level objectives.
- **Model behavior is monitored.** Input and output distributions are compared with a training
  baseline, quality metrics are computed when ground truth arrives, and findings feed retraining.
- **Access is controlled.** Endpoints require authentication, least privilege applies to callers
  and deployers, transport is encrypted, and deployments are auditable.
