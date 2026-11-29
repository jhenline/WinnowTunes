(() => {
  const $ = (id) => document.getElementById(id);

  const searchEl = $("search");
  const confidenceEl = $("confidence");
  const sortEl = $("sort");
  const batchSizeEl = $("batch-size");
  const bodyEl = $("songs-body");
  const statsEl = $("stats");
  const statusEl = $("status");
  const lookupBatchBtn = $("btn-lookup-batch");
  const fillGenresBtn = $("btn-fill-genres");
  const rescanBtn = $("btn-rescan");
  const matchCsvBtn = $("btn-match-csv");
  const matchCsvInput = $("match-csv-input");
  const lookupResultEl = $("lookup-result");
  const lookupResultTitle = $("lookup-result-title");
  const lookupResultDetail = $("lookup-result-detail");
  const playerBar = $("player-bar");
  const player = $("player");
  const nowPlaying = $("now-playing");
  const scrubber = $("player-scrubber");
  const timeElapsed = $("player-time-elapsed");
  const timeDuration = $("player-time-duration");
  const dialog = $("edit-dialog");
  const editForm = $("edit-form");
  const editArtist = $("edit-artist");
  const editTitle = $("edit-title");
  const editYear = $("edit-year");
  const editNotes = $("edit-notes");
  const editSongLabel = $("edit-song-label");
  const editCandidates = $("edit-candidates");

  let songs = [];
  let lastSongPayload = null;
  let editingId = null;
  let playingId = null;
  let isPaused = false;
  let scrubbing = false;
  let debounceTimer = null;

  const COLUMN_DEFS = [
    { id: "track", label: "#" },
    { id: "artist", label: "Artist" },
    { id: "title", label: "Title" },
    { id: "year", label: "Year" },
    { id: "genre", label: "Genre" },
    { id: "duration", label: "Duration" },
    { id: "format", label: "Format" },
    { id: "confidence", label: "Confidence" },
    { id: "source", label: "Source" },
    { id: "actions", label: "Actions" },
  ];
  const DEFAULT_COLUMNS = {
    track: true,
    artist: true,
    title: true,
    year: true,
    genre: true,
    duration: true,
    format: true,
    confidence: true,
    source: false,
    actions: true,
  };
  const COLUMNS_STORAGE_KEY = "coda.columns";

  function loadColumnPrefs() {
    try {
      const raw = localStorage.getItem(COLUMNS_STORAGE_KEY);
      if (!raw) return { ...DEFAULT_COLUMNS };
      const parsed = JSON.parse(raw);
      return { ...DEFAULT_COLUMNS, ...parsed };
    } catch {
      return { ...DEFAULT_COLUMNS };
    }
  }

  let columnPrefs = loadColumnPrefs();

  function saveColumnPrefs() {
    localStorage.setItem(COLUMNS_STORAGE_KEY, JSON.stringify(columnPrefs));
  }

  function visibleColumnCount() {
    return COLUMN_DEFS.reduce((n, c) => n + (columnPrefs[c.id] ? 1 : 0), 0);
  }

  function applyColumnVisibility() {
    document.querySelectorAll("#songs-table [data-col]").forEach((el) => {
      const col = el.getAttribute("data-col");
      el.classList.toggle("col-hidden", !columnPrefs[col]);
    });
  }

  function renderColumnsPanel() {
    const panel = $("columns-panel");
    panel.innerHTML = COLUMN_DEFS.map((c) => {
      const checked = columnPrefs[c.id] ? " checked" : "";
      return `<label><input type="checkbox" data-col-toggle="${c.id}"${checked} /> ${c.label}</label>`;
    }).join("");
  }

  function onColumnToggle(e) {
    const input = e.target.closest("[data-col-toggle]");
    if (!input) return;
    const col = input.getAttribute("data-col-toggle");
    const next = input.checked;

    if (
      !next &&
      (col === "artist" || col === "title") &&
      !columnPrefs[col === "artist" ? "title" : "artist"]
    ) {
      input.checked = true;
      return;
    }

    columnPrefs[col] = next;
    saveColumnPrefs();
    applyColumnVisibility();
  }

  function formatDisplay(s) {
    const fmt = (s.format || "").toUpperCase() || "—";
    if (s.bitrate_kbps) return `${fmt} · ${s.bitrate_kbps}k`;
    return fmt;
  }

  function batchSize() {
    const n = Number(batchSizeEl.value);
    return Number.isFinite(n) && n > 0 ? n : 10;
  }

  function libraryTotals() {
    const counts = (lastSongPayload && lastSongPayload.counts) || {};
    const libraryTotal = Object.values(counts).reduce((a, b) => a + Number(b || 0), 0);
    const verified = (lastSongPayload && lastSongPayload.verified) || 0;
    const needingReview = Math.max(libraryTotal - verified, 0);
    return { libraryTotal, verified, needingReview };
  }

  function updateBatchTooltip() {
    const n = batchSize();
    const { needingReview } = libraryTotals();
    lookupBatchBtn.title =
      `Query MusicBrainz + OpenAI for the next ${n} unverified songs ` +
      `(~${needingReview} still need review). Does not process the whole library in one click.`;
  }

  function clearLookupResult() {
    lookupResultEl.hidden = true;
    lookupResultEl.classList.remove("tone-success", "tone-warn", "tone-muted", "tone-error");
    lookupResultTitle.textContent = "";
    lookupResultDetail.textContent = "";
  }

  function showLookupResult({ title, detail = "", tone = "muted" } = {}) {
    lookupResultEl.classList.remove("tone-success", "tone-warn", "tone-muted", "tone-error");
    lookupResultEl.classList.add(`tone-${tone}`);
    lookupResultTitle.textContent = title || "";
    lookupResultDetail.textContent = detail || "";
    lookupResultEl.hidden = false;
  }

  function summarizeLookup(song, result) {
    if (result.skipped) {
      return {
        title: "Lookup skipped",
        detail: `${song.artist} — ${song.title} is already verified.`,
        tone: "muted",
      };
    }
    const lk = result.lookup || {};
    const songOut = result.song || song;
    const name = `${songOut.artist || song.artist} — ${songOut.title || song.title}`;
    const year = lk.year ?? songOut.year ?? "?";
    const mb = lk.mb_year;
    const ai = lk.openai_year;
    const filterNote =
      confidenceEl.value === "needs_review"
        ? " Removed from Needs review."
        : "";

    if (result.applied) {
      let detail = `Verified ${name} → ${year}.`;
      if (lk.reason === "openai_high_over_mb" && mb != null) {
        detail = `Verified ${name} → ${year} (OpenAI over MB ${mb}).`;
      } else if (lk.reason === "years_agree" && mb != null && ai != null) {
        detail = `Verified ${name} → ${year} (MusicBrainz + OpenAI agreed).`;
      }
      if (result.openai_configured === false) {
        detail += " OpenAI key missing — MusicBrainz only.";
      }
      detail += filterNote;
      return { title: "Lookup applied", detail, tone: "success" };
    }

    if (lk.reason === "years_disagree") {
      return {
        title: "Lookup needs review",
        detail: `Suggested ${year} for ${name}. OpenAI ${ai ?? "—"} vs MB ${mb ?? "—"} — not applied.`,
        tone: "warn",
      };
    }

    let detail = `Suggested ${year} for ${name} (${lk.confidence || "?"}, ${lk.source || "?"}). Not applied.`;
    if (result.openai_configured === false) {
      detail += " OpenAI key missing.";
    }
    return { title: "Lookup complete", detail, tone: "warn" };
  }

  function formatTime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.floor(seconds);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function resetScrubber() {
    scrubber.max = "0";
    scrubber.value = "0";
    timeElapsed.textContent = "0:00";
    timeDuration.textContent = "0:00";
  }

  function updateScrubberFromPlayer() {
    if (scrubbing) return;
    const duration = player.duration;
    if (Number.isFinite(duration) && duration > 0) {
      scrubber.max = String(duration);
      timeDuration.textContent = formatTime(duration);
    }
    scrubber.value = String(player.currentTime || 0);
    timeElapsed.textContent = formatTime(player.currentTime || 0);
  }

  function stopPlayback() {
    player.pause();
    player.removeAttribute("src");
    player.load();
    playingId = null;
    isPaused = false;
    scrubbing = false;
    playerBar.hidden = true;
    nowPlaying.textContent = "";
    $("btn-pause").textContent = "Pause";
    resetScrubber();
    renderRows();
  }

  function syncPauseButton() {
    const btn = $("btn-pause");
    if (!btn) return;
    btn.textContent = isPaused || player.paused ? "Resume" : "Pause";
  }

  function updateRowPlayButtons() {
    bodyEl.querySelectorAll("tr[data-id]").forEach((row) => {
      const btn = row.querySelector('[data-action="play"], [data-action="pause"]');
      if (!btn) return;
      if (row.dataset.id === playingId) {
        btn.textContent = isPaused || player.paused ? "Play" : "Pause";
        btn.dataset.action = isPaused || player.paused ? "play" : "pause";
      } else {
        btn.textContent = "Play";
        btn.dataset.action = "play";
      }
    });
  }

  function setStatus(msg, isError = false) {
    statusEl.textContent = msg || "";
    statusEl.style.color = isError ? "var(--danger)" : "var(--muted)";
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    let data = null;
    const text = await res.text();
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      const detail = data?.detail || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function renderStats(payload) {
    const counts = payload.counts || {};
    const items = [
      ["Shown", payload.total],
      ["Verified", payload.verified || 0],
      ["Medium", counts.medium || 0],
      ["Low", counts.low || 0],
      ["Missing", counts.missing || 0],
    ];
    statsEl.innerHTML = items
      .map(
        ([label, value]) =>
          `<div class="stat"><strong>${value}</strong><span>${label}</span></div>`
      )
      .join("");
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderRows() {
    const cols = Math.max(visibleColumnCount(), 1);
    if (!songs.length) {
      bodyEl.innerHTML = `<tr><td colspan="${cols}" class="empty">No songs match these filters.</td></tr>`;
      applyColumnVisibility();
      return;
    }

    bodyEl.innerHTML = songs
      .map((s) => {
        const conf = s.confidence || "missing";
        const year = s.year ?? "";
        const playing = s.id === playingId ? "is-playing" : "";
        const duration =
          s.duration_secs != null && Number.isFinite(s.duration_secs)
            ? formatTime(s.duration_secs)
            : "—";
        const genre = s.genre || "—";
        return `
          <tr data-id="${s.id}" class="${playing}">
            <td data-col="track">${s.track_num ?? "—"}</td>
            <td data-col="artist">${escapeHtml(s.artist)}</td>
            <td data-col="title">${escapeHtml(s.title)}</td>
            <td data-col="year">
              <input class="year-input" type="number" min="1900" max="2100"
                value="${year}" data-action="year" aria-label="Year for ${escapeHtml(s.title)}" />
            </td>
            <td data-col="genre">${escapeHtml(genre)}</td>
            <td data-col="duration">${duration}</td>
            <td data-col="format">${escapeHtml(formatDisplay(s))}</td>
            <td data-col="confidence"><span class="badge ${conf}">${conf}</span></td>
            <td data-col="source">${escapeHtml(s.source || "")}</td>
            <td data-col="actions">
              <div class="row-actions">
                <button type="button" class="btn tiny" data-action="${s.id === playingId && !isPaused ? "pause" : "play"}">${s.id === playingId && !isPaused ? "Pause" : "Play"}</button>
                <button type="button" class="btn tiny" data-action="verify" title="Accept the current year as correct. Marks the song verified so auto-lookup will not overwrite it."${s.verified ? " disabled" : ""}>Verify</button>
                <button type="button" class="btn tiny" data-action="edit">Edit</button>
                <button type="button" class="btn tiny" data-action="lookup" title="Query MusicBrainz + OpenAI. When both agree on the year, tags/filename (and corrected names) are applied automatically and marked verified.">Lookup</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
    applyColumnVisibility();
  }

  async function loadSongs() {
    const params = new URLSearchParams();
    const q = searchEl.value.trim();
    if (q) params.set("q", q);
    const conf = confidenceEl.value;
    if (conf) params.set("confidence", conf);
    params.set("sort", sortEl.value);
    params.set("order", "asc");

    setStatus("Loading…");
    try {
      const data = await api(`/api/songs?${params.toString()}`);
      songs = data.songs || [];
      lastSongPayload = data;
      renderStats(data);
      renderRows();
      updateBatchTooltip();
      setStatus(`${data.total} song${data.total === 1 ? "" : "s"}`);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function scheduleLoad() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(loadSongs, 200);
  }

  function songById(id) {
    return songs.find((s) => s.id === id);
  }

  async function patchSong(id, body) {
    const updated = await api(`/api/songs/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
    const idx = songs.findIndex((s) => s.id === id);
    if (idx >= 0) {
      // id may change if filename year changed
      songs[idx] = updated;
    }
    return updated;
  }

  function openEdit(song) {
    editingId = song.id;
    editSongLabel.textContent = `${song.artist} — ${song.title}`;
    editArtist.value = song.artist || "";
    editTitle.value = song.title || "";
    editYear.value = song.year ?? "";
    editNotes.value = song.notes || "";

    const parts = [];
    const oi = song.openai;
    if (oi && (oi.year || oi.artist || oi.title)) {
      parts.push(`
        <button type="button" class="candidate" data-openai="1"
          data-year="${oi.year ?? ""}"
          data-artist="${escapeHtml(oi.artist || "")}"
          data-title="${escapeHtml(oi.title || "")}">
          <span>OpenAI · ${oi.year ?? "?"} · ${escapeHtml(oi.artist || "")} — ${escapeHtml(oi.title || "")}</span>
          <span>${escapeHtml(oi.notes || oi.confidence || "")}</span>
        </button>`);
    }
    const cands = song.candidates || [];
    parts.push(
      ...cands.slice(0, 6).map(
        (c) => `
          <button type="button" class="candidate" data-year="${c.year}"
            data-title="${escapeHtml(c.title || "")}">
            <span>MB · ${c.year} · score ${c.score ?? "?"} · ${escapeHtml(c.title || "")}</span>
            <span>${escapeHtml(c.release_hint || "")}</span>
          </button>`
      )
    );
    editCandidates.innerHTML = parts.length
      ? parts.join("")
      : `<p class="dialog-song">No lookup candidates yet. Run Lookup first.</p>`;
    dialog.showModal();
  }

  bodyEl.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const row = btn.closest("tr[data-id]");
    if (!row) return;
    const id = row.dataset.id;
    const song = songById(id);
    if (!song) return;
    const action = btn.dataset.action;

    try {
      if (action === "play") {
        if (playingId === id && (isPaused || player.paused) && player.src) {
          isPaused = false;
          syncPauseButton();
          updateRowPlayButtons();
          await player.play();
          row.classList.add("is-playing");
          return;
        }
        player.src = `/api/media/${id}`;
        nowPlaying.textContent = `${song.artist} — ${song.title}`;
        playerBar.hidden = false;
        playingId = id;
        isPaused = false;
        scrubbing = false;
        resetScrubber();
        syncPauseButton();
        renderRows();
        await player.play();
      } else if (action === "pause") {
        player.pause();
        isPaused = true;
        syncPauseButton();
        updateRowPlayButtons();
      } else if (action === "verify") {
        btn.disabled = true;
        const yearInput = row.querySelector(".year-input");
        const yearVal = yearInput.value ? Number(yearInput.value) : song.year;
        if (yearVal && yearVal !== song.year) {
          await patchSong(id, { year: yearVal, verified: true });
        } else {
          await patchSong(id, { verified: true });
        }
        setStatus(`Verified: ${song.artist} — ${song.title}`);
        await loadSongs();
      } else if (action === "edit") {
        openEdit(song);
      } else if (action === "lookup") {
        btn.disabled = true;
        setStatus(`Looking up ${song.artist} — ${song.title} (MusicBrainz + OpenAI)…`);
        const result = await api(`/api/songs/${id}/lookup`, {
          method: "POST",
          body: JSON.stringify({ force: true }),
        });
        await loadSongs();
        const summary = summarizeLookup(song, result);
        showLookupResult(summary);
        setStatus(summary.title);
      }
    } catch (err) {
      if (action === "lookup") {
        showLookupResult({
          title: "Lookup failed",
          detail: err.message,
          tone: "error",
        });
      }
      setStatus(err.message, true);
      btn.disabled = false;
    }
  });

  bodyEl.addEventListener("change", async (e) => {
    const input = e.target.closest(".year-input");
    if (!input) return;
    const row = input.closest("tr[data-id]");
    if (!row) return;
    const id = row.dataset.id;
    const song = songById(id);
    if (!song) return;
    const year = input.value ? Number(input.value) : null;
    if (!year || year === song.year) return;
    try {
      setStatus(`Saving year ${year}…`);
      await patchSong(id, { year, verified: true });
      setStatus(`Updated ${song.artist} — ${song.title} → ${year}`);
      await loadSongs();
    } catch (err) {
      setStatus(err.message, true);
      input.value = song.year ?? "";
    }
  });

  editCandidates.addEventListener("click", (e) => {
    const btn = e.target.closest(".candidate");
    if (!btn) return;
    if (btn.dataset.year) editYear.value = btn.dataset.year;
    if (btn.dataset.artist) editArtist.value = btn.dataset.artist;
    if (btn.dataset.title) editTitle.value = btn.dataset.title;
  });

  $("edit-cancel").addEventListener("click", () => dialog.close());

  editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!editingId) return;
    const year = Number(editYear.value);
    const artist = editArtist.value.trim();
    const title = editTitle.value.trim();
    const notes = editNotes.value;
    try {
      await patchSong(editingId, { year, artist, title, notes, verified: true });
      dialog.close();
      setStatus(`Saved & verified ${artist} — ${title} (${year})`);
      await loadSongs();
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  $("lookup-result-dismiss").addEventListener("click", () => {
    clearLookupResult();
  });

  batchSizeEl.addEventListener("change", updateBatchTooltip);

  lookupBatchBtn.addEventListener("click", async () => {
    const n = batchSize();
    const beforeNeeding = libraryTotals().needingReview;
    const willProcess = Math.min(n, beforeNeeding || n);
    if (
      !confirm(
        `Look up the next ${willProcess} song${willProcess === 1 ? "" : "s"} with MusicBrainz + OpenAI?\n\n` +
          `About ${beforeNeeding} still need review. This does not process the whole library.`
      )
    ) {
      return;
    }

    const btn = lookupBatchBtn;
    btn.disabled = true;
    setStatus(`Running batch lookup for ${willProcess} song${willProcess === 1 ? "" : "s"}…`);
    try {
      const data = await api(`/api/lookup/batch?limit=${n}&force=true`, { method: "POST" });
      await loadSongs();
      const applied = data.applied || 0;
      const processed = data.processed || 0;
      const remaining = libraryTotals().needingReview;
      let detail =
        `Looked up ${processed} of ~${beforeNeeding || processed} needing review; auto-applied ${applied}. ` +
        `About ${remaining} still need review.`;
      if (applied > 0 && confidenceEl.value === "needs_review") {
        detail += " Applied songs left Needs review.";
      }
      if (data.openai_configured === false) {
        detail += " OpenAI key missing — MusicBrainz only.";
      }
      showLookupResult({
        title: "Lookup batch complete",
        detail,
        tone: applied > 0 ? "success" : "warn",
      });
      setStatus("Lookup batch complete");
      updateBatchTooltip();
    } catch (err) {
      showLookupResult({
        title: "Lookup batch failed",
        detail: err.message,
        tone: "error",
      });
      setStatus(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  rescanBtn.addEventListener("click", async () => {
    if (
      !confirm(
        "Scan music/ for files not yet ingested and run year lookup + genre fill?\n\n" +
          "Drop .mp3/.flac into music/ first. Files already shown in the table can still be new if they haven’t been ingested. Previously ingested tracks are skipped."
      )
    ) {
      return;
    }
    const btn = rescanBtn;
    btn.disabled = true;
    setStatus("Scanning for new songs and ingesting…");
    try {
      const data = await api("/api/library/rescan?ingest=true", { method: "POST" });
      await loadSongs();
      const n = data.new_count || 0;
      const yearApplied = data.year_applied || 0;
      const yearLooked = data.year_looked_up || 0;
      const genreApplied = data.genre_applied || 0;
      const needing = data.needing_review ?? libraryTotals().needingReview;
      const dupes = data.duplicates || [];
      let detail =
        n === 0
          ? "No new files found in music/."
          : `Found ${n} new song${n === 1 ? "" : "s"}; looked up years on ${yearLooked} (auto-applied ${yearApplied}); genres on ${genreApplied}. About ${needing} still need review.`;
      if (dupes.length) {
        detail += ` Warning: ${dupes.length} possible duplicate${dupes.length === 1 ? "" : "s"} (same artist/title as an existing track).`;
      }
      showLookupResult({
        title: n === 0 ? "Rescan complete" : "Ingest complete",
        detail,
        tone: n === 0 ? "muted" : yearApplied > 0 || genreApplied > 0 ? "success" : "warn",
      });
      setStatus(n === 0 ? "No new songs" : `Ingested ${n} new song${n === 1 ? "" : "s"}`);
      updateBatchTooltip();
    } catch (err) {
      showLookupResult({
        title: "Rescan failed",
        detail: err.message,
        tone: "error",
      });
      setStatus(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  matchCsvBtn.addEventListener("click", () => {
    matchCsvInput.value = "";
    matchCsvInput.click();
  });

  matchCsvInput.addEventListener("change", async () => {
    const file = matchCsvInput.files && matchCsvInput.files[0];
    if (!file) return;
    const btn = matchCsvBtn;
    btn.disabled = true;
    setStatus(`Matching CSV (${file.name})…`);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch("/api/match/csv", { method: "POST", body: form });
      if (!res.ok) {
        let detail = res.statusText;
        try {
          const errBody = await res.json();
          detail = errBody.detail || detail;
        } catch {
          /* ignore */
        }
        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      }
      const matched = Number(res.headers.get("X-Match-Count") || 0);
      const queried = Number(res.headers.get("X-Query-Count") || 0);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "coda-matches.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showLookupResult({
        title: "CSV match complete",
        detail: `Matched ${matched} of ${queried} row${queried === 1 ? "" : "s"}. Download started (coda-matches.csv).`,
        tone: matched > 0 ? "success" : "warn",
      });
      setStatus(`Matched ${matched} of ${queried} CSV rows`);
    } catch (err) {
      showLookupResult({
        title: "CSV match failed",
        detail: err.message,
        tone: "error",
      });
      setStatus(err.message, true);
    } finally {
      btn.disabled = false;
      matchCsvInput.value = "";
    }
  });

  fillGenresBtn.addEventListener("click", async () => {
    const n = batchSize();
    const willProcess = Math.min(n, songs.length || n);
    if (
      !confirm(
        `Overwrite genre tags from MusicBrainz for up to ${willProcess} song${willProcess === 1 ? "" : "s"}?\n\n` +
          `Prioritizes leftover junk (e.g. A Cappella) and blanks first, then other tracks. ` +
          `Official genres only — blank if MusicBrainz has none. Free — no OpenAI.`
      )
    ) {
      return;
    }

    const btn = fillGenresBtn;
    btn.disabled = true;
    setStatus(`Refilling genres for up to ${n} song${n === 1 ? "" : "s"} (MusicBrainz)…`);
    try {
      const data = await api(`/api/genre/batch?limit=${n}&force=true`, { method: "POST" });
      await loadSongs();
      const applied = data.applied || 0;
      const processed = data.processed || 0;
      const failed = data.failed || 0;
      const junk = data.remaining_junk ?? 0;
      const blank = data.remaining_blank ?? 0;
      const results = data.results || [];
      const updated = results.filter((r) => r.applied);
      const cleared = updated.filter((r) => !(r.genre || "").trim());
      const withGenre = updated.filter((r) => (r.genre || "").trim());
      const maxList = 25;
      const lines = [
        `Updated ${applied} of ${processed}` +
          (failed ? `; ${failed} with no official MusicBrainz genre` : "") +
          `. Remaining junk: ${junk}. Blank: ${blank}.`,
      ];
      if (withGenre.length) {
        lines.push("", "Set genre:");
        withGenre.slice(0, maxList).forEach((r) => {
          lines.push(`• ${r.artist} — ${r.title} → ${r.genre}`);
        });
        if (withGenre.length > maxList) {
          lines.push(`…and ${withGenre.length - maxList} more`);
        }
      }
      if (cleared.length) {
        lines.push("", "Cleared (no official MB genre):");
        cleared.slice(0, maxList).forEach((r) => {
          lines.push(`• ${r.artist} — ${r.title}`);
        });
        if (cleared.length > maxList) {
          lines.push(`…and ${cleared.length - maxList} more`);
        }
      }
      showLookupResult({
        title: "Fill genres complete",
        detail: lines.join("\n"),
        tone: applied > 0 ? "success" : "warn",
      });
      setStatus(
        applied > 0
          ? `Fill genres: updated ${applied} song${applied === 1 ? "" : "s"}`
          : "Fill genres: no tags changed"
      );
    } catch (err) {
      showLookupResult({
        title: "Fill genres failed",
        detail: err.message,
        tone: "error",
      });
      setStatus(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("btn-apply-dry").addEventListener("click", async () => {
    try {
      const data = await api("/api/apply/high-confidence", {
        method: "POST",
        body: JSON.stringify({ dry_run: true, min_confidence: "high" }),
      });
      setStatus(`Would apply ${data.count} high-confidence year(s)`);
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  $("btn-apply").addEventListener("click", async () => {
    const btn = $("btn-apply");
    if (!confirm("Write high-confidence suggested years to tags and filenames, and mark them verified?")) {
      return;
    }
    btn.disabled = true;
    try {
      const data = await api("/api/apply/high-confidence", {
        method: "POST",
        body: JSON.stringify({ dry_run: false, min_confidence: "high" }),
      });
      setStatus(`Applied ${data.count} year(s)${data.errors?.length ? `, ${data.errors.length} error(s)` : ""}`);
      await loadSongs();
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("btn-pause").addEventListener("click", async () => {
    if (!playingId) return;
    if (player.paused) {
      isPaused = false;
      syncPauseButton();
      updateRowPlayButtons();
      try {
        await player.play();
      } catch (err) {
        setStatus(err.message, true);
      }
    } else {
      player.pause();
      isPaused = true;
      syncPauseButton();
      updateRowPlayButtons();
    }
  });

  $("btn-stop").addEventListener("click", () => {
    stopPlayback();
    setStatus("Playback stopped");
  });

  player.addEventListener("play", () => {
    isPaused = false;
    syncPauseButton();
    updateRowPlayButtons();
  });

  player.addEventListener("pause", () => {
    if (!playingId || !player.src) return;
    if (!player.ended) {
      isPaused = true;
      syncPauseButton();
      updateRowPlayButtons();
    }
  });

  player.addEventListener("loadedmetadata", updateScrubberFromPlayer);
  player.addEventListener("durationchange", updateScrubberFromPlayer);
  player.addEventListener("timeupdate", updateScrubberFromPlayer);

  player.addEventListener("ended", () => {
    isPaused = true;
    syncPauseButton();
    updateRowPlayButtons();
    updateScrubberFromPlayer();
    setStatus("Playback finished");
  });

  scrubber.addEventListener("pointerdown", () => {
    scrubbing = true;
  });

  scrubber.addEventListener("pointerup", () => {
    scrubbing = false;
    updateScrubberFromPlayer();
  });

  scrubber.addEventListener("pointercancel", () => {
    scrubbing = false;
    updateScrubberFromPlayer();
  });

  scrubber.addEventListener("input", () => {
    const t = Number(scrubber.value);
    timeElapsed.textContent = formatTime(t);
    if (Number.isFinite(t)) {
      player.currentTime = t;
    }
  });

  scrubber.addEventListener("change", () => {
    scrubbing = false;
    updateScrubberFromPlayer();
  });

  searchEl.addEventListener("input", scheduleLoad);
  confidenceEl.addEventListener("change", loadSongs);
  sortEl.addEventListener("change", loadSongs);
  $("columns-panel").addEventListener("change", onColumnToggle);

  renderColumnsPanel();
  applyColumnVisibility();
  loadSongs();
})();
