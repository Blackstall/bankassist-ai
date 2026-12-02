# Deployment guide

## Option 1 — Hugging Face Spaces (free, recommended for the public demo)

1. Sign in at https://huggingface.co and create a **New Space**:
   * Space name: `bankassist-ai`
   * SDK: **Docker** → Blank
   * Hardware: CPU basic (free)
2. Hugging Face reads Space settings from YAML front-matter at the top of the Space's `README.md`.
   In the Space repository (not the GitHub one), put this block at the very top of `README.md`:

   ```yaml
   ---
   title: BankAssist AI
   emoji: 🏦
   colorFrom: blue
   colorTo: gray
   sdk: docker
   app_port: 7860
   pinned: false
   license: mit
   short_description: RAG banking knowledge assistant with cited answers
   ---
   ```

3. Push the code:

   ```bash
   git remote add space https://huggingface.co/spaces/<hf-username>/bankassist-ai
   git push space main
   ```

4. In the Space → **Settings → Variables and secrets**, add **secrets** (never commit keys):

   | Name | Example value |
   |---|---|
   | `LLM_PROVIDER` | `openai` |
   | `OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` |
   | `OPENAI_API_KEY` | your key |
   | `OPENAI_MODEL` | `llama-3.1-8b-instant` |

   Without these the Space still works, in clearly labelled extractive mode.

5. Wait for the build, then open `https://<hf-username>-bankassist-ai.hf.space` and check
   `/api/health`.

Notes: free Spaces sleep after inactivity and their disk is ephemeral. The seed knowledge base is
re-indexed on every start, and uploads/conversations are lost on restart, which is acceptable for
a demo.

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
