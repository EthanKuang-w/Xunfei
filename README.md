# Xunfei Xiaoyi B2B API Playground

An internal development and testing console for the Xunfei Xiaoyi B2B API V3.5. It generates valid request JSON, obtains and caches an `accessToken`, sends POST requests to the Xiaoyi SSE endpoint, and displays incremental answers and raw lifecycle events in real time.

## What the Playground Is For

Use the Playground before or alongside your own API integration to:

- Verify that a base URL, appId, and secret can obtain an `accessToken`.
- Build V3.5 request JSON without manually assembling every field.
- Test different `inputScene`, reasoning, history, file, and extension parameters.
- Inspect every raw SSE event and the parsed lifecycle.
- Compare a working Playground request with the request sent by your application.
- Capture `chatId`, `traceId`, timing information, tool calls, and upstream diagnostics.

## Architecture

```text
Browser
  ├─ frontend/index.html
  ├─ frontend/styles.css
  └─ frontend/app.js
          │ local HTTP + SSE
          ▼
Gradio Server / app.py
  ├─ configuration and Token routes
  ├─ request preview and validation
  └─ local SSE proxy
          │
          ├─ config.py
          ├─ auth.py
          ├─ request_builder.py
          ├─ sse_client.py
          └─ response_parser.py
                  │ HTTPS + SSE
                  ▼
        Xunfei Xiaoyi V3.5 API
```

The browser only communicates with the local Python service. The `secret` and complete `accessToken` are never returned to frontend JavaScript.

## Requirements

- Windows 10 or later
- Python 3.10 or later
- Network access to the Xiaoyi API environment
- A valid Xiaoyi API base URL, appId, and secret

## Installation

Open PowerShell in the project directory:

```powershell
cd C:\Users\70719\Desktop\xunfei-playground
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks `Activate.ps1`, activation is optional. Run the virtual-environment interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## Starting the Playground

```powershell
.\.venv\Scripts\python.exe app.py
```

Open:

<http://127.0.0.1:7860>

Keep the PowerShell window running while using the Playground.

## Configuring API Credentials

### Recommended: configure from the interface

1. Click the connection status button in the top-right corner.
2. Enter the API Base URL, appId, and secret.
3. Click **Save and Obtain Token**.
4. Wait for the status to change to **Token valid**.

After successful authentication, the API Base URL, appId, and secret are saved to the local `.env` file. The file is excluded from Git.

The secret field is blank after saving because the backend never sends the saved secret back to the browser. Leave it blank to keep the current secret. Enter it again only when replacing the secret or changing the appId.

### Alternative: configure `.env` manually

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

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

Restart the Python service after editing `.env`.

## Sending a Request

1. Confirm that the connection status says **Token valid** or **API configured**.
2. Enter a natural-language question or select a sample prompt.
3. Click the `+` button to open **Conversation Parameters**.
4. Select the required scene and optional parameters.
5. Keep **Anonymous single-turn request** enabled unless you have a real business `uid`.
6. Click the send button or press Enter.
7. Watch the answer, lifecycle state, event count, and timing update in real time.

Use Shift+Enter to insert a new line without sending.

### Scene guidance

- Start with **General Consultation (common)** to verify the basic integration.
- Specialized scenes may require separate permissions for the configured appId.
- **AI Clinic / Symptom Checker (zzzc)** may return an empty stream when the appId is not authorized or the environment lacks the required scene configuration.
- Legacy scenes are clearly marked in the selector and should only be used when the target environment still supports them.

### uid guidance

The V3.5 documentation marks `uid` as optional. The Playground omits it by default because some test environments reject arbitrary generated user IDs.

Disable anonymous mode only when you have a real, stable user ID from the integrating business system. The value should be unique within the current appId.

## Inspecting and Editing Request JSON

Click **Developer View**, then open **Request JSON**.

The panel shows the exact JSON that will be sent with the next request. You can:

- Format the JSON.
- Copy it into Postman, a test case, or your application.
- Edit it manually for experimental fields.
- Select **Restore generated JSON** to discard manual changes.

Form changes regenerate the preview automatically unless the JSON has been edited manually.

## Inspecting SSE Responses

After sending a request, click **View response logs**.

Available categories:

| Category | Contents |
|---|---|
| Raw SSE | Every upstream SSE event |
| Parsed Events | Events with recognized lifecycle data |
| Tool Calls | Tool start, arguments, results, and timing |
| Errors | Browser, validation, authentication, HTTP, and upstream lifecycle errors |

Each entry includes its sequence, event type, status, timestamp, and JSON payload. HTTP failures also include safe diagnostic fields such as the upstream URL, status, selected response headers, and a response-body excerpt.

## Using the Playground Alongside Your Application

A recommended integration workflow is:

1. Make the request work in the Playground using `common`.
2. Open **Developer View → Request JSON** and copy the successful payload.
3. Compare it field by field with the payload produced by your application.
4. Compare the application Authorization header with:

   ```http
   Authorization: Bearer <accessToken>
   ```

5. Compare raw SSE lifecycle events, especially:

   ```text
   RUN_START
   TEXT_MESSAGE_START
   TEXT_MESSAGE_CONTENT
   TEXT_MESSAGE_END
   AGENT_RUN_FINISHED
   RUN_FINISHED
   ```

6. Add optional fields one at a time. This makes it easier to identify a field or scene that triggers an upstream error.
7. Use the displayed `traceId` when asking the upstream API provider to investigate a failed request.

## Supported Features

- V3.5 general conversation over POST + SSE
- Automatic V3.5 request construction and validation
- Automatic `inputScene` routing from the message and attached file types,
  with an optional developer override
- Four app-level service presets: symptom consultation, report explanation,
  medication consultation, and specialty recommendation
- Editable Prompt templates with support for `{user_input}`,
  `{report_ocr_content}`, `{user_health_profile}`, and
  `{{用户输入的症状文本}}`
- Manual JSON editing, formatting, copying, and restoration
- V3.5, documentation-example, special-flow, and Legacy scenes
- `thinking=disabled/enabled/auto`
- Independent `chatId` and per-request `traceId`
- Optional `uid`
- `deviceType`, `lang`, `interactionMode`, and `interactionStyle`
- File fields: `inputMediaId`, `type`, and `fileSource`
- Public image URL resolution through the documented V3.5
  `POST /api/chatDr-agent/v4/fileOcrByUrl` endpoint
- Editable `history`, `background`, `dialStatus`, and `extParams`
- In-memory accessToken caching
- Incremental answer and reasoning display
- Raw SSE, parsed event, tool-call, and error logs
- Request cancellation

Automatic conversation-history management is not implemented yet.

### Attach an image

V3.5 does not document a multipart binary-upload endpoint. Its documented image
flow accepts a URL and returns an `inputMediaId`:

1. Open **Conversation Parameters**.
2. Select **Single-image Active Consultation** or another file-capable scene.
3. Click **Add image or media ID**.
4. Paste a public `http://` or `https://` image URL.
5. Click **Get media ID**. The local backend obtains/reuses the accessToken,
   calls `fileOcrByUrl`, and replaces the URL with the returned
   `data.inputMediaId`.
