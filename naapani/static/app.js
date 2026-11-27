"use strict";

(() => {
  const MAX_RECORDING_SECONDS = 25;
  const MIME_CANDIDATES = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/ogg",
    "audio/mp4",
    "audio/wav"
  ];

  const workNotes = document.querySelector("#work-notes");
  const notesCount = document.querySelector("#notes-count");
  const languageSelect = document.querySelector("#language");
  const consentCheckbox = document.querySelector("#transcription-consent");
  const csrfToken = document.querySelector("#csrf-token");
  const startButton = document.querySelector("#start-recording");
  const startButtonLabel = document.querySelector("#recording-action-label");
  const stopButton = document.querySelector("#stop-recording");
  const cancelButton = document.querySelector("#cancel-recording");
  const statusText = document.querySelector("#recording-status-text");
  const statusRegion = document.querySelector(".recording-status");
  const timerText = document.querySelector("#recording-timer");

  if (
    !workNotes ||
    !notesCount ||
    !languageSelect ||
    !consentCheckbox ||
    !csrfToken ||
    !startButton ||
    !startButtonLabel ||
    !stopButton ||
    !cancelButton ||
    !statusText ||
    !statusRegion ||
    !timerText
  ) {
    return;
  }

  let state = "idle";
  let sessionId = 0;
  let mediaStream = null;
  let mediaRecorder = null;
  let chunks = [];
  let timerHandle = null;
  let recordingStartedAt = 0;
  let uploadController = null;
  let attemptedRecording = false;
  let lastAttemptFailed = false;

  const updateNotesCount = () => {
    const count = workNotes.value.length;
    notesCount.textContent = `${count} ${count === 1 ? "character" : "characters"}`;
  };

  function setStatus(message, status) {
    statusText.textContent = message;
    statusRegion.dataset.state = status;
  }

  function formatTime(totalSeconds) {
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }

  function updateTimer() {
    const seconds = Math.min(
      MAX_RECORDING_SECONDS,
      Math.floor((Date.now() - recordingStartedAt) / 1000)
    );
    timerText.textContent = `${formatTime(seconds)} / 00:25`;
  }

  function updateControls() {
    const busy = state !== "idle";
    startButton.hidden = busy;
    startButton.disabled = busy;
    startButtonLabel.textContent = !attemptedRecording
      ? "Start recording"
      : lastAttemptFailed
        ? "Retry recording"
        : "Record again";
    stopButton.hidden = state !== "recording";
    stopButton.disabled = state !== "recording";
    cancelButton.hidden = !["requesting", "recording", "stopping", "uploading"].includes(state);
    cancelButton.textContent = state === "uploading" ? "Cancel upload" : "Discard recording";
    languageSelect.disabled = busy;
    consentCheckbox.disabled = busy;
  }

  function supportedMimeType() {
    if (
      typeof MediaRecorder === "undefined" ||
      typeof MediaRecorder.isTypeSupported !== "function"
    ) {
      return null;
    }

    return MIME_CANDIDATES.find((mimeType) => MediaRecorder.isTypeSupported(mimeType)) || null;
  }

  function stopTracks(stream) {
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
  }

  function clearRecordingTimer() {
    if (timerHandle !== null) {
      window.clearInterval(timerHandle);
      timerHandle = null;
    }
  }

  function permissionErrorMessage(error) {
    if (error && (error.name === "NotAllowedError" || error.name === "SecurityError")) {
      return "Microphone access was denied. Allow microphone access in your browser and try again.";
    }
    if (error && error.name === "NotFoundError") {
      return "No microphone was found. Connect a microphone and try again.";
    }
    if (error && (error.name === "NotReadableError" || error.name === "AbortError")) {
      return "The microphone is unavailable or being used by another app. Try again.";
    }
    return "Could not start microphone recording. Check your microphone and try again.";
  }

  function recordingFileName(mimeType) {
    const baseType = mimeType.split(";")[0].trim().toLowerCase();
    const extension = {
      "audio/webm": "webm",
      "audio/ogg": "ogg",
      "audio/mp4": "m4a",
      "audio/wav": "wav"
    }[baseType];
    return `recording.${extension || "webm"}`;
  }

  function finishWithoutUpload(message, failed) {
    sessionId += 1;
    clearRecordingTimer();

    if (uploadController) {
      uploadController.abort();
      uploadController = null;
    }

    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      try {
        mediaRecorder.stop();
      } catch (error) {
        console.error("[NaaPani] Could not stop MediaRecorder during cancellation:", error);
      }
    }
    stopTracks(mediaStream);
    mediaRecorder = null;
    mediaStream = null;
    chunks = [];
    state = "idle";
    lastAttemptFailed = failed;
    consentCheckbox.checked = false;
    timerText.textContent = "00:00 / 00:25";
    updateControls();
    setStatus(message, failed ? "error" : "idle");
  }

  async function uploadRecording(blob, languageCode, thisSession) {
    const controller = new AbortController();
    uploadController = controller;
    const formData = new FormData();
    formData.append("file", blob, recordingFileName(blob.type));
    formData.append("language_code", languageCode);
    formData.append("consent", "true");
    formData.append("csrf_token", csrfToken.value);

    try {
      const response = await fetch("/api/transcribe", {
        method: "POST",
        body: formData,
        signal: controller.signal
      });
      const result = await response.json().catch(() => null);
      if (thisSession !== sessionId) return;

      if (!response.ok) {
        const message = result && result.error && result.error.message
          ? result.error.message
          : `Transcription failed (HTTP ${response.status}). Please try again.`;
        throw new Error(message);
      }

      if (!result || typeof result.transcript !== "string" || !result.transcript.trim()) {
        throw new Error("The server returned an invalid transcription. Your notes were not changed.");
      }

      workNotes.value = result.transcript;
      workNotes.dispatchEvent(new Event("input", { bubbles: true }));
      state = "idle";
      lastAttemptFailed = false;
      setStatus(
        `Transcription complete. Language: ${result.language_code || languageCode}.`,
        "success"
      );
    } catch (error) {
      if (thisSession !== sessionId) return;
      state = "idle";
      lastAttemptFailed = true;
      if (error.name === "AbortError") {
        setStatus("The upload was cancelled. No transcript was changed.", "error");
      } else {
        console.error("[NaaPani] Transcription upload failed:", error);
        setStatus(error.message || "Transcription failed. Please try again.", "error");
      }
    } finally {
      if (thisSession === sessionId) {
        uploadController = null;
        consentCheckbox.checked = false;
        updateControls();
      }
    }
  }

  function finishRecording(thisSession, recorder, languageCode, mimeType) {
    if (thisSession !== sessionId) return;
    state = "stopping";
    clearRecordingTimer();
    stopTracks(mediaStream);
    mediaStream = null;
    mediaRecorder = null;

    const blob = new Blob(chunks, { type: recorder.mimeType || mimeType });
    chunks = [];
    if (blob.size === 0) {
      state = "idle";
      lastAttemptFailed = true;
      consentCheckbox.checked = false;
      updateControls();
      setStatus("The recording was empty. Speak for a moment and try again.", "error");
      return;
    }

    state = "uploading";
    setStatus("Processing your audio…", "uploading");
    updateControls();
    void uploadRecording(blob, languageCode, thisSession);
  }

  function cancelActivity(message, failed) {
    finishWithoutUpload(message, failed);
  }

  function stopRecording() {
    if (state !== "recording" || !mediaRecorder) return;
    state = "stopping";
    updateControls();
    setStatus("Finishing the recording…", "processing");
    try {
      mediaRecorder.stop();
    } catch (error) {
      console.error("[NaaPani] Could not stop MediaRecorder:", error);
      cancelActivity("Could not stop the recording. Your audio was discarded.", true);
    }
  }

  async function startRecording() {
    if (state !== "idle") return;
    if (!consentCheckbox.checked) {
      setStatus("Please give consent before starting a recording.", "error");
      consentCheckbox.focus();
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Microphone recording is not available in this browser.", "error");
      return;
    }

    const mimeType = supportedMimeType();
    if (!mimeType) {
      setStatus("This browser does not support a compatible audio recording format.", "error");
      return;
    }

    const thisSession = ++sessionId;
    const languageCode = languageSelect.value;
    attemptedRecording = true;
    state = "requesting";
    updateControls();
    setStatus("Requesting microphone access…", "processing");

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (thisSession !== sessionId) {
        stopTracks(stream);
        return;
      }

      mediaStream = stream;
      chunks = [];
      const recorder = new MediaRecorder(stream, { mimeType });
      mediaRecorder = recorder;
      recorder.addEventListener("dataavailable", (event) => {
        if (thisSession === sessionId && event.data && event.data.size > 0) {
          chunks.push(event.data);
        }
      });
      recorder.addEventListener("error", (event) => {
        if (thisSession !== sessionId) return;
        console.error("[NaaPani] MediaRecorder error:", event.error);
        cancelActivity("Audio recording failed. Your recording was discarded; please try again.", true);
      });
      recorder.addEventListener(
        "stop",
        () => finishRecording(thisSession, recorder, languageCode, mimeType),
        { once: true }
      );

      stream.getTracks().forEach((track) => {
        track.addEventListener(
          "ended",
          () => {
            if (thisSession === sessionId && state === "recording") {
              cancelActivity(
                "The microphone stopped unexpectedly. Your recording was discarded; please try again.",
                true
              );
            }
          },
          { once: true }
        );
      });

      recorder.start(1000);
      recordingStartedAt = Date.now();
      state = "recording";
      updateControls();
      setStatus("Recording… Stop when you have finished speaking.", "recording");
      timerText.textContent = "00:00 / 00:25";
      timerHandle = window.setInterval(() => {
        updateTimer();
        if (Date.now() - recordingStartedAt >= MAX_RECORDING_SECONDS * 1000) {
          stopRecording();
        }
      }, 250);
    } catch (error) {
      if (thisSession !== sessionId) return;
      console.error("[NaaPani] Microphone recording could not start:", error);
      stopTracks(mediaStream);
      mediaStream = null;
      mediaRecorder = null;
      chunks = [];
      state = "idle";
      lastAttemptFailed = true;
      consentCheckbox.checked = false;
      updateControls();
      setStatus(permissionErrorMessage(error), "error");
    }
  }

  workNotes.addEventListener("input", updateNotesCount);
  startButton.addEventListener("click", () => {
    void startRecording();
  });
  stopButton.addEventListener("click", stopRecording);
  cancelButton.addEventListener("click", () => {
    const message = state === "uploading"
      ? "Upload cancelled. No transcript was changed."
      : "Recording discarded. No audio was uploaded.";
    cancelActivity(message, false);
  });

  window.addEventListener("pagehide", () => {
    sessionId += 1;
    clearRecordingTimer();
    if (uploadController) uploadController.abort();
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      try {
        mediaRecorder.stop();
      } catch (error) {
        console.error("[NaaPani] Could not stop MediaRecorder during page cleanup:", error);
      }
    }
    stopTracks(mediaStream);
  });

  updateNotesCount();
  updateControls();
})();

