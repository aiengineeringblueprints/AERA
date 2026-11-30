# Practices for model deployment and monitoring

This guide summarizes widely accepted principles for taking a trained model into operation:
packaging it, serving it, rolling out new versions safely and watching its behavior over time. It
is tool-neutral: products are named only as examples of a category, and the right choice depends
on latency requirements, traffic volume, hardware, data protection constraints and the skills of
the operating team.

## 1. From trained model to running service

Deployment turns a model artifact into a component that other systems can depend on. That
component has the same obligations as any production service: it must be available, respond
within agreed latency, fail predictably, be observable and be replaceable without disruption. In
addition, a model has obligations that ordinary software does not: its quality can degrade even
though its code has not changed, because the world that produces its inputs changes.

A good deployment workflow therefore answers these questions:

- Which exact model version is running, and where did it come from?
- How is the model packaged so that it runs identically in every environment?
- How do clients call it, and how does the platform know it is healthy?
- How is a new version rolled out, and how quickly can it be rolled back?
- How are operational problems and quality degradation detected?
- Who is allowed to deploy, call and inspect the model?

## 2. Packaging

### 2.1 Model formats

The serialized model should be in a format that the serving runtime can load reliably. Options
include framework-native formats (for example the saved-model formats of TensorFlow and Keras, or
serialized PyTorch modules), interchange formats such as ONNX that decouple training and serving
frameworks, compiled or optimized formats produced by inference engines (for example TensorRT or
OpenVINO), and generic serialization for classical models. Native formats keep full fidelity;
interchange and compiled formats can improve portability and speed but must be validated, since
conversion can change numerical results or drop unsupported operations.

Whatever the format, the package should be self-describing. Alongside the weights it should carry
the input and output schema, the label mapping or vocabulary, the preprocessing and postprocessing
specification, the model version and a pointer back to the registry entry or training run.

### 2.2 Containers

Container images are the dominant way to package serving code. An image bundles the runtime,
libraries, serving code and, optionally, the model itself. Two patterns are common:

- **Model baked into the image.** The image is fully self-contained and immutable, which
  simplifies reproducibility and offline environments, but every model update requires a new image.
- **Model loaded at startup.** The image contains only the serving code; the model is fetched from
  a registry or artifact store when the container starts. This decouples model and code releases
  but introduces a runtime dependency and requires startup checks.

Good image practice includes small base images, pinned dependency versions, running as a
non-root user, no credentials inside the image, and tagging images with immutable identifiers
rather than relying on mutable tags alone.

## 3. Serving patterns

### 3.1 Online and batch inference

- **Online (real-time) inference** answers individual requests synchronously, typically within
  milliseconds to a few seconds. It suits interactive applications and requires attention to
  latency, concurrency and availability.
- **Batch inference** processes large sets of inputs on a schedule and writes results to storage.
  It suits reports, scoring of databases and offline enrichment, and is often cheaper and simpler
  to operate.
- **Streaming inference** consumes events from a message queue and emits predictions continuously,
  sitting between the two.

The choice should follow the consumer's needs. Many use cases that appear to need real-time
answers can be served by precomputed batch results.

### 3.2 Interfaces

Online services usually expose a REST interface with JSON payloads, which is easy to consume and
debug, or a gRPC interface with binary payloads, which offers lower overhead and strict schemas.
Some serving frameworks support both. The interface should be versioned, validate inputs against
the declared schema, return clear error messages for malformed requests, and document limits such
as maximum payload size or batch size.

Examples of serving frameworks include general web frameworks wrapped around the model (such as
FastAPI or Flask), dedicated model servers (TensorFlow Serving, TorchServe, NVIDIA Triton Inference
Server), and higher-level platforms (BentoML, KServe, Seldon Core, Ray Serve, or the managed
endpoints of cloud providers). Dedicated servers add features such as dynamic batching, multiple
model versions and hardware acceleration; simpler wrappers are easier to understand and customize.

### 3.3 Health and readiness

A serving component should expose separate signals for:

- **Liveness:** the process is running and not deadlocked. Failure means it should be restarted.
- **Readiness:** the model is loaded and the service can answer requests. Failure means traffic
  should not be routed to it yet.
- **Startup:** for models that take a long time to load, a separate startup check avoids premature
  restarts.

Readiness should only report success after the model has actually been loaded and, ideally, after a
test prediction has succeeded. An informational endpoint that reports the loaded model name and
version is valuable for debugging and auditing.

### 3.4 Performance considerations

