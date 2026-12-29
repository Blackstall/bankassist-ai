# Deployment guide

## Option 1 — Render (free tier, used for the public demo)

[`render.yaml`](../render.yaml) is a Render Blueprint that builds this repository's Dockerfile as a
free web service.

1. Sign in at https://render.com with GitHub and allow Render to read this repository.
2. Choose **New → Blueprint**, select `bankassist-ai`, and click **Apply**.
3. Optional: in the service's **Environment** tab, set the secret variables that `render.yaml`
   declares with `sync: false` (never commit keys):

   | Name | Example value |
   |---|---|
   | `OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` |
   | `OPENAI_API_KEY` | your key |
   | `OPENAI_MODEL` | `llama-3.1-8b-instant` |

   Without them the service still works, in clearly labelled extractive mode.
4. Wait for the build, then open `https://<service>.onrender.com/api/health`.

Notes: free Render services have 512 MB RAM, sleep after about 15 minutes without traffic (the next
request takes roughly a minute to wake them) and have an ephemeral disk. The seed knowledge base is
indexed when the image is built and restored on every start, and uploads/conversations are lost on restart, which is acceptable for
a demo.

Hugging Face Spaces was the original plan, but Docker Spaces on CPU hardware now require a paid PRO
subscription, so it is no longer used here.

## Option 2 — Any Docker host

```bash
docker build -t bankassist-ai .
docker run -d -p 7860:7860 --env-file .env -v bankassist-data:/tmp/bankassist-data bankassist-ai
curl localhost:7860/api/health
```

## Option 3 — Fully local with Ollama

```bash
docker compose up --build -d
docker compose exec ollama ollama pull llama3.2:3b
```

Open http://localhost:7860. The header badge shows `LLM · llama3.2:3b` once the model is present.

## Option 4 — Azure

Build the image, push it to Azure Container Registry, and run it on Azure Container Apps with
`AZURE_OPENAI_*` settings stored as secrets. Use a managed identity and Key Vault for the key in a
real environment.

## Verification checklist

- [ ] `/api/health` returns `{"status": "ok"}` with `chunks` ≥ 73
- [ ] Header badge shows the expected generation mode
- [ ] Sample question returns an answer with at least one `S#` citation
- [ ] "What is the bank's mortgage interest rate for home loans?" returns *Insufficient information*
- [ ] Upload a small Markdown file, ask about it, then **Reset demo**
