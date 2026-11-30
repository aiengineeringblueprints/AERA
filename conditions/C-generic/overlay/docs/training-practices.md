# Practices for ML training workflows

This guide summarizes widely accepted principles for building machine learning training workflows
that are traceable, reproducible and maintainable. It is tool-neutral: products are named only as
examples of a category, and the right choice always depends on team size, data volume, existing
infrastructure and regulatory context.

## 1. Why training workflows need engineering discipline

A trained model is the product of three inputs: code, data and configuration. Traditional software
engineering has mature practices for versioning code, but in machine learning the data and the
configuration change the resulting artifact just as much as the code does. A model that cannot be
traced back to the exact data and settings that produced it cannot be debugged, audited or
reliably improved.

Typical questions that a well-engineered training workflow should be able to answer at any time:

- Which dataset version was this model trained on, and how was that dataset produced?
- Which hyperparameters, code revision and library versions were used?
- How did this model compare to the alternatives that were trained at the same time?
- Why was this particular model chosen for production, and by whom?
- Can the same model be rebuilt from scratch if the artifact is lost?

If any of these questions can only be answered from memory or from a personal notebook, the
workflow carries hidden risk. The practices below address each question in turn.

## 2. Data versioning and lineage

### 2.1 Why it matters

Data changes constantly: new samples arrive, labels are corrected, preprocessing steps are
modified, and outliers are removed. Without versioning, a performance change between two models
cannot be attributed to code or to data. Data lineage extends versioning by recording how each
dataset version was derived: from which source, through which transformation steps, with which
parameters. Lineage is essential for debugging (tracing a model error back to a faulty labeling
batch), for compliance (showing that personal data was removed on request) and for collaboration
(knowing which variant of a dataset a colleague used).

A useful mental model is that every model should carry a pointer to an immutable data version,
and every data version should carry a pointer to its parent version and the transformation that
produced it.

### 2.2 Approaches

There are several families of approaches, which can also be combined.

**Content hashes and manifests.** The simplest approach computes a cryptographic hash over the
dataset content (for example over every file, then over the sorted list of file hashes) and stores
that fingerprint with the model. A manifest lists every file with its hash and size. This makes it
possible to verify that two datasets are identical and to detect silent changes. It does not by
itself store old versions; the data still has to be retained somewhere.

**Git-based tools.** Tools such as DVC and Git LFS keep small pointer files in the code repository
while the actual data lives in external storage. Data versions then follow the familiar commit
history of the code, which makes it natural to check out matching code and data together. These
tools fit teams already comfortable with Git and datasets that change in discrete steps.

**Versioned object stores and data lakes.** Tools such as LakeFS, Pachyderm, or table formats like
Delta Lake and Apache Iceberg provide versioning directly at the storage layer. Some offer branch
and commit semantics over object storage, often with copy-on-write so that unchanged objects are
not duplicated. Others record snapshots of tables. These approaches scale to large datasets and
support multiple users working on isolated branches of the data.

**Snapshot and naming conventions.** Some teams simply write each dataset version to a new,
immutable location with a date or version suffix and never modify it afterwards. This is easy to
understand but relies on discipline and can waste storage.

### 2.3 Trade-offs by data size and change pattern

- **Small datasets (up to a few gigabytes).** Almost any approach works. Content hashes plus
  immutable snapshots are often sufficient; Git-based tools add convenient history.
- **Medium datasets (tens to hundreds of gigabytes).** Deduplication becomes important.
  Git-based tools with a remote cache, or versioned object stores, avoid copying unchanged files.
- **Large datasets (terabytes and beyond) or many concurrent users.** Storage-layer versioning
  with zero-copy branching is usually preferable, because pulling full copies to local machines is
  impractical.
- **Streaming or continuously growing data.** Versioning may be expressed as time windows or
  partition ranges rather than discrete commits; the key requirement is that a training run records
  exactly which window it consumed.

Other selection criteria include support for the data sources in use (files, object storage,
databases), access control, a user interface for browsing versions, maturity of the project, open
licensing, and the effort required to operate the tool.

### 2.4 Lineage in practice

Regardless of the tool, lineage becomes useful only if it is recorded automatically. Good practice
is to have each preprocessing or augmentation step read an explicit input version and write an
explicit output version, and to store the transformation parameters alongside. Manual copying of
files between folders breaks lineage and should be avoided.

## 3. Experiment tracking

### 3.1 What to record

An experiment tracking system records every training run in a central place. At a minimum, each
run should capture:

- **Parameters:** hyperparameters, model architecture choices, preprocessing settings and random
  seeds.
- **Metrics:** training and validation metrics, ideally per epoch or per step, plus final values.
- **Data identity:** the version or fingerprint of every dataset used for training, validation
  and testing.
- **Code identity:** the revision of the code repository, and a flag if uncommitted changes were
  present.
- **Environment:** framework and library versions, hardware type, and operating system.
- **Artifacts:** the trained model itself, plots such as learning curves and confusion matrices,
  and any auxiliary files needed to use the model (for example label mappings or tokenizers).