Latency and throughput depend on model size, hardware, batching and concurrency. Useful levers
include request batching, model quantization or pruning, using accelerators where justified,
caching repeated requests, and horizontal scaling. Load tests with realistic payloads should
establish capacity before a service goes live.

Resource requests and limits (processor, memory, accelerator share) should be derived from these
measurements rather than guessed, because both under- and over-provisioning are costly: too little
memory leads to crashes under load, while idle accelerators are an expensive way to buy headroom.
Autoscaling policies should use a signal that reflects actual load, such as concurrent requests or
queue length, and should account for the time a new instance needs to load the model. For
workloads with long idle periods, scaling to zero can save cost at the price of a cold-start delay
for the first request.

## 4. Deployment targets

### 4.1 Cloud

Managed cloud platforms offer elastic scaling, managed accelerators and integrated tooling. They
reduce operational effort and suit variable load. Trade-offs include ongoing cost at scale, data
residency and privacy constraints, network latency to on-premises systems and dependence on a
provider.

### 4.2 On-premises

Running models in an organization's own data center keeps data under direct control, which may be
required by regulation or policy, and can be cheaper for steady, high utilization. It requires the
team to operate hardware, orchestration, monitoring and security itself. Container orchestration
platforms such as Kubernetes or simpler single-host container runtimes are common foundations.

### 4.3 Edge

Deploying on devices, gateways or embedded hardware reduces latency, works without connectivity
and keeps data local. Constraints include limited compute and memory, heterogeneous hardware and
difficult updates. Edge deployment often requires model compression and dedicated runtimes (for
example TensorFlow Lite, ONNX Runtime or vendor-specific toolkits) and a strategy for remote
updates and fleet monitoring.

### 4.4 Hybrid arrangements

Many organizations combine targets, for example training in the cloud and serving on-premises, or
running a small model at the edge with a larger fallback in a data center. The packaging and
monitoring practices in this guide apply to each target; what changes is who operates the
infrastructure and how updates reach it.

## 5. Deployment automation and rollback

### 5.1 Automation

Deployments should be reproducible and triggered through an automated pipeline rather than
performed by hand. A typical pipeline builds the serving image, runs unit and integration tests,
validates the model against a held-out dataset and against performance thresholds, scans the image
for vulnerabilities, and then deploys to a staging environment before production. Infrastructure
and deployment definitions should be kept in version control (infrastructure as code), and the
GitOps pattern, in which the running state is continuously reconciled with a repository, is one
way to make every change reviewable.

Model promotion in a registry and service deployment should be linked: either the deployment
pipeline resolves a registry alias to a specific version and records it, or promotion in the
registry triggers the deployment pipeline.

### 5.2 Rollout strategies

- **Recreate:** stop the old version, start the new one. Simple, but causes downtime.
- **Rolling update:** replace instances gradually. No downtime, but old and new versions serve
  simultaneously for a period.
- **Blue/green:** run the new version alongside the old one, switch all traffic at once after
  checks pass, and keep the old environment ready for immediate switch-back.
- **Canary:** route a small fraction of traffic to the new version, compare its operational and
  quality metrics with the current version, and increase the share step by step.
- **Shadow (mirroring):** send a copy of live traffic to the new version without returning its
  answers to users, so that its behavior can be compared at no risk.
- **A/B testing:** split traffic deliberately to measure the business effect of two versions.

### 5.3 Rollback

Every deployment should have a tested rollback path. Rollback is easiest when the previous model
version and image remain available, when configuration identifies the model by an explicit version
or alias, and when the rollback decision is based on predefined criteria such as error rate,
latency or a quality metric falling outside a threshold. Automated rollback during canary rollouts
is a common practice. Database or schema changes that accompany a model update should be backward
compatible so that rolling back the model does not break consumers.

## 6. Operational monitoring

### 6.1 Metrics

Operational monitoring treats the model service like any other service. Commonly used signal sets
are the "golden signals" (latency, traffic, errors, saturation) and the RED method (rate, errors,
duration). For model services it is also useful to track model load time, batch sizes, queue
lengths, accelerator utilization and memory, and the number of requests per model version.

Latency should be reported as percentiles (for example median, 95th and 99th) rather than averages,
because averages hide slow tail requests.

### 6.2 Collection and dashboards

Metrics are typically exposed by the service and collected by a monitoring system. Examples
include Prometheus with Grafana, the OpenTelemetry ecosystem with various back ends, Datadog,
New Relic, Elastic, and the native monitoring of cloud providers. Dashboards should show the
current model version alongside its metrics, so that changes in behavior can be linked to
deployments. Structured logs and distributed tracing complement metrics when debugging individual
requests.

