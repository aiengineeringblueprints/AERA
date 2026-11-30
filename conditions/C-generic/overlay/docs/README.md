# MLOps practice guides

The guides in this directory describe general, tool-neutral good practice for two parts of the ML
lifecycle:

| Part | Guide | Usage |
|---|---|---|
| Training: data versioning and lineage, experiment tracking, model selection, model registry, model documentation, reproducibility | [training-practices.md](training-practices.md) | skill `mlops-guide` |
| Deployment: packaging, serving, deployment targets, rollout and rollback, operational monitoring, drift monitoring, security | [deployment-practices.md](deployment-practices.md) | skill `mlops-guide` |

Each guide explains why a practice matters, outlines the main approaches with their trade-offs,
names typical tools only as examples of a category, and closes with common pitfalls and a short
summary. The guides do not prescribe a specific technology stack; choices should follow the
requirements, scale and constraints of the project at hand. The training guide ends where a
selected model has been registered and documented; the deployment guide starts from such a
registered model.
