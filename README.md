# Xunfei Xiaoyi B2B API Playground

An internal QA and integration console for the Xunfei Xiaoyi B2B API V3.5. It builds validated requests, manages multilingual application prompts, resolves public image/PDF URLs through Xiaoyi OCR, proxies streaming conversations, and exposes the raw response lifecycle for debugging.

## Current Request Model

The Playground has two application layers:

- **General mode**: used when no service is selected. Only the General Prompt is added.
- **Service mode**: selecting Symptom Consultation, Report Explanation, Medication Consultation, or Specialty Recommendation adds that module's Prompt after the General Prompt.

The General Prompt provides shared safety and language behavior. Module Prompts contain only the rules needed by that service. This keeps the common instructions consistent without making every module carry all four sets of specialist rules.

Supported user language styles include Traditional Chinese, Cantonese, English, and mixed-language input. Replies follow the user's dominant language and preserve meaningful language switching. English medicine names and abbreviations receive a local-language explanation when useful.

## Architecture

```text
Browser UI
  frontend/index.html
  frontend/styles.css
  frontend/app.js
          |
          | local HTTP and SSE
          v
FastAPI/Gradio application (app.py)
  - credential configuration
  - prompt selection and rendering
  - request preview and validation
  - conversation persistence
  - OCR URL proxy
  - SSE proxy and diagnostics
          |
          | HTTPS and SSE
          v
Xunfei Xiaoyi V3.5 API
```

The browser never receives the saved secret or complete `accessToken`. Credentials and upstream requests are handled by the local Python service.

## Requirements

- Windows 10 or later
- Python 3.10 or later
- Network access to the configured Xiaoyi environment
- A valid Xiaoyi base URL, appId, and secret

## Installation

Open PowerShell in the project directory:

```powershell
cd C:\Users\70719\Desktop\xunfei-playground
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start the Playground

```powershell
.\.venv\Scripts\python.exe app.py
```

Open:

<http://127.0.0.1:7860>

Use this as the single local Playground instance. Stop the existing process before starting another copy on the same port.

## API Configuration

### Configure in the UI

1. Open **Connection and Authentication** from the top-right status control.
2. Enter the API Base URL, appId, and secret.
3. Select **Save and Obtain Token**.
4. Confirm that the interface reports a valid Token.

Successful credentials are saved to the local `.env` file, which is excluded from Git. The backend never returns the saved secret to the browser. Leave the secret field blank to keep the current saved secret; provide it again when changing the appId.

### Configure `.env` manually

```powershell
Copy-Item .env.example .env
```

```dotenv
XUNFEI_BASE_URL=https://your-api-domain
XUNFEI_APP_ID=your-app-id
XUNFEI_SECRET=your-secret
XUNFEI_AUTH_SCHEME=Bearer

PLAYGROUND_HOST=127.0.0.1
PLAYGROUND_PORT=7860
XUNFEI_HTTP_TIMEOUT=20
XUNFEI_SSE_TIMEOUT=300
```

Restart the local service after changing `.env`.

## General and Service Prompts

When no service card is selected, the request uses:

```text
inputScene: common
Prompt: General Prompt only
```

Selecting a service changes the active application Prompt:

| Service | Prompt composition | Default inputScene |
|---|---|---|
| Symptom Consultation | General + Symptom | `common` |
| Report Explanation | General + Report | `healthExaminationReportExplain` |
| Medication Consultation | General + Medication | `common` |
| Specialty Recommendation | General + Specialty | `common` |

The service cards control the application Prompt. They do not create a new conversation. Switching services inside an existing conversation preserves its `chatId` and history.

Developer View can override `inputScene` for API comparison. Current documented V3.5 scenes are exposed; deprecated V3.1 instruction codes and documentation-only values are not part of the normal selector.

## Conversation Identity and History

The Playground treats one item in **Recent Conversations** as one conversation thread:

- A new `chatId` is generated only when **New chat** is selected.
- Every turn and service switch in that thread reuses the same `chatId`.
- A new `traceId` is generated for every request.
- Opening a recent conversation restores its original `chatId` and locally stored messages.
- The `chatId` field is read-only in the UI.
- The backend rejects a manually edited request whose `chatId` does not match the active conversation.

Completed exchanges are stored locally in SQLite and keyed by `uid + chatId`. The database is under `.data/` and is excluded from Git.

### UID behavior

- Anonymous text-only requests omit `uid`.
- File OCR requires a stable UID, so the frontend automatically uses the current session UID when a file is resolved or attached.
- OCR and the subsequent chat request use the same UID.
- If a real business user ID is available, disable anonymous mode and use that stable ID.

`uid`, `chatId`, and `traceId` have different roles: `uid` identifies the user, `chatId` identifies the conversation, and `traceId` identifies one request for diagnostics.

## Send a Text Request

1. Confirm that the API is configured.
2. Keep no service selected for General mode, or select one of the four services.
3. Enter a question in Traditional Chinese, Cantonese, English, or a mixed style.
4. Press Enter or select Send. Use Shift+Enter for a new line.
5. Inspect the streamed answer, timing, `chatId`, `traceId`, and response logs.

## OCR and File URL Flow

The documented V3.5 integration accepts a public file URL; it is not a browser multipart upload endpoint.

```text
Public image/PDF URL
  -> POST /api/chatDr-agent/v4/fileOcrByUrl
  -> data.inputMediaId and OCR result
  -> attach inputMediaId to parameters.userInput.files
  -> send the SSE conversation request
