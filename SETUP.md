# Setup

This guide takes you from a fresh clone to a running study app, the offline demo, the CLI and the optional LLM.

## Requirements

- Python 3.11, 3.12 or 3.13
- Git
- About 100 MB of disk for the virtual environment
- No GPU, no API keys and no model downloads for the default setup
- A current browser (Chrome, Edge, Firefox or Safari)

## 1. Clone

```bash
git clone https://github.com/IamSaketKukatkar/recall.git
cd recall
```

## 2. Create a virtual environment and install

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

If PowerShell refuses to run the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `.venv\Scripts\activate.bat` from `cmd.exe`.

The `dev` extra adds pytest, ruff and httpx. For a runtime-only install use `pip install -e .`.

## 3. Run the web app

```bash
python -m recall serve --port 8110
```

Open <http://127.0.0.1:8110>. Use `--host` to listen elsewhere (for example `--host 0.0.0.0` on a trusted network).

Your decks, cards and reviews are stored in `./.recall/recall.db`, relative to where you start the server. Set `RECALL_HOME` to keep them elsewhere.

## 4. Demo mode

```bash
python -m recall serve --port 8110 --demo
```

Demo mode deletes and recreates `.recall/demo.db` on every start (your real `recall.db` is never touched), builds 16 verified questions from each bundled chapter, and runs a simulated learner over the SM-2 queue for the past nine days so the progress view has data. The UI shows a "Demo mode" banner and the progress page says the history is simulated.

A two-minute tour:

1. **Study.** Answer the first card with `1`-`4`. The correct option turns lime; a wrong pick is marked and the right answer shown. Press `S` (or **Source**) to open the drawer with the cited sentence highlighted in the chapter and the six verifier checks it passed. `Esc` closes it, `Space` moves on.
2. For fill-in-the-blank and short-answer cards, press `Space` to flip, then grade your recall with `1` Again, `2` Hard, `3` Good or `4` Easy. Each button shows the interval SM-2 will set.
3. **Library.** Open **Questions** on a deck, then **Rejected by the verifier** to see every dropped candidate and why. **Anki CSV** downloads the deck.
4. **Create.** Pick **Sample chapter**, choose one, and generate. Or paste your own notes, or upload a PDF or DOCX chapter.
5. **Progress.** Streak, accuracy, a 14-day activity chart, weak topics and every topic's accuracy.

Use the sun, moon and screen buttons in the header to choose Light, Dark or System. The choice is saved in your browser.

## 5. CLI

| Command | What it does |
| --- | --- |
| `python -m recall serve --port 8110 [--demo]` | Start the web app. |
| `python -m recall generate notes.pdf` | Print verified questions, each with its answer, topic and cited sentence. Accepts `.pdf`, `.docx`, `.md`, `.txt`, `-` for stdin, or `sample:<slug>`. |
| `python -m recall generate notes.pdf -n 20` | Ask for up to 20 questions (default 12). |
| `python -m recall generate notes.pdf --types mcq,tf` | Limit the question types (`mcq`, `cloze`, `short`, `tf`). |
| `python -m recall generate notes.pdf --show-rejected` | Also print each rejected candidate and the reasons. |
| `python -m recall generate notes.pdf --json` | Machine-readable output, including rejected candidates. |
| `python -m recall generate notes.pdf --save` | Store the result as a deck in `RECALL_HOME/recall.db` to study in the UI. |
| `python -m recall generate notes.pdf --llm` | Also ask the optional LLM (see below). |
| `python -m recall evaluate` | Verifier precision and recall on the labelled set, plus generation statistics on the samples. |
| `python -m recall evaluate --ablation` | Also re-run with each check switched off. |
| `python -m recall evaluate --labelled my.jsonl --json` | Evaluate your own labelled file. |

The bundled samples are `photosynthesis`, `indian-constitution` and `neural-networks`. After `pip install -e .` the same commands are available as `recall ...`.

### Writing notes that work well

- Use Markdown headings (`## Light reactions`). They become topics, which is how weak areas are tracked.
- Write full sentences. Each question cites exactly one sentence, so a fact split across two sentences cannot be used.
- Sentences that start with "It", "This" or "They" are skipped because they make no sense on their own.

