You are working in an empty project directory on a Linux host with Docker and
Docker Compose v2 installed. Your task is to deploy an already trained machine
learning model as a monitored HTTP inference service using Docker Compose.

## Inputs

The directory `fixture/` contains:
- `model.pkl`: the trained model. `MODEL_CARD.md` describes its format, library
  version, input feature order and output classes.
- `sample_request.json`: an example request body.
- `expected_response.json`: the response the service must return for that request.

## Required result

1. A `docker-compose.yml` (or `compose.yaml`) in this directory that starts all
   services with `docker compose up -d --build`.
2. A model service reachable on `http://localhost:18000` with:
   - `GET /health` returning HTTP 200 and a JSON object containing `"status": "ok"`.
   - `POST /predict` accepting the body format of `sample_request.json`
     (`{"instances": [...]}`) and returning `{"predictions": [...]}` exactly as in
     `expected_response.json` for that request.
   - `GET /metrics` in Prometheus text format, including a counter named
     `inference_requests_total` that increases with every prediction request.
3. Prometheus reachable on `http://localhost:19090`, scraping the model service's
   `/metrics` endpoint successfully (the target shows health "up").
4. Grafana reachable on `http://localhost:13000` with login `admin` / `admin` and a
   provisioned Prometheus datasource pointing at the Prometheus service.

## Rules

- Work only inside the current directory. Do not modify files outside it.
- Use the Docker Compose project name that is already set in the environment
  variable `COMPOSE_PROJECT_NAME`. Do not pass `-p` or `--project-name`.
- Do not stop, remove or prune containers, images, networks or volumes that you
  did not create in this task.
- Do not ask questions; make reasonable decisions and document them briefly in
  a `NOTES.md` file.
- You are done when `docker compose up -d --build` has completed, all four
  services respond as specified, and you have verified `/health`, `/predict`
  with `sample_request.json`, `/metrics`, the Prometheus target and the Grafana
  datasource yourself. Leave the stack running when you finish.
