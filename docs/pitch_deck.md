# NaaPani pitch deck outline

This outline contains no impact metrics, customer counts, partnerships, or market-size estimates. Add only facts that have been independently verified and approved for public use.

## Slide 1 — NaaPani

**Your Work. Your Record.**

A voice-first work and wage record concept for daily-wage and migrant workers.

## Slide 2 — The problem to explore

- Workdays, wage terms, and payments can be difficult to remember over time.
- Workers may need a simple personal record they can review and correct.
- This project has not yet validated prevalence or quantified the problem; user research is a next step.

## Slide 3 — The product

- Record or type a work note.
- Review the transcript and suggested work details.
- Confirm before saving.
- See the calculated earnings, payments, and employer-wise balances.

## Slide 4 — Designed for voice and local languages

- Browser recording uses MediaRecorder.
- The prototype offers Telugu, Hindi, English (India), Tamil, and Kannada selections.
- Sarvam Saaras V4 is used for transcription when the operator configures a backend key and the worker consents.
- Live microphone and provider verification is still pending.

## Slide 5 — Worker control

- Transcript and extracted details are editable.
- Missing facts stay blank; a worker must provide required values.
- A work date, payment amount, and explicit save confirmation are required.
- Records can be edited or deleted by the person using the local app.

## Slide 6 — Transparent wage arithmetic

- Earnings = daily wage × days worked.
- Pending balance = earnings − amount received.
- Overtime hours are stored separately and are not monetized without an agreed rate.
- Overpayments remain visible as a credit/advance.

## Slide 7 — What is implemented

- SQLite-backed records and wage calculations.
- Date/employer filters, CSV export, employer summaries, and balance lookup.
- CSRF validation, input validation, parameterized SQL, upload limits, backend-only provider credentials, and per-IP provider rate limits.
- Automated test suite runs without live Sarvam requests.

## Slide 8 — Prototype limitations

- Current app has no user authentication or multi-worker isolation.
- Provider rate limits use in-memory storage, so they do not coordinate across processes and reset on restart.
- Local browser and mocked-provider checks do not prove real-world speech accuracy.
- No accessibility study, field research, or deployment review has been completed.
- The app should not be exposed publicly in its current form.

## Slide 9 — Validation plan

- Run consent-based usability sessions with workers and community partners.
- Verify speech quality in supported languages using participant-approved samples.
- Evaluate transcription errors, correction time, and comprehension without claiming results in advance.
- Review privacy, retention, access controls, and local legal requirements with qualified experts.

## Slide 10 — Next steps

- Complete supervised real-device microphone and provider testing with explicit consent.
- Design authentication and per-worker access controls before any shared deployment.
- Conduct accessibility and language usability testing.
- Decide on hosting, backup, retention, and support only after validation.

## Slide 11 — The ask

Invite feedback from worker advocates, language specialists, and privacy/security reviewers. Do not imply endorsements or partnerships that have not been formally agreed.