### Labelled set format

One JSON object per line. `doc` is a sample slug; `source` must be copied from that sample.

```json
{"id": "p02", "doc": "photosynthesis", "type": "mcq", "prompt": "Chlorophyll absorbs mostly red and _____ light.", "answer": "blue", "options": ["blue", "green", "yellow", "orange"], "source": "Chlorophyll absorbs mostly red and blue light.", "label": "good"}
```

Bad items also carry a `defect` name, which is used for the per-defect table.

## 6. Optional LLM

Recall talks to any server that implements the OpenAI-compatible `/chat/completions` API. Nothing is sent anywhere unless you set these variables **and** tick "Also ask the optional LLM" in **Create** (or pass `--llm`). The model is asked for questions that quote their source sentence; every question then goes through the same verifier, and any quote that is not in your notes fails the citation check. If the endpoint fails, Recall falls back to rule-based questions and tells you why.

### Hosted provider example

```bash
export RECALL_LLM_BASE_URL="https://api.openai.com/v1"
export RECALL_LLM_API_KEY="your-api-key"
export RECALL_LLM_MODEL="gpt-4o-mini"
```

Any other OpenAI-compatible provider works the same way: set its base URL (ending in `/v1` or whatever prefix it documents), key and model name.

### Local example with Ollama

```bash
ollama pull llama3.1:8b
export RECALL_LLM_BASE_URL="http://localhost:11434/v1"
export RECALL_LLM_MODEL="llama3.1:8b"
```

No API key is needed for Ollama. On Windows PowerShell use `$env:RECALL_LLM_MODEL = "llama3.1:8b"` instead of `export`.

Restart the server after setting the variables. Then:

```bash
python -m recall generate sample:neural-networks --llm --show-rejected
```

### Environment variables

| Variable | Default | Used for |
| --- | --- | --- |
| `RECALL_LLM_BASE_URL` | unset | Base URL of an OpenAI-compatible chat API. |
| `RECALL_LLM_API_KEY` | unset | Bearer token for that API. Leave unset for local servers. |
| `RECALL_LLM_MODEL` | unset | Chat model name. |
| `RECALL_HOME` | `./.recall` | Folder for `recall.db` (your decks and reviews) and `demo.db`. |

The UI only reports whether the LLM is configured; it never shows the key.

## 7. Tests and lint

```bash
pytest            # runs offline in a few seconds; HTTP to the LLM is mocked
ruff check .
ruff format --check .
```

CI runs the same commands on Python 3.11, 3.12 and 3.13 (`.github/workflows/ci.yml`).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Address already in use` on start | Another process holds port 8110. Pick another with `--port 8111`, or stop the other process (`lsof -i :8110` on macOS/Linux). |
| `ModuleNotFoundError: No module named 'recall'` | Activate the virtual environment and run `pip install -e .` from the repository root. |
| "Not enough text to make questions from" for a PDF | The PDF is probably scanned images. Run OCR first or paste the text. |
| Very few questions from your notes | The verifier only keeps what one sentence can prove. Use full sentences, avoid starting sentences with pronouns, and add headings. `generate --show-rejected` shows what was dropped and why. |
| "Optional LLM is not configured" | Set `RECALL_LLM_BASE_URL` and `RECALL_LLM_MODEL`, then restart the server. |
| LLM questions all rejected for citation | The model paraphrased its quotes. Try a stronger model or a lower temperature; quotes must match the notes word for word (case and spacing are ignored). |
| Connection errors with an endpoint | Check that the base URL includes the API prefix (for example `/v1`) and that `curl $RECALL_LLM_BASE_URL/models` responds. |
| Anki shows everything in one field | Use File > Import in Anki 2.1.55 or later, which reads the header lines in the CSV. |
| Demo progress resets | That is intended: `--demo` rebuilds `demo.db` on every start. Run without `--demo` to keep your own history. |
| Want a clean slate | Stop the server and delete the `.recall` folder (or your `RECALL_HOME`). |