6. Send the chat request. The generated `files` entry contains the resolved
   `inputMediaId`, `type`, and `fileSource`.

An existing `inputMediaId` can be entered directly. A file that exists only on
the local computer cannot be uploaded through this documented API because the
Xiaoyi server cannot access `localhost`, private-network addresses, or browser
object URLs. Put the image at a public URL first, or obtain the vendor's
separate media-upload API specification if one exists for your tenant.

## Troubleshooting

### Specialty triage prompt

Choose one of the four app services before sending a request. Each service loads
its own editable Prompt and uses the `common` scene by default, which is the
combination verified to honor custom instructions. A developer can still
override `inputScene` for comparison testing.

For a configured service, the user still enters only the symptom description.
Before generating the V3.5 request, the local backend replaces the active
template variables and writes the rendered result to
`parameters.userInput.content`. The user input is also placed at the
beginning of the rendered content because the structured Xiaoyi service gives
earlier text greater practical weight.

Expand **Advanced parameters and developer overrides** to inspect or edit the
active template. Keep the placeholder in the template. A developer override can
still select a different `inputScene` for comparison testing.

Report Explanation exposes an optional OCR text field. Medication Consultation
exposes an optional health-profile field. Blank report OCR content tells Xiaoyi
to use the attached report; a blank health profile is rendered as not provided.

### API not configured

Open **Connection and Authentication** and enter all three credential fields, or configure the local `.env` file.

### Token request failed

Verify:

- The API Base URL includes `https://`.
- The appId and secret belong to the same environment.
- The machine can reach the API domain and port.
- The Token endpoint is available in the selected environment.

### HTTP 500 from the SSE endpoint

Start with `common`, enable anonymous mode, and remove optional fields. If the minimal request works, add optional fields back one at a time.

Some environments return an empty HTTP 500 response when an unsupported `uid` or scene configuration is submitted.

### Business code 4002

This usually means the Authorization value is invalid. Confirm that the header uses the `Bearer` scheme and that the Token has not expired.

### Stream ends without RUN_FINISHED

Open **Response Logs** and inspect the final upstream event. The selected scene may not be enabled for the appId, or the upstream test environment may have closed the connection before emitting its final lifecycle event.

### Port 7860 is already in use

Change the local port in `.env`:

```dotenv
PLAYGROUND_PORT=7861
```

Then restart the service and open the new port.

## Tests

Run the complete automated test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Project Structure

```text
xunfei-playground/
├─ app.py
├─ frontend/
│  ├─ index.html
│  ├─ app.js
│  └─ styles.css
├─ xunfei_playground/
│  ├─ auth.py
│  ├─ config.py
│  ├─ errors.py
│  ├─ request_builder.py
│  ├─ response_parser.py
│  └─ sse_client.py
├─ tests/
├─ .env.example
├─ requirements.txt
└─ README.md
```