(() => {
  const csrfToken = document.querySelector("#csrf-token");
  const workNotes = document.querySelector("#work-notes");
  const languageSelect = document.querySelector("#language");
  const extractButton = document.querySelector("#extract-work-details");
  const extractionStatus = document.querySelector("#extraction-status");
  const detailsForm = document.querySelector("#work-details-form");
  const confirmation = document.querySelector("#confirm-save");
  const saveButton = document.querySelector("#save-work-record");
  const recordStatus = document.querySelector("#record-status");
  const wagePreview = document.querySelector("#wage-preview");
  const historyFilters = document.querySelector("#history-filters");
  const recordList = document.querySelector("#record-list");
  const historyStatus = document.querySelector("#history-status");
  const clearFiltersButton = document.querySelector("#clear-filters");
  const exportLink = document.querySelector("#export-records");
  const summaryList = document.querySelector("#summary-list");
  const summaryStatus = document.querySelector("#summary-status");
  const balanceForm = document.querySelector("#balance-form");
  const balanceResult = document.querySelector("#balance-result");
  const detailInputs = {
    employer: document.querySelector("#employer"),
    worksite: document.querySelector("#worksite"),
    work_date: document.querySelector("#work-date"),
    daily_wage: document.querySelector("#daily-wage"),
    days_worked: document.querySelector("#days-worked"),
    overtime_hours: document.querySelector("#overtime-hours"),
    amount_received: document.querySelector("#amount-received")
  };
  const requiredElements = [
    csrfToken, workNotes, languageSelect, extractButton, extractionStatus,
    detailsForm, confirmation, saveButton, recordStatus, wagePreview,
    historyFilters, recordList, historyStatus, clearFiltersButton, exportLink,
    summaryList, summaryStatus, balanceForm, balanceResult,
    ...Object.values(detailInputs)
  ];

  if (requiredElements.some((element) => !element)) return;

  const currencyParts = new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 0
  });
  let extractedTranscript = null;
  let pendingRequestId = null;
  let saveInProgress = false;

  function formatPaise(paise) {
    const negative = paise < 0n;
    const absolute = negative ? -paise : paise;
    const rupees = absolute / 100n;
    const cents = String(absolute % 100n).padStart(2, "0");
    return `${negative ? "-" : ""}₹${currencyParts.format(rupees)}.${cents}`;
  }

  function formatMoney(value) {
    const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value));
    if (!match) return "₹0.00";
    const fraction = match[3] || "";
    const formattedFraction = fraction.length < 2 ? fraction.padEnd(2, "0") : fraction;
    return `${match[1]}₹${currencyParts.format(BigInt(match[2]))}.${formattedFraction}`;
  }

  function setValue(input, value) {
    input.value = value === null || value === undefined ? "" : String(value);
  }

  function readDetails() {
    return {
      employer: detailInputs.employer.value.trim() || null,
      worksite: detailInputs.worksite.value.trim() || null,
      work_date: detailInputs.work_date.value || null,
      daily_wage: detailInputs.daily_wage.value || null,
      days_worked: detailInputs.days_worked.value || null,
      overtime_hours: detailInputs.overtime_hours.value || null,
      amount_received: detailInputs.amount_received.value || null
    };
  }

  function parseHundredths(value) {
    if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
    const [whole, fraction = ""] = value.split(".");
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  }

  function updateWagePreview() {
    const dailyWage = detailInputs.daily_wage.value;
    const days = parseHundredths(detailInputs.days_worked.value);
    const received = detailInputs.amount_received.value;
    if (!/^\d+$/.test(dailyWage) || days === null || !/^\d+$/.test(received)) {
      wagePreview.hidden = true;
      wagePreview.textContent = "";
      return;
    }

    const earnedPaise = BigInt(dailyWage) * days;
    const pendingPaise = earnedPaise - BigInt(received) * 100n;
    wagePreview.hidden = false;
    wagePreview.replaceChildren();
    const rows = [
      ["Total earned (daily wage × days)", formatPaise(earnedPaise)],
      ["Amount received", formatPaise(BigInt(received) * 100n)],
      [
        pendingPaise < 0n ? "Credit / advance (received above earnings)" : "Pending balance",
        formatPaise(pendingPaise)
      ]
    ];
    rows.forEach(([label, amount]) => {
      const line = document.createElement("p");
      const labelNode = document.createElement("span");
      const amountNode = document.createElement("strong");
      labelNode.textContent = label;
      amountNode.textContent = amount;
      line.append(labelNode, amountNode);
      wagePreview.append(line);
    });
  }

  async function apiRequest(url, options = {}) {
    const response = await fetch(url, options);
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      const message = result && result.error && result.error.message
        ? result.error.message
        : `Request failed (HTTP ${response.status}). Please try again.`;
      throw new Error(message);
    }
    return result;
  }

  function queryFilters() {
    const params = new URLSearchParams(new FormData(historyFilters));
    Array.from(params.keys()).forEach((key) => {
      if (!params.get(key)) params.delete(key);
    });
    return params;
  }

  function updateExportLink() {
    const query = queryFilters().toString();
    exportLink.href = `/api/work-records.csv${query ? `?${query}` : ""}`;
  }

  function addDefinition(list, label, value) {
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value === null || value === undefined || value === ""
      ? "Not recorded"
      : String(value);
    list.append(term, description);
  }

  function recordCard(record) {
    const article = document.createElement("article");
    article.className = "record-card";
    article.dataset.recordId = String(record.id);

    const heading = document.createElement("div");
    heading.className = "record-card-heading";
    const title = document.createElement("h3");
    title.textContent = record.employer;
    const dateText = document.createElement("time");
    dateText.dateTime = record.work_date;
    dateText.textContent = record.work_date;
    heading.append(title, dateText);

    const details = document.createElement("dl");
    details.className = "record-values";
    addDefinition(details, "Worksite", record.worksite);
    addDefinition(details, "Daily wage", formatPaise(BigInt(record.daily_wage) * 100n));
    addDefinition(details, "Days worked", record.days_worked);
    addDefinition(details, "Overtime hours (reported)", record.overtime_hours);
    addDefinition(details, "Amount earned", formatMoney(record.total_earned));
    addDefinition(details, "Amount received", formatPaise(BigInt(record.amount_received) * 100n));
    addDefinition(details, record.pending_balance.startsWith("-")
      ? "Credit / advance" : "Pending balance",
    formatMoney(record.pending_balance));
    addDefinition(details, "Original transcript", record.transcript);

    const actions = document.createElement("div");
    actions.className = "record-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "button button-secondary";
    edit.dataset.action = "edit";
    edit.textContent = "Edit";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "button button-danger";
    remove.dataset.action = "delete";
    remove.textContent = "Delete";
    actions.append(edit, remove);
    article.append(heading, details, actions);
    return article;
  }

  async function loadHistory() {
    historyStatus.textContent = "Loading work records…";
    updateExportLink();
    try {
      const query = queryFilters().toString();
      const result = await apiRequest(`/api/work-records${query ? `?${query}` : ""}`);
      recordList.replaceChildren();
      result.records.forEach((record) => recordList.append(recordCard(record)));
      historyStatus.textContent = result.count
        ? `${result.count} work ${result.count === 1 ? "record" : "records"}`
        : "No work records match these filters.";
    } catch (error) {
      historyStatus.textContent = error.message || "Could not load work records.";
    }
  }

  function summaryCard(summary) {
    const article = document.createElement("article");
    article.className = "summary-card";
    const heading = document.createElement("h3");
    heading.textContent = summary.employer;
    const values = document.createElement("dl");
    values.className = "summary-values";
    addDefinition(values, "Total earned", formatMoney(summary.total_earned));
    addDefinition(values, "Total received", formatPaise(BigInt(summary.total_received) * 100n));
    addDefinition(values, summary.pending_balance.startsWith("-")
      ? "Credit / advance" : "Outstanding balance",
    formatMoney(summary.pending_balance));
    addDefinition(values, "Work records", summary.record_count);
    addDefinition(values, "Reported overtime hours", summary.overtime_hours);
    article.append(heading, values);
    return article;
  }

  async function loadSummaries() {
    summaryStatus.textContent = "Loading employer summaries…";
    try {
      const result = await apiRequest("/api/employers/summary");
      summaryList.replaceChildren();
      result.summaries.forEach((summary) => summaryList.append(summaryCard(summary)));
      summaryStatus.textContent = result.summaries.length
        ? `${result.summaries.length} employer ${result.summaries.length === 1 ? "summary" : "summaries"}`
        : "Employer summaries will appear after you save a work record.";
    } catch (error) {
      summaryStatus.textContent = error.message || "Could not load employer summaries.";
    }
  }

  async function refreshRecords() {
    await Promise.all([loadHistory(), loadSummaries()]);
  }

  function invalidateExtractedDetails() {
    if (extractedTranscript === null || workNotes.value.trim() === extractedTranscript) return;
    extractedTranscript = null;
    pendingRequestId = null;
    detailsForm.hidden = true;
    confirmation.checked = false;
    saveButton.disabled = true;
    recordStatus.textContent = "";
    extractionStatus.textContent = "Your notes changed. Review them and extract details again.";
  }

  async function extractDetails() {
    const transcript = workNotes.value.trim();
    if (!transcript) {
      extractionStatus.textContent = "Enter or transcribe work notes before extracting details.";
      workNotes.focus();
      return;
    }
    extractButton.disabled = true;
    extractionStatus.textContent = "Sending reviewed notes to Sarvam for structured suggestions…";
    try {
      const result = await apiRequest("/api/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          csrf_token: csrfToken.value,
          transcript,
          language_code: languageSelect.value
        })
      });
      if (workNotes.value.trim() !== transcript) {
        extractionStatus.textContent = "Your notes changed during extraction. Please try again.";
        return;
      }
      Object.entries(detailInputs).forEach(([field, input]) => {
        setValue(input, result[field]);
      });
      extractedTranscript = transcript;
      pendingRequestId = null;
      detailsForm.hidden = false;
      confirmation.checked = false;
      saveButton.disabled = true;
      recordStatus.textContent = "";
      extractionStatus.textContent = "Review and correct the suggested details below.";
      updateWagePreview();
    } catch (error) {
      extractionStatus.textContent = error.message || "Work-detail extraction failed.";
    } finally {
      extractButton.disabled = false;
    }
  }

  function makeInput(labelText, name, value, options = {}) {
    const label = document.createElement("label");
    label.textContent = labelText;
    const input = document.createElement("input");
    input.name = name;
    input.type = options.type || "text";
    input.value = value === null || value === undefined ? "" : String(value);
    if (options.maxlength) input.maxLength = options.maxlength;
    if (options.required) input.required = true;
    if (options.min !== undefined) input.min = String(options.min);
    if (options.step !== undefined) input.step = String(options.step);
    label.append(input);
    return { label, input };
  }

  function editForm(record) {
    const form = document.createElement("form");
    form.className = "record-edit-form";
    const fields = [
      makeInput("Employer *", "employer", record.employer, { required: true, maxlength: 120 }),
      makeInput("Worksite", "worksite", record.worksite, { maxlength: 120 }),
      makeInput("Work date *", "work_date", record.work_date, { type: "date", required: true }),
      makeInput("Daily wage (INR) *", "daily_wage", record.daily_wage, { type: "number", min: 0, step: 1, required: true }),
      makeInput("Days worked *", "days_worked", record.days_worked, { type: "number", min: 0.01, step: 0.01, required: true }),
      makeInput("Overtime hours", "overtime_hours", record.overtime_hours, { type: "number", min: 0, step: 0.01 }),
      makeInput("Amount received (INR) *", "amount_received", record.amount_received, { type: "number", min: 0, step: 1, required: true })
    ];
    const grid = document.createElement("div");
    grid.className = "details-grid";
    fields.forEach(({ label }) => grid.append(label));
    const transcript = document.createElement("textarea");
    transcript.name = "transcript";
    transcript.value = record.transcript;
    transcript.maxLength = 5000;
    transcript.setAttribute("aria-label", "Original transcript");
    const actions = document.createElement("div");
    actions.className = "record-actions";
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "button button-primary";
    save.textContent = "Save changes";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "button button-secondary";
    cancel.dataset.action = "cancel-edit";
    cancel.textContent = "Cancel";
    actions.append(save, cancel);
    const status = document.createElement("p");
    status.className = "workflow-status";
    status.setAttribute("role", "status");
    form.append(grid, transcript, actions, status);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      save.disabled = true;
      status.textContent = "Saving changes…";
      const data = Object.fromEntries(new FormData(form).entries());
      const details = Object.fromEntries(
        Object.entries(data)
          .filter(([key]) => key !== "transcript")
          .map(([key, value]) => [key, value === "" ? null : value])
      );
      try {
        await apiRequest(`/api/work-records/${record.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            csrf_token: csrfToken.value,
            confirmed: true,
            details,
            transcript: data.transcript
          })
        });
        await refreshRecords();
      } catch (error) {
        status.textContent = error.message || "Could not save changes.";
        save.disabled = false;
      }
    });
    return form;
  }

  async function handleRecordAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const card = button.closest(".record-card");
    if (!card) return;
    const recordId = card.dataset.recordId;
    const action = button.dataset.action;

    if (action === "cancel-edit") {
      await loadHistory();
      return;
    }
    if (action === "edit") {
      button.disabled = true;
      try {
        const record = await apiRequest(`/api/work-records/${recordId}`);
        const form = editForm(record);
        const currentForm = card.querySelector(".record-edit-form");
        if (currentForm) currentForm.remove();
        card.append(form);
      } catch (error) {
        historyStatus.textContent = error.message || "Could not open this record for editing.";
        button.disabled = false;
      }
      return;
    }
    if (action === "delete") {
      const employer = card.querySelector("h3").textContent;
      if (!window.confirm(`Delete this work record for ${employer}? This cannot be undone.`)) return;
      button.disabled = true;
      try {
        await apiRequest(`/api/work-records/${recordId}`, {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ csrf_token: csrfToken.value, confirmed: true })
        });
        await refreshRecords();
      } catch (error) {
        historyStatus.textContent = error.message || "Could not delete this record.";
        button.disabled = false;
      }
    }
  }

  async function saveConfirmedRecord(event) {
    event.preventDefault();
    if (saveInProgress || !detailsForm.reportValidity()) return;
    if (extractedTranscript !== workNotes.value.trim()) {
      invalidateExtractedDetails();
      return;
    }
    if (!confirmation.checked) {
      confirmation.focus();
      return;
    }
    if (!pendingRequestId) pendingRequestId = crypto.randomUUID();

    saveInProgress = true;
    saveButton.disabled = true;
    recordStatus.textContent = "Saving your confirmed work record…";
    const payload = {
      csrf_token: csrfToken.value,
      confirmed: true,
      request_id: pendingRequestId,
      transcript: workNotes.value.trim(),
      details: readDetails()
    };
    try {
      const result = await apiRequest("/api/work-records", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      extractedTranscript = null;
      extractionStatus.textContent = "Saved. You can start another work note.";
      detailsForm.hidden = true;
      workNotes.value = "";
      workNotes.dispatchEvent(new Event("input", { bubbles: true }));
      pendingRequestId = null;
      confirmation.checked = false;
      recordStatus.textContent = result.duplicate
        ? `This record was already saved (record ${result.id}).`
        : `Work record saved (record ${result.id}).`;
      await refreshRecords();
    } catch (error) {
      recordStatus.textContent = error.message || "Could not save the work record.";
      saveButton.disabled = false;
    } finally {
      saveInProgress = false;
    }
  }

  async function lookupBalance(event) {
    event.preventDefault();
    const question = document.querySelector("#balance-employer").value.trim();
    if (!question) {
      balanceResult.textContent = "Enter an employer name to look up a balance.";
      return;
    }
    balanceResult.textContent = "Looking up saved work records…";
    try {
      const result = await apiRequest(
        `/api/pending-balance?${new URLSearchParams({ question })}`
      );
      balanceResult.textContent = result.found
        ? `${result.employer}: ${result.pending_balance.startsWith("-")
          ? `you have ${formatMoney(result.pending_balance.replace(/^-/, ""))} credit or advance`
          : `pending balance ${formatMoney(result.pending_balance)}`} across ${result.record_count} ${result.record_count === 1 ? "record" : "records"}.`
        : `No saved work records were found for ${result.employer}.`;
    } catch (error) {
      balanceResult.textContent = error.message || "Could not look up this balance.";
    }
  }

  workNotes.addEventListener("input", invalidateExtractedDetails);
  extractButton.addEventListener("click", () => void extractDetails());
  Object.values(detailInputs).forEach((input) => {
    input.addEventListener("input", () => {
      updateWagePreview();
      confirmation.checked = false;
      saveButton.disabled = true;
    });
  });
  confirmation.addEventListener("change", () => {
    saveButton.disabled = !confirmation.checked;
  });
  detailsForm.addEventListener("submit", (event) => void saveConfirmedRecord(event));
  historyFilters.addEventListener("submit", (event) => {
    event.preventDefault();
    void loadHistory();
  });
  clearFiltersButton.addEventListener("click", () => {
    historyFilters.reset();
    void loadHistory();
  });
  historyFilters.addEventListener("input", updateExportLink);
  recordList.addEventListener("click", (event) => void handleRecordAction(event));
  balanceForm.addEventListener("submit", (event) => void lookupBalance(event));
  void refreshRecords();
})();