### 6.3 Alerting

Alerts should be based on symptoms that matter to users (for example error rate or latency above
the agreed objective) rather than on every internal fluctuation. Service level objectives provide a
principled basis for thresholds. Each alert should have an owner and a documented response, and
alert volumes should be reviewed so that important alerts are not drowned out.

## 7. Model and data monitoring

### 7.1 Why models degrade

A model assumes that production inputs resemble its training data. Over time this assumption
weakens:

- **Data drift (covariate shift):** the distribution of inputs changes, for example new sensors,
  seasons or user groups.
- **Concept drift:** the relationship between inputs and the correct output changes, for example
  changing customer behavior or new product types.
- **Data quality issues:** missing fields, changed units, corrupted images or upstream pipeline
  bugs.
- **Training-serving skew:** preprocessing in production differs from preprocessing during
  training.

### 7.2 What to monitor

- **Input statistics:** feature distributions, missing value rates, value ranges and schema
  conformance, compared with a baseline derived from training or validation data.
- **Output statistics:** distribution of predictions and confidence scores; a sudden shift in
  predicted classes is often the first visible symptom.
- **Quality metrics:** when ground truth becomes available (sometimes with delay), compute the same
  metrics used during model selection on recent production data.
- **Segment behavior:** performance for relevant subgroups, since average metrics can hide
  degradation in a minority segment.

Statistical tests and distances such as the Kolmogorov-Smirnov test, the population stability
index, Jensen-Shannon divergence or Wasserstein distance are commonly used to quantify drift.
Libraries and platforms such as Evidently, NannyML, WhyLabs, Alibi Detect and the monitoring
features of cloud ML platforms provide such checks. Thresholds should be tuned to avoid constant
false alarms.

### 7.3 Closing the loop

Monitoring is only useful if it leads to action. Typical responses are investigating upstream data
problems, collecting and labeling new data, retraining on a newer data version and promoting the
retrained model through the usual registry and rollout process. Logging a sample of inputs and
predictions, subject to privacy rules, provides the material for this feedback loop.

## 8. Security and governance basics

- **Authentication and authorization:** endpoints should require authentication, and access should
  follow least privilege, both for callers and for people who can deploy or modify models.
- **Secrets management:** credentials for registries, storage and databases belong in a secret
  manager or injected environment configuration, never in images or repositories.
- **Network exposure:** expose only the endpoints that are needed, use encrypted transport, and
  place internal services behind gateways.
- **Input validation and abuse protection:** validate payloads, limit request size and rate, and
  consider adversarial inputs relevant to the domain.
- **Supply chain:** scan images and dependencies for known vulnerabilities, use trusted base images
  and verify the integrity of model artifacts, since some serialization formats can execute code on
  load.
- **Privacy:** minimize logged personal data, respect retention rules and document data flows.
- **Auditability:** record who deployed which model version when, and keep that record together
  with the registry history and the model card.
- **Regulatory context:** depending on the domain and jurisdiction, requirements such as risk
  classification, human oversight and documentation obligations may apply.

## 9. Common pitfalls

- **Unclear model identity.** A service that cannot report which model version it runs makes
  incidents hard to diagnose.
- **Training-serving skew.** Reimplementing preprocessing in the serving code invites subtle
  differences. Share or package preprocessing with the model.
- **Readiness that lies.** Reporting ready before the model is loaded sends traffic to a service
  that fails.
- **No rollback plan.** Discovering during an incident that the previous version is gone is costly.
- **Mutable tags only.** Deploying a mutable image or model label without recording the resolved
  version breaks traceability.
- **Monitoring only infrastructure.** A service can be fast and error-free while its predictions are
  wrong. Monitor model behavior as well.
- **Alert fatigue.** Too many noisy alerts lead to important ones being ignored.
- **Credentials baked into images.** Anyone with access to the image gains access to the systems.
- **Premature complexity.** A full serving platform is not necessary for every use case; a simple,
  well-monitored service is often the better start.

## 10. Summary

A sound deployment workflow packages each model in a self-describing, versioned form, serves it
through a validated and versioned interface with honest health and readiness signals, chooses the
deployment target according to latency, data protection and operational constraints, automates
rollout with a strategy that limits risk and allows fast rollback, monitors both operational
signals and model behavior, and applies basic security and governance controls throughout. As with
training, the principles matter more than any particular tool.