Examples of tools in this category are MLflow, Weights & Biases, Neptune, ClearML, Comet and
Aim. They differ in hosting model (self-hosted or software as a service), user interface, pricing,
integration with specific frameworks and support for team features. Many frameworks offer
automatic logging that captures parameters and metrics with little code change; this reduces the
risk of forgetting to log something but should be checked for completeness.

### 3.2 Organizing runs

Runs are commonly grouped into experiments or projects, one per modeling question. Consistent
naming, tags (for example the purpose of a run or the person responsible) and descriptions make it
possible to find runs months later. Failed and aborted runs should be kept or explicitly marked,
since knowing what did not work is valuable.

### 3.3 Comparing runs

The main value of tracking lies in comparison. A good tracking setup allows sorting and filtering
runs by metrics, plotting metrics of several runs side by side, and viewing parameter differences.
Comparisons are only meaningful when runs share the same data version and the same metric
definitions, so these should be visible in the comparison view.

## 4. Train, validation and test discipline

### 4.1 The three splits

- **Training set:** used to fit model parameters.
- **Validation set:** used to tune hyperparameters, choose architectures and decide when to stop
  training.
- **Test set:** used once, at the end, to estimate how the selected model will perform on unseen
  data.

The test set loses its value as an unbiased estimate as soon as it influences any decision. If a
team repeatedly checks test performance and adjusts the model, the test set effectively becomes a
second validation set, and reported performance will be optimistic.

### 4.2 Preventing leakage

Data leakage occurs when information from the validation or test data reaches the training
process. Common forms include:

- Duplicate or near-duplicate samples appearing in more than one split.
- Preprocessing statistics (for example normalization means) computed on the full dataset before
  splitting.
- Data augmentation applied before splitting, so that augmented versions of a test sample appear
  in training.
- Temporal leakage, where future information is used to predict the past.
- Group leakage, where samples from the same person, device or document appear in several splits.

Splits should be created once, versioned together with the data, and reused across runs.
Splitting should respect groups and time when the problem requires it.

### 4.3 Model selection

Model selection should be based on a metric chosen before training begins, computed on the
validation set, and aligned with the business objective. Accuracy alone can mislead for
imbalanced classes; precision, recall, F1, area under the curve, calibration or cost-weighted
metrics may be more appropriate. When differences between candidates are small, it is worth
considering variance across seeds or cross-validation folds rather than trusting a single number.
The selection rule should be documented and, ideally, enforced automatically so that the chosen
model is reproducible from the recorded runs.

## 5. Model registries

### 5.1 Purpose

A model registry is a central catalog of trained models intended for use beyond experimentation.
Each registered model has a name and a sequence of versions; each version links to its artifact
and to the training run that produced it, so that lineage continues from data through training to
the deployable model. Examples include the registries built into MLflow, Weights & Biases,
Neptune, cloud ML platforms (such as Amazon SageMaker, Azure Machine Learning or Vertex AI) and
general artifact repositories used for this purpose.

### 5.2 Stages and aliases

Registries typically offer a way to mark which version should be used for a particular purpose.
Older designs use fixed lifecycle stages such as staging, production and archived. Newer designs
favor flexible aliases or tags, for example a label naming the current production model, with
consumers resolving the alias at load time. Aliases decouple consumers from specific version
numbers: promoting a new model or rolling back becomes a matter of moving the alias rather than
changing consumer configuration.

Good practice for promotion:

- Promotion should follow a defined rule (for example "best validation metric among runs on the
  current data version, provided it exceeds the current production model").
- Promotion should be recorded with who promoted the model, when and why.
- Only one version should hold a given alias at any time, and the previous holder should remain
  available for rollback.
- Where risk is high, promotion should require a human approval step.

### 5.3 Metadata

Each registered version should carry enough metadata to be used without consulting the original
author: input and output schema, expected preprocessing, framework version, performance on
validation and test data, the data version, and known limitations.

## 6. Model documentation

Model cards are a widely used format for documenting a model in a structured, human-readable way.
A model card commonly covers:

- **Model details:** type, version, owners, date, license.
- **Intended use:** the tasks and users the model was built for, and uses that are explicitly out
  of scope.
- **Training data:** source, version, size, known biases and preprocessing.
- **Performance:** metrics on held-out data, broken down by relevant subgroups where possible.
- **Limitations and risks:** known failure modes, fairness considerations and circumstances under
  which the model should not be trusted.
- **How to use:** input format, output format and any required pre- or postprocessing.

Model cards are most useful when generated or updated automatically from the tracked metadata and
stored together with the model artifact, so that documentation cannot drift from reality. Similar
structured documents exist for datasets (often called datasheets or data cards).

## 7. Reproducibility

Full bit-for-bit reproducibility of training is not always achievable, especially on GPUs, but the
goal is to make results reproducible within a known tolerance and to make every source of
variation explicit.

### 7.1 Randomness

Set and record seeds for every random number generator involved: the language runtime, numerical
libraries and the ML framework. Note that data loading with multiple workers, non-deterministic
GPU kernels and distributed training can still introduce variation. Many frameworks offer a
deterministic mode that trades speed for repeatability; whether to use it depends on the use case.

### 7.2 Environments

Pin exact versions of all dependencies, not just top-level packages, using lock files provided by
the package manager of choice. Record hardware and driver versions, because numerical results can
differ between accelerator generations. Keep the environment definition in version control next
to the code.

### 7.3 Containers

Container images package the operating system libraries, runtime and dependencies into a single
immutable unit. Building training jobs from a versioned image, and recording the image digest in
the tracking system, makes it possible to rerun a job years later. Containers also help move
training between a laptop, an on-premises server and a cloud cluster without environment drift.

### 7.4 Configuration

Keep all settings that influence training in explicit, versioned configuration rather than in
hard-coded values scattered through the code. Log the fully resolved configuration of every run.
Configuration composition tools (for example Hydra, or plain structured configuration files with
validation) help manage variants without duplication.

### 7.5 Pipelines and orchestration

As workflows grow, individual steps (ingestion, validation, preprocessing, training, assessment,
registration) are often expressed as a pipeline of explicit steps with declared inputs and
outputs. Orchestrators such as Airflow, Kubeflow Pipelines, Prefect, Dagster, Argo Workflows or the
pipeline features of the data versioning tools can then rerun only the steps whose inputs changed,
and they naturally record lineage.

## 7a. Repository-based workflows for small data

Not every training workflow needs servers. When the dataset is small enough to live next
to the code, a repository-based workflow gives the same guarantees as a tracking server
with far less operation: everything that describes an experiment is a file under version
control, and a colleague reproduces a result with a checkout and one command.

**Version the data by content, not by name.** Record a content hash of every raw file in a
tracked file (a manifest, a pointer file, or the metadata of a data-versioning tool) and keep
the file itself out of the repository history. Two runs on "the same file" are only the same
experiment when their hashes agree, and a changed file is a new version even under the same
name. Every experiment record names the hash it was trained on.

**Define the pipeline as data.** Write the steps (preprocess, train, evaluate) with their
inputs, outputs and parameters into one pipeline file that a tool or a short script executes.
Steps whose inputs did not change are skipped; a step whose input changed reruns together
with everything downstream. Keep the hyperparameters in one parameters file that the steps
read, so that an experiment is a change to that file, not to the code.

**Record every experiment.** Keep a tracked record with one entry per run: a name, the
parameters, the metrics on the validation split, the data version, and a mark on the run
that was selected. Compare at least two runs with different parameters before selecting one;
the selected run is the one with the best validation metric, never the best test metric.
A run whose record is missing did not happen as far as the repository is concerned.

**Persist the whole inference path.** A trained model is only usable with the same
preprocessing it was trained with. Persist fitted preprocessing objects (scalers, encoders,
feature order) next to the model and ship an entry point that turns raw rows into
predictions; test it on a handful of rows before handing over. A model file without its
preprocessing is a research artefact, not a deliverable.

**Reproduce from a clean checkout.** Provide a single command that rebuilds the selected
model from the raw data and the recorded parameters, and run it once from a fresh clone
before declaring the work done. If the command needs a manual step, that step belongs in
the pipeline. The model card names the selected experiment and the data version, so that
the artefact and its record point at each other.

**Commit everything that is not data.** Pipeline, parameters, experiment record, model
card, prediction and reproduction entry points and the hash of the data are tracked; virtual
environments, caches, intermediate arrays and the data itself are ignored. A clean working
tree at hand-over is part of the deliverable.

## 8. Common pitfalls

- **Untracked data changes.** Overwriting a dataset in place destroys the ability to reproduce
  earlier models. Treat dataset versions as immutable.
- **Testing on the test set repeatedly.** This produces optimistic estimates. Reserve the test set
  for the final check.
- **Selecting the model on training metrics.** Training metrics reward overfitting. Select on
  validation data.
- **Logging only the final metric.** Without curves and parameters, runs cannot be understood or
  compared later.
- **Local-only artifacts.** Models saved only on one machine are easily lost. Store artifacts in
  shared, backed-up storage linked from the tracking system.
- **Manual promotion without record.** Copying a model file to a production folder by hand leaves
  no trace of why or when. Use a registry with recorded promotion.
- **Credentials in code or configuration under version control.** Access keys for storage and
  tracking services belong in environment variables or a secret manager.
- **Environment drift.** Unpinned dependencies can silently change model behavior between runs.
- **Missing preprocessing in the artifact.** A model that requires a specific resizing,
  tokenization or normalization is unusable without it. Package or document preprocessing with
  the model.
- **Over-engineering early.** A heavyweight platform can slow a small team down. Start with the
  simplest setup that answers the traceability questions in section 1 and grow as needs become
  clear.

## 9. Summary

A sound training workflow versions data immutably and records lineage, tracks every run with its
parameters, metrics, data and code identity, respects a strict separation of training, validation
and test data, selects models by a predefined validation criterion, registers selected models
with rich metadata and a clear promotion mechanism, documents each model in a model card, and makes
every run reproducible through pinned environments, containers and explicit configuration. The
specific tools matter less than applying these principles consistently.
