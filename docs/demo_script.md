# NaaPani demo script

## Before the demo

- Start the V2 app on `http://127.0.0.1:5051/` and confirm `/health` reports `status=ok` and `database=connected`.
- Use a disposable demo database, not the existing worker database. Do not reset or delete the existing database.
- Do not show credentials, environment files, private worker records, or browser developer tools.
- This script does not make a Sarvam request by itself. Live transcription and extraction each send data to Sarvam and may incur provider usage; proceed only after the operator and speaker explicitly agree.
- Label the example as a staged demonstration, not field research or a real worker outcome. Use only a consented test speaker and test record.

## 3-minute walkthrough

The target runtime is 2:55. Provider response time varies; if a live call takes longer, do not fake a result or skip worker review/confirmation. Re-record only when there is time for the complete flow.

### 1. Problem and target users (0:00–0:20)

“Daily-wage workers may need a reliable way to remember what work they did, what they were promised, and what they received. NaaPani is a worker-controlled record book; the worker reviews every suggestion before anything is saved.”

### 2. Select a language and obtain consent (0:20–0:35)

Point out the speech-language selector, the consent text, the recording timer, and the editable notes field. Explain that audio is sent to Sarvam only after the worker gives consent and starts a recording. The app does not promise that Sarvam retains no data.

For the required live demo, obtain the speaker's informed consent, select their chosen language, tick the consent box, record a brief factual test statement, and select Stop. Stop uploads the recording and requests live Sarvam transcription. Show the transcript actually returned. Correct it only if needed; do not replace a failed or inaccurate result with a scripted transcript.

### 3. Review transcript and request structured extraction (0:35–1:30)

Explain that extraction sends the reviewed transcript to Sarvam as a separate request. With the speaker's approval, select **Extract details from reviewed notes**. Show the actual returned details. Review every field, including work date, days worked, and amount received. Leave unknown fields blank; enter `0` only when the speaker confirms no payment was received.

### 4. Confirm and save (1:30–2:05)

Show the earned and pending preview for the consented test data. Explain that overtime is stored separately without an assumed rate and that overpayment remains visible as a negative balance. Tick the explicit confirmation and save only with the speaker's approval. Verify the new test record appears in history.

### 5. Show history and pending balance (2:05–2:40)

Show the test record, employer summary, and balance lookup. Point out that the number comes from SQLite calculations, not an LLM. Do not export or display private records.

### 6. Close (2:40–2:55)

“The worker remains in control of reviewing, correcting, confirming, and deleting records. This is a local prototype; it is not yet a multi-user hosted service.”

## Sample statement

Use a clearly labeled staged example, such as a test worker reporting daily wage ₹700, two days worked, and ₹500 received. If those values are entered and confirmed, the calculation should be ₹1,400 earned and ₹900 pending. Show only the actual transcript/extraction returned during the recording. Never overwrite or remove a real saved record to prepare a demo.

For a no-provider rehearsal, type a sample note but do not select extraction, transcription, or save. This rehearsal does not satisfy the live-demo requirements above.
