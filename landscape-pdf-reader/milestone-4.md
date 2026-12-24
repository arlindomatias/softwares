# Milestone 4: document chat

Checked on 2026-12-23 and 2026-12-24 with `Methods.pdf` from `bench/make_fixture.py`.
Windows ran on private displays with real pointer and key input.
A local stub stood in for the AI service. The user tried a real one.

## Exit test

Ask about a selection and a distant chapter. Switch documents mid-response and verify the answer stays with its source.

| Check | Result |
|---|---|
| Ask about a selection, real program | Passed. Only the rules, the selected text and the question were sent |
| Ask about a distant chapter, real program | Passed. The passages sent included the chapter. A citation opened page 79 |
| Switch documents during an answer, real program | Passed. The answer finished in its own document. The other stayed empty |
| SHA-256 of the PDF before and after | Unchanged |
| Select and copy, traced with `bench/network_check.py` | Passed. No network use |
| Answer from a real AI service | Passed. The user confirmed it on 2026-12-24 |

## Services

Gemini is the default, chosen by the user. The panel can change the service and the model.

| Service | First model | Key |
|---|---|---|
| Gemini | `gemini-helium` | Needed. A free one exists |
| OpenAI | `gpt-6-luna` | Needed, paid |
| Claude | `claude-haiku-5-5` | Needed, paid |
| Ollama | Chosen by the user | None |
| Other address | Chosen by the user | Optional |

- All use the chat format of OpenAI.
- Gemini, OpenAI and Claude refused a wrong key at their real addresses, as expected.
- With a free Gemini key, Google uses the text and people may read it. The panel says so before sending.
- Each service has its own key in the password store. A custom key belongs to one server.
- Only an address on this computer may use `http://`.
- Service, model and address are in `$XDG_CONFIG_HOME/landscape-pdf-reader/chat.json`. Keys are not.

## What is sent

- Up to 300,000 characters go to a remote service, and 12,000 to a local one.
- A longer document sends the passages that match the question best.
- A summary of a longer document needs several requests. The button shows how many.
- The plan names SQLite FTS5 for passages. This version ranks them in memory with BM25. The text of a PDF never reaches the disk.
- The text of a PDF with 1324 pages was ready less than 9 seconds after the question.

## Known limits

- Conversations are kept until the document closes. They are not stored.
- Passages are found by words. A question in another language finds little in a long document.
- The reader checks that a cited page was sent. It cannot check that the page supports the answer.
- Scanned pages have no text and are not sent. The panel names them.
- Answers are plain text.