```

To test it:

1. Open **Prompt & File Settings**.
2. Add a direct public image/PDF URL or a public GitHub repository file link.
3. Select `image` or `pdf`.
4. Select **Upload & run OCR**.
5. Inspect the returned OCR classification and full OCR result.
6. Send the conversation request after a valid `inputMediaId` is attached.

The generated attachment has this structure:

```json
{
  "inputMediaId": "id-returned-by-fileOcrByUrl",
  "type": "pdf",
  "fileSource": "current"
}
```

Local paths, `localhost`, private-network URLs, and private repository links cannot be downloaded by Xiaoyi. Host the file at a public URL or obtain the vendor's tenant-specific upload service.

### Known V3.5 attachment-chat issue

In the currently configured test environment, PDF OCR can succeed and return a valid `inputMediaId`, while the subsequent SSE attachment conversation returns HTTP 500 with an empty body before any SSE lifecycle event.

Minimal tests produced the same result with both:

```text
inputScene: healthConsult
inputScene: healthExaminationReportExplain
```

The failure also remained with Prompts disabled, empty and non-empty text, a numeric UID shared by OCR and chat, and a newly generated `chatId`. This indicates a failure at the media-to-chat boundary or an upstream entitlement/routing requirement, not a Prompt response failure. Preserve the displayed `traceId` when escalating this issue to Xunfei.

## Developer View

Developer View contains the technical controls intentionally hidden from normal QA use:

- Exact generated request JSON
- Manual JSON editing and restoration
- `thinking`, UID, trace ID, device, and language settings
- `interactionMode` and `interactionStyle`
- `history`, `background`, `dialStatus`, and `extParams`
- Complete raw SSE, parsed events, tool calls, and errors

Manual JSON editing is intended for controlled API experiments. Conversation `chatId` consistency is still enforced by the backend.

## Response Logs

Select **View response logs** below a response.

| Category | Contents |
|---|---|
| Raw SSE | Original upstream SSE frames |
| Parsed Events | Recognized lifecycle events |
| Tool Calls | Tool start, arguments, results, and timing |
| Errors | Validation, authentication, browser, HTTP, and upstream errors |

HTTP failures include safe diagnostic data such as the upstream URL, HTTP status, selected response headers, and a response-body excerpt. Secrets and the complete Token are not included.

## Important V3.5 Lifecycle Events

Typical successful streams include events such as:

```text
RUN_STARTED
TEXT_MESSAGE_START
TEXT_MESSAGE_CONTENT
TEXT_MESSAGE_END
AGENT_RUN_FINISHED
RUN_FINISHED
```

The Playground does not mark a request complete unless `RUN_FINISHED` is received. `RUN_ERROR` and `AGENT_RUN_ERROR` are surfaced as failures with their upstream details.

## Troubleshooting

### Token request fails

Confirm that:

- The base URL includes the correct protocol and environment.
- The appId and secret belong to the same environment.
- The Authorization scheme matches the tenant configuration.
- The machine can reach the API host and port.

### HTTP 500 with an empty attachment response

First confirm that OCR returned `code: 1` and a valid `inputMediaId`. Then inspect the chat `traceId`. If text-only `common` requests work but minimal attachment requests fail before `RUN_STARTED`, use the known attachment-chat issue above when contacting Xunfei.

### Stream ends without `RUN_FINISHED`

Inspect the final raw event. The selected scene may not be enabled for the appId, or the upstream connection may have closed before the final lifecycle event.

### Business code 4002

Confirm that the Authorization header uses the expected scheme and that the Token has not expired.

## Tests

Run the full suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Additional static checks:

```powershell
node --check frontend\app.js
.\.venv\Scripts\python.exe -m compileall -q app.py xunfei_playground tests
git diff --check
```

## Project Structure

```text
xunfei-playground/
|-- app.py
|-- frontend/
|   |-- index.html
|   |-- app.js
|   `-- styles.css
|-- xunfei_playground/
|   |-- auth.py
|   |-- config.py
|   |-- conversation_store.py
|   |-- errors.py
|   |-- media.py
|   |-- prompts.py
|   |-- request_builder.py
|   |-- response_parser.py
|   |-- session_registry.py
|   `-- sse_client.py
|-- tests/
|-- .env.example
|-- requirements.txt
`-- README.md
```

## Security and Repository Hygiene

- `.env`, `.data/`, logs, virtual environments, bytecode, and local runtime files are excluded from Git.
- Do not paste real secrets or complete Tokens into issue reports.
- Use `traceId` and sanitized response diagnostics when escalating upstream failures.
