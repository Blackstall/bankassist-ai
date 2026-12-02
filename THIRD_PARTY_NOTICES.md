# Third-party notices

## Design reference

The overall retrieve-then-generate design (source-labelled prompts, citation
markers, follow-up query rewriting) was studied from the Microsoft
**azure-search-openai-demo** sample (https://github.com/Azure-Samples/azure-search-openai-demo),
which is published under the MIT License:

> MIT License — Copyright (c) 2023 Azure Samples
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
> associated documentation files (the "Software"), to deal in the Software without restriction,
> including without limitation the rights to use, copy, modify, merge, publish, distribute,
> sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions: The above copyright notice and this
> permission notice shall be included in all copies or substantial portions of the Software.
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

BankAssist AI does not copy source files from that repository. Its backend, ingestion
pipeline, local vector store, relevance gate, prompts, evaluation harness and user interface
were written independently for this project. The notice above is retained as an
acknowledgement of the reference architecture.

## Runtime dependencies

| Component | Licence |
|---|---|
| FastAPI, Starlette, Pydantic | MIT |
| Uvicorn | BSD-3-Clause |
| FastEmbed (Qdrant) | Apache-2.0 |
| BAAI/bge-small-en-v1.5 embedding model | MIT |
| ONNX Runtime | MIT |
| NumPy | BSD-3-Clause |
| pypdf | BSD-3-Clause |
| HTTPX | BSD-3-Clause |
| React, React DOM | MIT |
| Vite | MIT |
| IBM Plex Sans / Mono (Google Fonts) | SIL Open Font License 1.1 |
| fpdf2 (dev only, synthetic PDF generation) | LGPL-3.0 |
