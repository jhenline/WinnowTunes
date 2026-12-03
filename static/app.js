(() => {
  const $ = (id) => document.getElementById(id);

  const searchEl = $("search");
  const searchModeArtistsBtn = $("search-mode-artists");
  const searchModeAlbumsBtn = $("search-mode-albums");
  const searchModeSongsBtn = $("search-mode-songs");
  const confidenceEl = $("confidence");
  const ratingFilterEl = $("rating-filter");
  const ratingFilterField = ratingFilterEl ? ratingFilterEl.closest(".field") : null;
  const sortEl = $("sort");
  const libraryCrumb = $("library-crumb");
  let libraryView = { artistId: "", artistName: "", albumId: "", albumName: "" };
  const bodyEl = $("songs-body");
  const statsEl = $("stats");
  const statusEl = $("status");
  const rescanBtn = $("btn-rescan");
  const lookupResultEl = $("lookup-result");
  const lookupResultTitle = $("lookup-result-title");
  const lookupResultDetail = $("lookup-result-detail");
  const playerBar = $("player-bar");
  const playerDock = $("player-dock");
  const sourceSection = $("source-section");
  const DOCK_QUERY = "(pointer: coarse), (max-width: 640px)";
  const player = $("player");
  const nowBox = $("now-box");
  const nowBoxArt = $("now-box-art");
  const nowBoxKicker = $("now-box-kicker");
  const nowBoxTitle = $("now-box-title");
  const nowBoxAlbum = $("now-box-album");
  const nowBoxYear = $("now-box-year");
  const nowBoxArtist = $("now-box-artist");
  const nowBoxInfo = $("now-box-info");
  const nowBoxLookup = $("now-box-lookup");
  const nowBoxOwn = $("now-box-own");
  const nowBoxOwnActions = $("now-box-own-actions");
  const nowBoxOwnAdd = $("now-box-own-add");
  const nowBoxRating = $("now-box-rating");
  const skipDislikedEl = $("skip-disliked");
  const askWhereToPlayEl = $("ask-where-to-play");
  let radioNowQuery = null;
  const aboutCache = new Map();
  const aboutPending = new Map();
  let aboutRequest = 0;
  const queuePanel = $("queue-panel");
  const queueList = $("queue-list");
  const queueToggle = $("btn-queue-toggle");
  const scrubber = $("player-scrubber");
  const timeElapsed = $("player-time-elapsed");
  const timeDuration = $("player-time-duration");
  const outputSelect = $("output-select");
  const up2DevicesWrap = $("up2stream-devices-wrap");
  const up2DevicesEl = $("up2stream-devices");
  const groupVolume = $("group-volume");
  const groupVolumeSlider = $("group-volume-slider");
  const groupVolumeDown = $("group-volume-down");
  const groupVolumeUp = $("group-volume-up");
  const groupVolumeValue = $("group-volume-value");
  const deviceAddForm = $("device-add");
  const deviceAddToggle = $("device-add-toggle");
  const deviceReorderToggle = $("device-reorder-toggle");
  let deviceReorderMode = false;
  const up2Hint = $("up2stream-hint");
  const receiverInput = $("receiver-input");
  const receiverPower = $("btn-receiver-power");
  const receiverHint = $("receiver-hint");
  const receiverDialog = $("receiver-dialog");
  const receiverVolumeSlider = $("receiver-volume-slider");
  const receiverVolumeDown = $("receiver-volume-down");
  const receiverVolumeUp = $("receiver-volume-up");
  const receiverVolumeValue = $("receiver-volume-value");
  let receiverVolumeDragging = false;
  let receiverVolumeTimer = null;
  const sound2ch = $("btn-sound-2ch");
  const sound7ch = $("btn-sound-7ch");
  const SOUND_2CH = "2ch Stereo";
  const SOUND_7CH = "7ch Stereo";
  const dialog = $("edit-dialog");
  const editForm = $("edit-form");
  const editArtist = $("edit-artist");
  const editTitle = $("edit-title");
  const editYear = $("edit-year");
  const editAlbum = $("edit-album");
  const editAlbumArtist = $("edit-album-artist");
  const editGenre = $("edit-genre");
  const editNotes = $("edit-notes");
  const editAlbumBtn = $("btn-edit-album");
  const albumDialog = $("album-edit-dialog");
  const albumEditForm = $("album-edit-form");
  const albumEditLabel = $("album-edit-label");
  const albumEditTitle = $("album-edit-title");
  const albumEditArtist = $("album-edit-artist");
  const albumEditYear = $("album-edit-year");
  const albumEditGenre = $("album-edit-genre");
  const albumEditShelf = $("album-edit-shelf");
  const albumSuggestBtn = $("album-suggest");
  const albumSuggestResult = $("album-suggest-result");
  const albumSuggestActions = $("album-suggest-actions");
  const albumUseYear = $("album-use-year");
  const albumUseGenre = $("album-use-genre");
  const albumArtCurrent = $("album-art-current");
  const albumFindCoversBtn = $("album-find-covers");
  const albumArtStatus = $("album-art-status");
  const albumArtGrid = $("album-art-grid");
  const albumCoverBust = new Map();
  const songSuggestBtn = $("song-suggest");
  const songSuggestResult = $("song-suggest-result");
  const songSuggestActions = $("song-suggest-actions");
  const songUseYear = $("song-use-year");
  const editSongLabel = $("edit-song-label");
  const editCandidates = $("edit-candidates");

  let songs = [];
  let artistRows = [];
  let albumRows = [];
  let editingId = null;
  const QUEUE_STORAGE_KEY = "coda-queue";
  const NOW_PLAYING_KEY = "coda.nowPlaying";
  const QUEUE_COLLAPSED_KEY = "coda.queueCollapsed";
  const PLAYER_DOCK_COLLAPSED_KEY = "coda.playerDockCollapsed";
  let queueCollapsed = localStorage.getItem(QUEUE_COLLAPSED_KEY) === "1";
  let playerDockCollapsed = localStorage.getItem(PLAYER_DOCK_COLLAPSED_KEY) === "1";
  const dockToggle = $("btn-dock-toggle");
  const dockToggleBar = $("btn-dock-toggle-bar");
  let queue = [];
  let queueIndex = -1;
  let queueRevision = 0;
  let queueSyncInFlight = false;
  let queueNeedsSync = false;
  let queueAdvancing = false;
  let suppressQueueAdvance = false;
  let queueActivated = false;
  let playbackEpoch = 0;
  let playingId = null;
  let currentStation = null;
  let currentYoutube = null;
  let isPaused = false;
  let scrubbing = false;
  let debounceTimer = null;
  let hostSaveTimer = null;
  let remotePollTimer = null;
  let ignoreRemoteStopUntil = 0;
  let remotePlayStartedAt = 0;
  let remoteStuckPollCount = 0;
  let lastRemoteStatusError = "";
  let remoteDurationSecs = 0;
  const PLAY_LOG_THRESHOLD = 0.25;
  let playLogged = false;
  let playDurationKnown = false;
  let adoptingHouseQueue = false;
  let handoffSeekPending = null;
  let handoffSeekApplying = false;
  let handoffBrowserPending = null;
  let lastOutput = "browser";
  let volumeDraggingId = null;
  let volumeSaveTimers = {};
  let groupVolumeDragging = false;
  let groupVolumePointer = false;
  let groupVolumeAnchor = null;
  let groupVolumeSaveTimer = null;
  let groupVolumeDragTimer = null;
  let playerGroupHostId = "";
  let playerDevices = [];
  let editingDeviceId = null;
  let toneOpenIds = new Set();
  let toneSaveTimers = {};
  const REMOTE_FETCH_WAIT_MS = 6000;
  const OUTPUT_STORAGE_KEY = "coda.output";
  const SOURCE_STORAGE_KEY = "coda.source";
  const SOURCE_IDS = ["radio", "library", "youtube"];

  const COLUMN_DEFS = [
    { id: "art", label: "Cover" },
    { id: "track", label: "#" },
    { id: "artist", label: "Artist" },
    { id: "title", label: "Title" },
    { id: "album", label: "Album" },
    { id: "year", label: "Year" },
    { id: "genre", label: "Genre" },
    { id: "duration", label: "Duration" },
    { id: "format", label: "Format" },
    { id: "rating", label: "Rating" },
    { id: "confidence", label: "Confidence" },
    { id: "source", label: "Source" },
    { id: "actions", label: "Actions" },
  ];
  const DEFAULT_COLUMNS = {
    art: true,
    track: true,
    artist: true,
    title: true,
    album: false,
    year: true,
    genre: true,
    duration: true,
    format: true,
    rating: false,
    confidence: false,
    source: false,
    actions: true,
  };
  const COLUMNS_STORAGE_KEY = "coda.columns";
  const SKIP_DISLIKED_KEY = "coda.skipDisliked";
  const ASK_WHERE_KEY = "coda.askWhereToPlay";
  const SEARCH_MODE_KEY = "coda.searchMode";
  function parseSearchMode(value) {
    if (value === "songs" || value === "albums") return value;
    return "artists";
  }
  let searchMode = parseSearchMode(localStorage.getItem(SEARCH_MODE_KEY));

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

  const TRACK_HEAD_HTML = `
              <th data-col="art" aria-label="Cover"></th>
              <th data-col="track">#</th>
              <th data-col="artist">Artist</th>
              <th data-col="title">Title</th>
              <th data-col="album">Album</th>
              <th data-col="year">Year</th>
              <th data-col="genre">Genre</th>
              <th data-col="duration">Duration</th>
              <th data-col="format">Format</th>
              <th data-col="rating">Rating</th>
              <th data-col="confidence">Confidence</th>
              <th data-col="source">Source</th>
              <th data-col="actions">Actions</th>`;
  const songsTable = $("songs-table");
  const songsHeadRow = songsTable.querySelector("thead tr");
  const sortField = sortEl.closest(".field");
  const columnsField = $("columns-menu").closest(".field");
  const libraryToolbar = $("library-panel").querySelector(".toolbar");
  const librarySearchBtn = $("btn-library-search");
  const LIBRARY_SEARCH_KEY = "coda.librarySearchOpen";
  let librarySearchOpen = localStorage.getItem(LIBRARY_SEARCH_KEY) === "1";
  let libraryTableMode = "tracks";

  function libraryFiltersMedia() {
    return window.matchMedia("(pointer: coarse), (max-width: 900px)");
  }

  function applyLibraryFilterState() {
    if (!librarySearchBtn) return;
    const ratingActive = ratingFilterEl && ratingFilterEl.value;
    librarySearchBtn.classList.toggle(
      "has-active-filters",
      Boolean(confidenceEl.value || ratingActive)
    );
  }

  function applyLibrarySearchOpen() {
    if (libraryToolbar) libraryToolbar.classList.toggle("is-search-open", librarySearchOpen);
    if (!librarySearchBtn) return;
    librarySearchBtn.setAttribute("aria-expanded", librarySearchOpen ? "true" : "false");
    librarySearchBtn.textContent = librarySearchOpen ? "Hide Filters" : "Filters";
    applyLibraryFilterState();
  }

  function setLibrarySearchOpen(on) {
    librarySearchOpen = Boolean(on);
    localStorage.setItem(LIBRARY_SEARCH_KEY, librarySearchOpen ? "1" : "0");
    applyLibrarySearchOpen();
  }

  function closeLibraryFiltersAfterApply() {
    if (libraryFiltersMedia().matches) setLibrarySearchOpen(false);
    applyLibraryFilterState();
  }

  function visibleColumnCount() {
    return COLUMN_DEFS.reduce((n, c) => n + (columnPrefs[c.id] ? 1 : 0), 0);
  }

  function showAlbumArtistColumn() {
    return Boolean(searchEl.value.trim()) || !libraryView.artistId;
  }

  function libraryColumnCount(mode = libraryTableMode) {
    if (mode === "artists") return 4;
    if (mode === "albums") return showAlbumArtistColumn() ? 5 : 4;
    return Math.max(visibleColumnCount(), 1);
  }

  function setLibraryTableMode(mode) {
    libraryTableMode = mode;
    songsTable.dataset.mode = mode;
    const tracks = mode === "tracks";
    sortField.hidden = !tracks;
    if (ratingFilterField) ratingFilterField.hidden = !tracks;
    columnsField.hidden = !tracks;
    if (!tracks) $("columns-menu").open = false;
    libraryToolbar.classList.toggle("browse-mode", !tracks);
    if (mode === "albums") {
      const showArtist = showAlbumArtistColumn();
      songsHeadRow.innerHTML = `
              <th data-col="art" aria-label="Cover"></th>
              <th data-col="album">Album</th>
              ${showArtist ? `<th data-col="artist">Artist</th>` : ""}
              <th data-col="tracks">Tracks</th>
              <th data-col="actions">Actions</th>`;
      return;
    }
    if (mode === "artists") {
      songsHeadRow.innerHTML = `
              <th data-col="artist">Artist</th>
              <th data-col="albums">Albums</th>
              <th data-col="tracks">Tracks</th>
              <th data-col="actions">Actions</th>`;
      return;
    }
    songsHeadRow.innerHTML = TRACK_HEAD_HTML;
    applyColumnVisibility();
  }

  function applyColumnVisibility() {
    if (libraryTableMode !== "tracks") return;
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

  function formatTime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.floor(seconds);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function resetScrubber() {
    scrubber.disabled = false;
    scrubber.max = "0";
    scrubber.value = "0";
    timeElapsed.textContent = "0:00";
    timeDuration.textContent = "0:00";
  }

  function outputIsRemote() {
    return outputSelect.value === "up2stream";
  }

  function playbackPaused() {
    return outputIsRemote() ? isPaused : isPaused || player.paused;
  }

  function stopRemotePoll() {
    if (remotePollTimer) {
      clearInterval(remotePollTimer);
      remotePollTimer = null;
    }
  }

  function outputDestinationLabel() {
    if (!outputIsRemote()) return "Browser";
    const names = selectedDeviceNames();
    return names.length ? names.join(", ") : "House Location(s)";
  }

  function syncOutputDest() {
    const dest = $("output-dest");
    if (dest) dest.textContent = outputDestinationLabel();
  }

  function setDeviceReorderMode(on) {
    deviceReorderMode = Boolean(on);
    if (deviceReorderToggle) {
      deviceReorderToggle.setAttribute("aria-pressed", deviceReorderMode ? "true" : "false");
    }
    renderDevices();
  }

  function syncDeviceHeaderButtons() {
    const remote = outputIsRemote();
    const canReorder = remote && playerDevices.length >= 2;
    if (deviceReorderToggle) {
      deviceReorderToggle.hidden = !canReorder;
    }
    if (!canReorder && deviceReorderMode) {
      deviceReorderMode = false;
      if (deviceReorderToggle) deviceReorderToggle.setAttribute("aria-pressed", "false");
    }
    if (deviceAddToggle) {
      deviceAddToggle.hidden = !remote || !deviceAddForm.hidden;
    }
  }

  function syncOutputUi() {
    const remote = outputIsRemote();
    up2DevicesWrap.hidden = !remote;
    up2Hint.hidden = !remote;
    if (!remote) {
      setDeviceAddOpen(false);
      setDeviceReorderMode(false);
    }
    syncDeviceHeaderButtons();
    syncOutputDest();
  }

  function setSource(id, { focus = false } = {}) {
    const source = SOURCE_IDS.includes(id) ? id : "library";
    localStorage.setItem(SOURCE_STORAGE_KEY, source);
    SOURCE_IDS.forEach((name) => {
      const tab = $(`source-tab-${name}`);
      const panel = $(`${name}-panel`);
      const on = name === source;
      if (tab) {
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;
        if (on && focus) tab.focus();
      }
      if (panel) panel.hidden = !on;
    });
  }

  function initSourceTabs() {
    setSource(localStorage.getItem(SOURCE_STORAGE_KEY) || "library");
    const tabs = $("source-tabs");
    if (!tabs) return;
    tabs.addEventListener("click", (e) => {
      const tab = e.target.closest("[data-source]");
      if (!tab || !tabs.contains(tab)) return;
      setSource(tab.dataset.source);
    });
    tabs.addEventListener("keydown", (e) => {
      const tab = e.target.closest("[data-source]");
      if (!tab || !tabs.contains(tab)) return;
      const i = SOURCE_IDS.indexOf(tab.dataset.source);
      if (i < 0) return;
      let next = -1;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % SOURCE_IDS.length;
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i - 1 + SOURCE_IDS.length) % SOURCE_IDS.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = SOURCE_IDS.length - 1;
      if (next < 0) return;
      e.preventDefault();
      setSource(SOURCE_IDS[next], { focus: true });
    });
  }

  function selectedDeviceNames() {
    return playerDevices.filter((d) => d.selected).map((d) => d.name);
  }

  function checkedDevices() {
    return playerDevices.filter((d) => d.selected);
  }

  function syncHostDevice() {
    const selected = checkedDevices();
    return selected.find((d) => d.id === playerGroupHostId) || selected[0] || null;
  }

  function deviceVolume(device) {
    const vol = Number(device && device.volume);
    return Number.isFinite(vol) ? Math.round(vol) : null;
  }

  function syncGroupVolume() {
    const selected = checkedDevices();
    const show = selected.length >= 2;
    groupVolume.hidden = !show;
    if (!show || groupVolumeDragging) return;
    const vol = deviceVolume(syncHostDevice());
    const disabled = vol == null;
    groupVolumeSlider.disabled = disabled;
    groupVolumeDown.disabled = disabled;
    groupVolumeUp.disabled = disabled;
    if (vol == null) return;
    groupVolumeSlider.value = String(vol);
    groupVolumeValue.textContent = String(vol);
    groupVolumeAnchor = vol;
  }

  function deviceHasTone(device) {
    return Number.isFinite(Number(device && device.bass)) && Number.isFinite(Number(device && device.treble));
  }

  function toneSigned(raw) {
    const n = Math.round(Number(raw)) - 5;
    if (!Number.isFinite(n)) return "0";
    return n > 0 ? `+${n}` : String(n);
  }

  function toneBandHtml(device, band) {
    const raw = Math.max(0, Math.min(10, Math.round(Number(device[band]))));
    const label = band === "bass" ? "Bass" : "Treble";
    return `
      <div class="tone-band">
        <span class="tone-band-label">${label}</span>
        <button type="button" class="volume-nudge" data-action="tone-nudge" data-band="${band}" data-delta="-1" aria-label="Lower ${label}">−</button>
        <input type="range" class="volume-slider" data-action="tone-device" data-band="${band}" min="0" max="10" step="1" value="${raw}" aria-label="${label} for ${escapeHtml(device.name)}" />
        <button type="button" class="volume-nudge" data-action="tone-nudge" data-band="${band}" data-delta="1" aria-label="Raise ${label}">+</button>
        <span class="device-vol" data-tone-label="${band}">${toneSigned(raw)}</span>
      </div>`;
  }

  function tonePanelHtml(device) {
    const open = toneOpenIds.has(device.id) ? " open" : "";
    return `
      <details class="device-tone"${open}>
        <summary>Tone</summary>
        <div class="tone-bands">
          ${toneBandHtml(device, "bass")}
          ${toneBandHtml(device, "treble")}
        </div>
      </details>`;
  }

  function paintDeviceTone(id, band, value) {
    const row = up2DevicesEl.querySelector(`[data-device-id="${id}"]`);
    if (!row) return;
    const slider = row.querySelector(`[data-action='tone-device'][data-band='${band}']`);
    const label = row.querySelector(`[data-tone-label='${band}']`);
    if (slider) slider.value = String(value);
    if (label) label.textContent = toneSigned(value);
  }

  function queueDeviceToneSave(id, band, value) {
    const device = playerDevices.find((d) => d.id === id);
    if (device) device[band] = value;
    paintDeviceTone(id, band, value);
    const key = `${id}:${band}`;
    clearTimeout(toneSaveTimers[key]);
    toneSaveTimers[key] = setTimeout(() => {
      api("/api/player/tone", {
        method: "POST",
        body: JSON.stringify({ device_id: id, [band]: value }),
      }).catch((err) => setStatus(err.message, true));
    }, 120);
  }

  function nudgeDeviceTone(id, band, delta) {
    const device = playerDevices.find((d) => d.id === id);
    const current = device ? Number(device[band]) : NaN;
    const row = up2DevicesEl.querySelector(`[data-device-id="${id}"]`);
    const slider = row && row.querySelector(`[data-action='tone-device'][data-band='${band}']`);
    const from = Number.isFinite(current) ? current : Number(slider && slider.value);
    if (!Number.isFinite(from)) return;
    const next = Math.max(0, Math.min(10, Math.round(from) + delta));
    queueDeviceToneSave(id, band, next);
  }

  function deviceReorderHtml(index, count, name) {
    if (!deviceReorderMode || count < 2) return "";
    const upOff = index === 0 ? " disabled" : "";
    const downOff = index === count - 1 ? " disabled" : "";
    const label = escapeHtml(name);
    return `
      <div class="device-reorder" aria-label="Reorder ${label}">
        <button type="button" class="volume-nudge" data-action="move-device-up"${upOff} aria-label="Move ${label} up">↑</button>
        <button type="button" class="volume-nudge" data-action="move-device-down"${downOff} aria-label="Move ${label} down">↓</button>
      </div>`;
  }

  async function moveDevice(id, delta) {
    const i = playerDevices.findIndex((d) => d.id === id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= playerDevices.length) return;
    const next = playerDevices.slice();
    const tmp = next[i];
    next[i] = next[j];
    next[j] = tmp;
    playerDevices = next;
    renderDevices();
    try {
      await api("/api/player/devices/order", {
        method: "PUT",
        body: JSON.stringify({ ids: playerDevices.map((d) => d.id) }),
      });
      syncOutputDest();
    } catch (err) {
      await loadPlayerConfig();
      setStatus(err.message, true);
    }
  }

  function renderDevices() {
    syncGroupVolume();
    syncOutputDest();
    if (!playerDevices.length) {
      up2DevicesEl.innerHTML = `<p class="device-host">No speakers yet.</p>`;
      return;
    }
    const count = playerDevices.length;
    up2DevicesEl.innerHTML = playerDevices
      .map((d, index) => {
        if (editingDeviceId === d.id) {
          return `
            <div class="device-row" data-device-id="${d.id}">
              <form class="device-edit" data-action="save-device">
                <input name="name" value="${escapeHtml(d.name)}" required maxlength="40" aria-label="Speaker name" />
                <input name="note" value="${escapeHtml(d.note || "")}" maxlength="80" placeholder="Note (optional)" aria-label="Speaker note" />
                <input name="host" value="${escapeHtml(d.host)}" required aria-label="Speaker IP address" />
                <label class="device-yamaha">
                  <input type="checkbox" name="yamaha"${d.yamaha ? " checked" : ""} />
                  Attached to Yamaha receiver
                </label>
                <button type="submit" class="btn tiny">Save</button>
                <button type="button" class="btn tiny ghost" data-action="cancel-edit">Cancel</button>
              </form>
            </div>`;
        }
        const checked = d.selected ? " checked" : "";
        const vol = Number.isFinite(Number(d.volume)) ? Math.round(Number(d.volume)) : 50;
        const muteLabel = d.mute ? "Unmute" : "Mute";
        const note = String(d.note || "").trim();
        const errText = d.reachable === false ? (d.error || "unreachable") : "";
        const sub = [note, errText].filter(Boolean).join(" · ");
        const subHtml = sub ? `<span class="device-host">${escapeHtml(sub)}</span>` : "";
        const yamahaBtn = d.yamaha
          ? `<button type="button" class="btn tiny" data-action="open-receiver">Receiver Controls</button>`
          : "";
        return `
          <div class="device-row" data-device-id="${d.id}">
            <div class="device-identity">
            ${deviceReorderHtml(index, count, d.name)}
            <label class="device-main">
              <input type="checkbox" data-action="select-device"${checked} />
              <span class="device-meta">
                <strong>${escapeHtml(d.name)}</strong>
                ${subHtml}
              </span>
            </label>
            ${yamahaBtn}
            </div>
            <div class="device-controls">
              <button type="button" class="btn tiny" data-action="mute-device">${muteLabel}</button>
              <button type="button" class="volume-nudge" data-action="volume-nudge" data-delta="-1" aria-label="Quieter">−</button>
              <input type="range" class="volume-slider" data-action="volume-device" min="0" max="100" value="${vol}" step="1" aria-label="Volume for ${escapeHtml(d.name)}" />
              <button type="button" class="volume-nudge" data-action="volume-nudge" data-delta="1" aria-label="Louder">+</button>
              <span class="device-vol">${vol}</span>
              <button type="button" class="btn tiny ghost" data-action="edit-device">Edit</button>
              <button type="button" class="btn tiny ghost" data-action="remove-device">Remove</button>
            </div>
            ${deviceHasTone(d) ? tonePanelHtml(d) : ""}
          </div>`;
      })
      .join("");
  }

  function applyDeviceUpdates(devices) {
    if (!Array.isArray(devices)) return;
    const incoming = Object.fromEntries(devices.map((d) => [d.id, d]));
    playerDevices = playerDevices.map((prev) => {
      const d = incoming[prev.id];
      if (!d) return prev;
      const next = { ...prev, ...d, selected: prev.selected };
      if (volumeDraggingId === prev.id) {
        next.volume = prev.volume;
        next.mute = prev.mute;
      } else if (groupVolumeDragging && prev.selected) {
        next.volume = prev.volume;
      }
      return next;
    });
    if (editingDeviceId) {
      syncGroupVolume();
      return;
    }
    renderDevices();
  }

  function applyRemoteSnapshot(data, song) {
    if (scrubbing) return;
    const duration =
      (data && data.duration_secs) ||
      remoteDurationSecs ||
      (song && song.duration_secs) ||
      0;
    if (Number.isFinite(duration) && duration > 0) {
      remoteDurationSecs = duration;
      scrubber.max = String(duration);
      timeDuration.textContent = formatTime(duration);
    }
    const pos = (data && data.position_secs) || 0;
    scrubber.value = String(pos);
    timeElapsed.textContent = formatTime(pos);
    if (playingId && song && song.id === playingId) {
      maybeRecordPlay(song, pos, duration);
    }
  }

  function updateScrubberFromPlayer() {
    if (currentStation || outputIsRemote() || scrubbing) return;
    const duration = player.duration;
    if (Number.isFinite(duration) && duration > 0) {
      scrubber.max = String(duration);
      timeDuration.textContent = formatTime(duration);
    }
    scrubber.value = String(player.currentTime || 0);
    timeElapsed.textContent = formatTime(player.currentTime || 0);
    const song = resolvePlayingSong();
    if (song) maybeRecordPlay(song, player.currentTime, player.duration);
  }

  function stopBrowserAudio() {
    player.pause();
    player.removeAttribute("src");
    player.load();
  }

  async function stopPlayback({ notifyDevice = true, ungroup = false } = {}) {
    playbackEpoch += 1;
    stopRadioNowPlaying();
    currentStation = null;
    currentYoutube = null;
    suppressQueueAdvance = true;
    stopRemotePoll();
    stopBrowserAudio();
    if (notifyDevice || ungroup) {
      try {
        await api("/api/player/stop", {
          method: "POST",
          body: JSON.stringify({ ungroup }),
        });
      } catch {
        /* device may already be idle */
      }
    }
    playingId = null;
    isPaused = false;
    scrubbing = false;
    remoteDurationSecs = 0;
    remotePlayStartedAt = 0;
    playLogged = false;
    playDurationKnown = false;
    setNowPlayingLabel(queue.length ? `${queue.length} queued` : "");
    $("btn-pause").textContent = "Pause";
    resetScrubber();
    renderQueue();
    playerBar.hidden = queue.length === 0;
    if (libraryTableMode === "tracks") renderRows();
    renderRadio();
    suppressQueueAdvance = false;
    clearNowPlaying();
  }

  function showNowPlaying(song, { paused = false } = {}) {
    renderNowPlayingBox({
      title: song.title || "",
      album: song.album || "",
      year: song.year,
      artist: song.artist || "",
      artHtml: coverHtml(song.album_id, song.cover, "now"),
      library: true,
    });
    playerBar.hidden = false;
    if (playingId !== song.id) {
      playLogged = false;
      playDurationKnown = false;
    }
    playingId = song.id;
    isPaused = paused;
    scrubbing = false;
    resetScrubber();
    if (song.duration_secs) {
      remoteDurationSecs = song.duration_secs;
      scrubber.max = String(song.duration_secs);
      timeDuration.textContent = formatTime(song.duration_secs);
    }
    syncPauseButton();
    syncNowPlayingRating(songRating(song));
    hydrateSongRating(song);
    if (libraryTableMode === "tracks") renderRows();
    renderQueue();
    placePlayerBar();
    saveNowPlaying();
  }

  function queueItem(song) {
    return {
      id: song.id,
      artist: song.artist || "",
      title: song.title || "",
      album: song.album || "",
      year: song.year ?? null,
      album_id: song.album_id || null,
      cover: song.cover || null,
      duration_secs: song.duration_secs ?? null,
      rating: songRating(song),
    };
  }

  function songRating(song) {
    const r = song && song.rating;
    return r === "dislike" || r === "like" || r === "love" ? r : null;
  }

  function isDisliked(song) {
    return songRating(song) === "dislike";
  }

  function skipDislikedEnabled() {
    return localStorage.getItem(SKIP_DISLIKED_KEY) === "1";
  }

  function askWhereToPlayEnabled() {
    return localStorage.getItem(ASK_WHERE_KEY) === "1";
  }

  function filterForPlayback(list) {
    if (!skipDislikedEnabled()) return list;
    return list.filter((s) => !isDisliked(s));
  }

  function filterQueueForPlayback(items, keepId) {
    if (!skipDislikedEnabled()) return items;
    return items.filter((item) => {
      if (item.id === keepId) return true;
      return !isDisliked(songFromQueueItem(item));
    });
  }

  function nextQueueIndex(from) {
    let i = from;
    while (i + 1 < queue.length) {
      i += 1;
      const item = queue[i];
      const song = songFromQueueItem(item);
      if (!skipDislikedEnabled() || !isDisliked(song)) return i;
    }
    return -1;
  }

  function ratingLabel(rating) {
    if (rating === "dislike") return "Dislike";
    if (rating === "like") return "Like";
    if (rating === "love") return "Love";
    return "—";
  }

  function syncNowPlayingRating(rating) {
    if (!nowBoxRating) return;
    const show = Boolean(playingId) && !currentStation && !currentYoutube;
    nowBoxRating.hidden = !show;
    if (!show) return;
    nowBoxRating.querySelectorAll("[data-rating]").forEach((btn) => {
      const value = btn.dataset.rating;
      const on = value ? value === rating : !rating;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function updateSongRatingLocal(songId, rating) {
    const idx = songs.findIndex((s) => s.id === songId);
    if (idx >= 0) songs[idx] = { ...songs[idx], rating: rating || null };
    queue.forEach((item) => {
      if (item.id === songId) item.rating = rating || null;
    });
    saveQueue();
    if (playingId === songId) syncNowPlayingRating(rating);
    if (libraryTableMode === "tracks") renderRows();
  }

  async function setSongRating(songId, rating) {
    const updated = await api(`/api/songs/${encodeURIComponent(songId)}/rating`, {
      method: "PUT",
      body: JSON.stringify({ rating: rating || null }),
    });
    const id = updated.id || songId;
    updateSongRatingLocal(id, updated.rating || null);
    if (id !== songId) updateSongRatingLocal(songId, null);
    return updated;
  }

  function hydrateSongRating(song) {
    if (!song?.id || songRating(song)) return;
    const songId = song.id;
    api(`/api/songs/${encodeURIComponent(songId)}`)
      .then((data) => {
        const rating = data.rating || null;
        if (!rating || playingId !== songId) return;
        updateSongRatingLocal(songId, rating);
      })
      .catch(() => {});
  }

  function songFromQueueItem(item) {
    const fromList = songById(item.id);
    const rating = songRating(fromList) ?? songRating(item);
    if (fromList) {
      if (rating && rating !== songRating(fromList)) return { ...fromList, rating };
      return fromList;
    }
    return {
      id: item.id,
      artist: item.artist,
      title: item.title,
      album: item.album || "",
      year: item.year ?? null,
      album_id: item.album_id || null,
      cover: item.cover || null,
      duration_secs: item.duration_secs ?? null,
      rating: rating || null,
    };
  }

  function resolvePlayingSong() {
    if (!playingId) return null;
    const fromList = songById(playingId);
    if (fromList) return fromList;
    const queued = queue.find((item) => item.id === playingId);
    if (queued) return songFromQueueItem(queued);
    if (queueIndex >= 0 && queue[queueIndex] && queue[queueIndex].id === playingId) {
      return songFromQueueItem(queue[queueIndex]);
    }
    const duration =
      remoteDurationSecs ||
      (Number.isFinite(player.duration) && player.duration > 0 ? player.duration : null);
    return { id: playingId, duration_secs: duration };
  }

  function nowBoxArtSrc() {
    const img = nowBoxArt && nowBoxArt.querySelector("img");
    return img ? img.getAttribute("src") || "" : "";
  }

  function saveNowPlaying() {
    const active = Boolean(playingId || currentStation || currentYoutube) && nowBox && !nowBox.hidden;
    try {
      if (!active) {
        localStorage.setItem(NOW_PLAYING_KEY, JSON.stringify({ active: false }));
        return;
      }
      if (currentYoutube) {
        localStorage.setItem(
          NOW_PLAYING_KEY,
          JSON.stringify({
            active: true,
            kind: "youtube",
            video: {
              id: currentYoutube.id,
              title: currentYoutube.title,
              channel: currentYoutube.channel || "",
              duration_secs: currentYoutube.duration_secs,
              speakerStream: Boolean(currentYoutube.speakerStream),
              streamStart: currentYoutube.streamStart || 0,
              url: currentYoutube.url || "",
            },
          })
        );
        return;
      }
      if (currentStation) {
        localStorage.setItem(
          NOW_PLAYING_KEY,
          JSON.stringify({
            active: true,
            kind: "radio",
            station: {
              id: currentStation.id || currentStation.stationuuid || "",
              name: currentStation.name || "",
              stream_url: currentStation.stream_url || "",
              stationuuid: currentStation.stationuuid || null,
              hls: Boolean(currentStation.hls),
            },
            card: {
              title: nowBoxTitle.textContent || currentStation.name || "",
              album: nowBoxAlbum.textContent || "",
              year: nowBoxYear.textContent || "",
              artist: nowBoxArtist.textContent || "",
              kicker: nowBoxKicker ? nowBoxKicker.textContent : "",
              art: nowBoxArtSrc(),
              lookup: Boolean(radioNowQuery),
            },
          })
        );
        return;
      }
      localStorage.setItem(
        NOW_PLAYING_KEY,
        JSON.stringify({
          active: true,
          kind: "library",
          songId: playingId,
          duration_secs: remoteDurationSecs || null,
        })
      );
    } catch {
      /* storage full; session restore is best-effort */
    }
  }

  function clearNowPlaying() {
    try {
      localStorage.setItem(NOW_PLAYING_KEY, JSON.stringify({ active: false }));
    } catch {
      /* ignore */
    }
  }

  function loadNowPlaying() {
    try {
      const raw = JSON.parse(localStorage.getItem(NOW_PLAYING_KEY) || "null");
      if (!raw || raw.active !== true) return null;
      return raw;
    } catch {
      return null;
    }
  }

  function applyServerQueueState(data) {
    const items = data && Array.isArray(data.items) ? data.items : [];
    queue = items.filter((item) => item && item.id);
    const index = Number(data && data.index);
    queueIndex = Number.isInteger(index) && index >= 0 && index < queue.length ? index : queue.length ? 0 : -1;
    queueRevision = Number(data && data.revision);
    if (!Number.isFinite(queueRevision) || queueRevision < 0) queueRevision = 0;
    try {
      localStorage.setItem(QUEUE_STORAGE_KEY, JSON.stringify({ items: queue, index: queueIndex }));
    } catch {
      /* storage full; the queue still works for this page view */
    }
  }

  function loadQueue() {
    try {
      const raw = JSON.parse(localStorage.getItem(QUEUE_STORAGE_KEY) || "null");
      applyServerQueueState(raw || { items: [], index: -1, revision: 0 });
    } catch {
      queue = [];
      queueIndex = -1;
      queueRevision = 0;
    }
  }

  async function loadQueueFromServer() {
    let localBackup = null;
    try {
      localBackup = JSON.parse(localStorage.getItem(QUEUE_STORAGE_KEY) || "null");
    } catch {
      localBackup = null;
    }
    try {
      const data = await api("/api/player/library-queue");
      const serverEmpty = !(data.items && data.items.length);
      const localItems =
        localBackup && Array.isArray(localBackup.items)
          ? localBackup.items.filter((item) => item && item.id)
          : [];
      if (serverEmpty && localItems.length) {
        const index = Number(localBackup && localBackup.index);
        applyServerQueueState({
          items: localItems,
          index: Number.isInteger(index) ? index : -1,
          revision: data.revision,
        });
        await syncQueueToServer();
        return;
      }
      applyServerQueueState(data);
    } catch {
      loadQueue();
      if (queue.length) {
        ensureQueueSynced();
      }
    }
  }

  async function ensureQueueSynced() {
    if (queueSyncInFlight) {
      queueNeedsSync = true;
      return;
    }
    queueSyncInFlight = true;
    try {
      do {
        queueNeedsSync = false;
        await syncQueueToServer();
      } while (queueNeedsSync);
    } catch {
      /* offline or server unavailable */
    } finally {
      queueSyncInFlight = false;
    }
  }

  function flushQueueKeepalive() {
    try {
      fetch("/api/player/library-queue", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: queue, index: queueIndex, revision: queueRevision }),
        keepalive: true,
      });
    } catch {
      /* tab closing */
    }
  }

  function saveQueue() {
    try {
      localStorage.setItem(QUEUE_STORAGE_KEY, JSON.stringify({ items: queue, index: queueIndex }));
    } catch {
      /* storage full; the queue still works for this page view */
    }
    ensureQueueSynced();
  }

  async function syncQueueToServer() {
    const res = await fetch("/api/player/library-queue", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: queue, index: queueIndex, revision: queueRevision }),
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      return;
    }
    if (res.ok && data) {
      queueRevision = data.revision;
      return;
    }
    if (res.status === 409 && data && data.detail && typeof data.detail === "object") {
      const d = data.detail;
      applyServerQueueState({
        items: d.items,
        index: d.index,
        revision: d.revision,
      });
      renderQueue();
    }
  }

  function applyQueueCollapsed() {
    queuePanel.classList.toggle("is-collapsed", queueCollapsed);
    queueToggle.setAttribute("aria-expanded", queueCollapsed ? "false" : "true");
    queueToggle.title = queueCollapsed ? "Show queue" : "Hide queue";
  }

  function setQueueCollapsed(on) {
    queueCollapsed = on;
    localStorage.setItem(QUEUE_COLLAPSED_KEY, on ? "1" : "0");
    applyQueueCollapsed();
  }

  function renderQueue() {
    if (!queue.length) {
      queuePanel.hidden = true;
      queueList.replaceChildren();
      queueToggle.textContent = "Queue";
      return;
    }
    queuePanel.hidden = false;
    queueToggle.textContent = `${queue.length} in queue`;
    applyQueueCollapsed();
    queueList.innerHTML = queue
      .map((item, i) => {
        const current = i === queueIndex ? " is-current" : "";
        return `
          <li class="queue-item${current}" data-queue-index="${i}">
            <button type="button" class="queue-play" data-action="play-queue">${escapeHtml(item.artist)} — ${escapeHtml(item.title)}</button>
            <button type="button" class="btn tiny" data-action="remove-queue" title="Remove from queue">×</button>
          </li>`;
      })
      .join("");
  }

  function remainingQueueItems() {
    if (!queue.length) {
      if (!playingId) return [];
      const song = songById(playingId);
      return [song ? queueItem(song) : queueItem({ id: playingId })];
    }
    const from = queueIndex >= 0 ? queueIndex : 0;
    return queue.slice(from).map((item) => queueItem(item));
  }

  function remainingQueueIds() {
    return remainingQueueItems().map((item) => item.id);
  }

  function remainingIdsMatch(serverIds) {
    if (!Array.isArray(serverIds) || !serverIds.length) return false;
    const local = remainingQueueIds();
    return local.length === serverIds.length && local.every((id, i) => id === serverIds[i]);
  }

  function syncHouseQueue() {
    if (!outputIsRemote() || !playingId) return;
    const items = filterQueueForPlayback(remainingQueueItems(), playingId);
    api("/api/player/queue", {
      method: "POST",
      body: JSON.stringify({ song_ids: items.map((item) => item.id), items }),
    }).catch(() => {});
  }

  function applyPlaybackSong(songId) {
    if (!songId) return false;
    const idx = queue.findIndex((item) => item.id === songId);
    if (idx < 0) return false;
    const changed = idx !== queueIndex || playingId !== songId;
    queueIndex = idx;
    queueActivated = true;
    if (changed) saveQueue();
    showNowPlaying(songFromQueueItem(queue[idx]));
    return true;
  }

  function serverRemainingItems(songId, remainingIds, queueItems) {
    const fromItems = Array.isArray(queueItems)
      ? queueItems.filter((item) => item && item.id).map((item) => queueItem(item))
      : [];
    if (fromItems.length) {
      if (songId && fromItems[0].id !== songId) {
        const idx = fromItems.findIndex((item) => item.id === songId);
        return idx >= 0
          ? fromItems.slice(idx)
          : [queueItem({ id: songId }), ...fromItems.filter((item) => item.id !== songId)];
      }
      return fromItems;
    }
    const raw = Array.isArray(remainingIds) ? remainingIds.filter(Boolean) : [];
    const ids = raw.length
      ? raw[0] === songId || !songId
        ? raw
        : [songId, ...raw.filter((id) => id !== songId)]
      : songId
        ? [songId]
        : [];
    return ids.map((id) => {
      const existing = queue.find((item) => item.id === id);
      if (existing) return queueItem(existing);
      const fromLib = songById(id);
      return fromLib ? queueItem(fromLib) : queueItem({ id, title: id });
    });
  }

  async function hydrateQueueItems(items) {
    for (const item of items) {
      if (item.title || item.artist) continue;
      const fromLib = songById(item.id);
      if (fromLib) {
        Object.assign(item, queueItem(fromLib));
        continue;
      }
      try {
        const song = await api(`/api/songs/${encodeURIComponent(item.id)}`);
        Object.assign(item, queueItem(song));
      } catch {
        /* leave placeholder */
      }
    }
  }

  async function adoptHouseQueue(songId, remainingIds, queueItems) {
    const serverItems = serverRemainingItems(songId, remainingIds, queueItems);
    const serverIds = serverItems.map((item) => item.id);
    if (songId && queue.length) {
      const idx = queue.findIndex((item) => item.id === songId);
      if (idx >= 0) {
        await hydrateQueueItems(queue);
        if (idx !== queueIndex) {
          queueIndex = idx;
          saveQueue();
        }
        renderQueue();
        return applyPlaybackSong(songId);
      }
    }
    if (songId && remainingIdsMatch(serverIds) && applyPlaybackSong(songId)) return true;
    if (!serverItems.length) return applyPlaybackSong(songId);
    await hydrateQueueItems(serverItems);
    queue = serverItems;
    queueIndex = 0;
    queueActivated = true;
    saveQueue();
    renderQueue();
    return applyPlaybackSong(songId) || Boolean(serverItems[0] && (showNowPlaying(songFromQueueItem(serverItems[0])), true));
  }

  async function applyOutputQuietly(value) {
    outputSelect.value = value === "up2stream" ? "up2stream" : "browser";
    localStorage.setItem(OUTPUT_STORAGE_KEY, outputSelect.value);
    lastOutput = outputSelect.value;
    syncOutputUi();
    if (outputIsRemote()) await loadPlayerConfig();
  }

  async function selectHouseOutputQuietly() {
    if (outputIsRemote()) return;
    await applyOutputQuietly("up2stream");
  }

  function outputIsChosen() {
    const saved = localStorage.getItem(OUTPUT_STORAGE_KEY);
    return saved === "browser" || saved === "up2stream";
  }

  const playWhereDialog = $("play-where-dialog");
  const playWhereForm = $("play-where-form");
  const playWhereRooms = $("play-where-rooms");
  const playWhereNote = $("play-where-note");
  const playWhereError = $("play-where-error");
  const playWhereHouseChoice = $("play-where-house-choice");
  const playWhereConfirm = $("play-where-confirm");
  let playWhereResolver = null;

  function playWhereDest() {
    const picked = playWhereForm && playWhereForm.querySelector('input[name="play-where"]:checked');
    return picked ? picked.value : "browser";
  }

  function showPlayWhereError(message) {
    if (!playWhereError) return;
    playWhereError.hidden = !message;
    playWhereError.textContent = message || "";
    playWhereError.classList.toggle("is-error", Boolean(message));
  }

  function renderPlayWhereRooms() {
    if (!playWhereRooms) return;
    if (!playerDevices.length) {
      playWhereRooms.innerHTML = `<p class="device-host">Add a house location from Send to.</p>`;
      return;
    }
    playWhereRooms.innerHTML = playerDevices
      .map(
        (d) => `
          <label class="play-where-room">
            <input type="checkbox" data-room-id="${d.id}"${d.selected ? " checked" : ""} />
            <span>${escapeHtml(d.name)}</span>
          </label>`
      )
      .join("");
  }

  function syncPlayWhereUi() {
    const house = playWhereDest() === "up2stream";
    if (playWhereRooms) playWhereRooms.hidden = !house;
    showPlayWhereError("");
  }

  function closePlayWhere(result) {
    const resolve = playWhereResolver;
    playWhereResolver = null;
    if (playWhereDialog && playWhereDialog.open) playWhereDialog.close();
    if (resolve) resolve(result);
  }

  async function confirmPlayWhere() {
    const dest = playWhereDest();
    if (dest === "up2stream") {
      const houseRadio = playWhereForm && playWhereForm.querySelector('input[name="play-where"][value="up2stream"]');
      if (houseRadio && houseRadio.disabled) {
        showPlayWhereError(playWhereNote && playWhereNote.textContent ? playWhereNote.textContent : "This can only play on this device");
        return false;
      }
      if (!playerDevices.length) {
        showPlayWhereError("Add a house location");
        return false;
      }
      const ids = [...playWhereRooms.querySelectorAll("[data-room-id]:checked")].map((el) => el.dataset.roomId);
      if (!ids.length) {
        showPlayWhereError("Select at least one house location");
        return false;
      }
      playerDevices.forEach((d) => {
        d.selected = ids.includes(d.id);
      });
      await persistSelection();
      renderDevices();
    }
    await applyOutputQuietly(dest);
    return true;
  }

  function showPlayWhereDialog({ houseDisabled = false, houseReason = "" } = {}) {
    if (!playWhereDialog || !playWhereForm) return Promise.resolve(false);
    if (playWhereResolver) {
      return new Promise((resolve) => {
        const previous = playWhereResolver;
        playWhereResolver = (result) => {
          previous(result);
          resolve(result);
        };
      });
    }
    return new Promise((resolve) => {
      playWhereResolver = resolve;
      const browserRadio = playWhereForm.querySelector('input[name="play-where"][value="browser"]');
      const houseRadio = playWhereForm.querySelector('input[name="play-where"][value="up2stream"]');
      const preferHouse = outputSelect && outputSelect.value === "up2stream" && !houseDisabled;
      if (browserRadio) browserRadio.checked = !preferHouse;
      if (houseRadio) {
        houseRadio.disabled = Boolean(houseDisabled);
        houseRadio.checked = Boolean(preferHouse);
      }
      if (playWhereHouseChoice) {
        playWhereHouseChoice.classList.toggle("is-disabled", Boolean(houseDisabled));
        playWhereHouseChoice.setAttribute("aria-disabled", houseDisabled ? "true" : "false");
      }
      if (playWhereNote) {
        playWhereNote.hidden = !houseDisabled;
        playWhereNote.textContent = houseDisabled ? houseReason || "This can only play on this device" : "";
        playWhereNote.classList.remove("is-error");
      }
      renderPlayWhereRooms();
      syncPlayWhereUi();
      if (playWhereConfirm) playWhereConfirm.disabled = false;
      playWhereDialog.showModal();
    });
  }

  async function ensureOutputChosen(opts = {}) {
    if (!askWhereToPlayEnabled() && outputIsChosen()) return true;
    try {
      await loadPlayerConfig();
    } catch {
      /* rooms can still be chosen from whatever is cached */
    }
    return showPlayWhereDialog(opts);
  }

  if (playWhereForm) {
    playWhereForm.addEventListener("change", (e) => {
      if (e.target && e.target.name === "play-where") syncPlayWhereUi();
      else showPlayWhereError("");
    });
    playWhereForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (playWhereConfirm) playWhereConfirm.disabled = true;
      try {
        if (await confirmPlayWhere()) closePlayWhere(true);
      } catch (err) {
        showPlayWhereError(err.message);
      } finally {
        if (playWhereConfirm) playWhereConfirm.disabled = false;
      }
    });
  }
  if ($("play-where-cancel")) {
    $("play-where-cancel").addEventListener("click", () => closePlayWhere(false));
  }
  if (playWhereDialog) {
    playWhereDialog.addEventListener("close", () => {
      if (playWhereResolver) closePlayWhere(false);
    });
    playWhereDialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      closePlayWhere(false);
    });
  }

  function enqueue(song) {
    queue.push(queueItem(song));
    if (queueIndex < 0) queueIndex = 0;
    saveQueue();
    renderQueue();
    if (!playingId) setNowPlayingLabel(`${queue.length} queued`);
    playerBar.hidden = false;
    syncHouseQueue();
  }

  function placeInQueue(song) {
    if (!queue.length) {
      queue = [queueItem(song)];
      queueIndex = 0;
      return;
    }
    const from = queueIndex >= 0 ? queueIndex : 0;
    let spot = queue.findIndex((item, i) => item.id === song.id && i >= from);
    if (spot < 0) spot = queue.findIndex((item) => item.id === song.id);
    if (spot >= 0) {
      queueIndex = spot;
      return;
    }
    const at = queueIndex >= 0 && queueIndex <= queue.length ? queueIndex : 0;
    queue.splice(at, 0, queueItem(song));
    queueIndex = at;
  }

  async function playSong(song) {
    const epoch = playbackEpoch;
    playLogged = false;
    playDurationKnown = false;
    stopRadioNowPlaying();
    currentStation = null;
    currentYoutube = null;
    renderRadio();
    suppressQueueAdvance = true;
    queueActivated = true;
    try {
      if (outputIsRemote()) {
        await playOnDevice(song);
      } else {
        stopRemotePoll();
        player.src = `/api/media/${song.id}`;
        showNowPlaying(song);
        await player.play();
      }
    } finally {
      if (epoch === playbackEpoch) suppressQueueAdvance = false;
    }
  }

  function playDurationSecs(song, ...candidates) {
    const vals = [song?.duration_secs, remoteDurationSecs, ...candidates];
    for (const v of vals) {
      const n = Number(v);
      if (Number.isFinite(n) && n > 0) return n;
    }
    return 0;
  }

  function maybeRecordPlay(song, positionSecs, durationHint) {
    if (!song?.id || playLogged) return;
    const pos = Number(positionSecs);
    if (!Number.isFinite(pos) || pos < 0) return;
    const duration = playDurationSecs(song, durationHint);
    if (duration > 0) {
      playDurationKnown = true;
      if (pos >= duration * PLAY_LOG_THRESHOLD) {
        playLogged = true;
        notePlay(song);
      }
    }
  }

  function recordPlayOnEndedFallback(song) {
    if (!song?.id || playLogged || playDurationKnown) return;
    playLogged = true;
    notePlay(song);
  }

  function notePlay(song) {
    if (!song?.id) return;
    api("/api/plays", {
      method: "POST",
      body: JSON.stringify({ song_id: song.id }),
    }).catch(() => {});
  }

  async function beginSong(song) {
    if (!(await ensureOutputChosen())) return;
    placeInQueue(song);
    saveQueue();
    renderQueue();
    await playSong(song);
  }

  async function advanceQueue() {
    if (queueAdvancing || suppressQueueAdvance) return;
    const startHere = !playingId && !queueActivated && queueIndex >= 0 && queueIndex < queue.length;
    if (!startHere) {
      const next = nextQueueIndex(queueIndex);
      if (next < 0) {
        if (playingId) {
          await stopPlayback();
          setStatus("Playback finished");
        } else {
          setStatus("End of queue");
        }
        return;
      }
      queueIndex = next;
    } else if (skipDislikedEnabled()) {
      while (
        queueIndex >= 0 &&
        queueIndex < queue.length &&
        isDisliked(songFromQueueItem(queue[queueIndex]))
      ) {
        queueIndex = nextQueueIndex(queueIndex);
      }
      if (queueIndex < 0 || queueIndex >= queue.length) {
        setStatus("End of queue");
        return;
      }
    }
    saveQueue();
    queueAdvancing = true;
    try {
      await playSong(songFromQueueItem(queue[queueIndex]));
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      queueAdvancing = false;
    }
  }

  async function playListed(shuffle, source = songs) {
    if (!source.length) {
      setStatus("No songs to play");
      return;
    }
    if (!(await ensureOutputChosen())) return;
    const items = filterForPlayback(source).map(queueItem);
    if (!items.length) {
      setStatus(skipDislikedEnabled() ? "No playable songs (disliked tracks are skipped)" : "No songs to play");
      return;
    }
    if (shuffle) {
      for (let i = items.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        const swap = items[i];
        items[i] = items[j];
        items[j] = swap;
      }
    }
    queue = items;
    queueIndex = 0;
    saveQueue();
    renderQueue();
    try {
      await playSong(songFromQueueItem(queue[0]));
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function playCollection(params, shuffle) {
    setStatus("Loading…");
    if (skipDislikedEnabled()) params.set("exclude_disliked", "1");
    const data = await api(`/api/songs?${params.toString()}`);
    const list = data.songs || [];
    await playListed(shuffle, list);
    if (list.length) {
      const label = shuffle ? "Shuffled" : "Playing";
      setStatus(`${label} ${list.length} song${list.length === 1 ? "" : "s"}`);
    }
  }

  async function removeQueued(index) {
    if (index < 0 || index >= queue.length) return;
    const wasCurrent = index === queueIndex;
    const wasPlaying = wasCurrent && Boolean(playingId);
    queue.splice(index, 1);
    if (!queue.length) {
      queueIndex = -1;
      saveQueue();
      if (wasPlaying) await stopPlayback();
      else {
        renderQueue();
        playerBar.hidden = true;
        setNowPlayingLabel("");
      }
      return;
    }
    if (index < queueIndex) queueIndex -= 1;
    else if (wasCurrent && queueIndex >= queue.length) queueIndex = queue.length - 1;
    saveQueue();
    if (wasPlaying) {
      await playSong(songFromQueueItem(queue[queueIndex]));
      return;
    }
    renderQueue();
    syncHouseQueue();
  }

  async function playOnDevice(song) {
    stopRemotePoll();
    stopBrowserAudio();
    if (!selectedDeviceNames().length) {
      throw new Error("Select at least one UP2STREAM device");
    }
    if (selectedDeviceNames().length > 1) {
      up2Hint.classList.remove("is-error");
      up2Hint.textContent = "Joining speakers…";
    }
    const remaining = filterQueueForPlayback(remainingQueueItems(), song.id);
    const queueItems =
      remaining[0] && remaining[0].id === song.id
        ? remaining
        : [queueItem(song), ...remaining.filter((item) => item.id !== song.id)];
    await api("/api/player/play", {
      method: "POST",
      body: JSON.stringify({
        song_id: song.id,
        media_base_url: window.location.origin,
        queue: queueItems,
      }),
    });
    ignoreRemoteStopUntil = Date.now() + 4000;
    markHouseTrackLoadStart();
    up2Hint.classList.remove("is-error");
    up2Hint.textContent = "Waiting for speaker to fetch the track…";
    showNowPlaying(song);
    startRemotePoll();
  }

  async function completeBrowserHandoffSeek() {
    if (!handoffSeekPending || handoffSeekApplying) return false;
    handoffSeekApplying = true;
    const pending = handoffSeekPending;
    handoffSeekPending = null;
    try {
      const pos = Number(pending.positionSecs);
      if (Number.isFinite(pos) && pos > 1) {
        await api("/api/player/seek", {
          method: "POST",
          body: JSON.stringify({ seconds: pos }),
        });
        ignoreRemoteStopUntil = Date.now() + 2000;
      }
      if (pending.wasPaused) {
        await api("/api/player/pause", { method: "POST", body: "{}" });
        isPaused = true;
        syncPauseButton();
        updateRowPlayButtons();
        return true;
      }
      return false;
    } catch (err) {
      setStatus(err.message, true);
      return false;
    } finally {
      handoffSeekApplying = false;
    }
  }

  async function handoffBrowserToHouse() {
    const song = resolvePlayingSong();
    if (!song?.id) throw new Error("No track to send to house speakers");
    const positionSecs = player.currentTime || 0;
    const wasPaused = playbackPaused();
    stopRemotePoll();
    stopBrowserAudio();
    handoffSeekPending = { positionSecs, wasPaused };
    if (wasPaused) isPaused = true;
    await playOnDevice(song);
  }

  async function completeHandoffBrowserResume() {
    if (!handoffBrowserPending) return;
    const pending = handoffBrowserPending;
    handoffBrowserPending = null;
    const pos = Number(pending.positionSecs);
    if (Number.isFinite(pos) && pos > 1) {
      try {
        player.currentTime = pos;
      } catch {
        /* seek may fail before range is ready */
      }
    }
    if (pending.wasPaused) {
      isPaused = true;
      player.pause();
    } else {
      await player.play();
      isPaused = false;
    }
    syncPauseButton();
    updateRowPlayButtons();
    updateScrubberFromPlayer();
  }

  async function handoffHouseToBrowser() {
    const song = resolvePlayingSong();
    if (!song?.id || !playingId) throw new Error("No track to move to this browser");
    stopRemotePoll();
    let positionSecs = 0;
    let remotePaused = false;
    try {
      const data = await api("/api/player/playback");
      const pos = Number(data.position_secs);
      if (Number.isFinite(pos) && pos >= 0) positionSecs = pos;
      remotePaused = String(data.status || "").toLowerCase() === "pause";
    } catch {
      const fallback = Number(scrubber.value);
      if (Number.isFinite(fallback) && fallback >= 0) positionSecs = fallback;
    }
    // isPaused / remote status only — not player.paused (browser audio was idle on house output)
    const wasPaused = isPaused || remotePaused;
    await api("/api/player/stop", {
      method: "POST",
      body: JSON.stringify({ ungroup: true }),
    });
    handoffBrowserPending = { positionSecs, wasPaused };
    isPaused = wasPaused;
    suppressQueueAdvance = true;
    try {
      player.src = `/api/media/${song.id}`;
      showNowPlaying(song, { paused: wasPaused });
      if (player.readyState >= 1) {
        await completeHandoffBrowserResume();
      }
    } finally {
      suppressQueueAdvance = false;
    }
  }

  function stuckFetchMessage() {
    const origin = window.location.origin;
    const host = playerDevices.find((d) => d.id === playerGroupHostId);
    const name = host ? host.name : "the UP2STREAM";
    return (
      `UP2STREAM accepted Play but cannot fetch ${origin}. ` +
      `Allow ${name} to reach this host on port 8765.`
    );
  }

  function markHouseTrackLoadStart() {
    remotePlayStartedAt = Date.now();
    remoteStuckPollCount = 0;
  }

  function clearRemotePlaybackStatusIfRecovered(status, fetched) {
    const statusNorm = String(status || "stop").toLowerCase();
    const healthy = fetched || statusNorm === "play" || statusNorm === "load";
    if (!healthy || !lastRemoteStatusError) return;
    if (statusEl.textContent === lastRemoteStatusError) {
      setStatus("");
    }
    lastRemoteStatusError = "";
  }

  async function pollRemotePlayback() {
    if (!outputIsRemote() || (!playingId && !currentYoutube)) return;
    try {
      const data = await api("/api/player/playback");
      if (data.reachable === false) {
        up2Hint.classList.add("is-error");
        up2Hint.textContent = data.error || "Device not reachable";
        return;
      }
      const song = playingId
        ? resolvePlayingSong()
        : currentYoutube
          ? { duration_secs: currentYoutube.duration_secs }
          : null;
      const snapshot = currentYoutube && currentYoutube.speakerStream
        ? {
            ...data,
            position_secs: (Number(currentYoutube.streamStart) || 0) + (Number(data.position_secs) || 0),
            duration_secs: currentYoutube.duration_secs || null,
          }
        : data;
      applyRemoteSnapshot(snapshot, song);
      if (data.devices) applyDeviceUpdates(data.devices);
      if (playingId && data.song_id && data.song_id !== playingId) {
        markHouseTrackLoadStart();
        ignoreRemoteStopUntil = Date.now() + 4000;
        const prevSong = resolvePlayingSong();
        if (prevSong) recordPlayOnEndedFallback(prevSong);
        const hopItem = queue.find((item) => item.id === data.song_id);
        if (skipDislikedEnabled() && hopItem && isDisliked(songFromQueueItem(hopItem))) {
          advanceQueue().catch((err) => setStatus(err.message, true));
          return;
        }
        if (!applyPlaybackSong(data.song_id) && !adoptingHouseQueue) {
          adoptingHouseQueue = true;
          adoptHouseQueue(
            data.song_id,
            Array.isArray(data.queue) ? data.queue : [],
            data.queue_items
          ).finally(() => {
            adoptingHouseQueue = false;
          });
        }
      }
      const status = data.status || "stop";
      const statusNorm = String(status).toLowerCase();
      const fetched = Boolean(data.media_fetched);
      if (fetched && handoffSeekPending) {
        const leavePaused = await completeBrowserHandoffSeek();
        if (leavePaused) return;
      }
      clearRemotePlaybackStatusIfRecovered(status, fetched);
      const fetchWait = currentYoutube && currentYoutube.speakerStream ? 20000 : REMOTE_FETCH_WAIT_MS;
      const waited =
        remotePlayStartedAt > 0 && Date.now() - remotePlayStartedAt >= fetchWait;
      const stuckCandidate =
        !fetched &&
        statusNorm !== "play" &&
        statusNorm !== "pause" &&
        waited &&
        (statusNorm === "load" || statusNorm === "none" || statusNorm === "stop");
      if (stuckCandidate) {
        remoteStuckPollCount += 1;
      } else {
        remoteStuckPollCount = 0;
      }
      const stuckLoad = stuckCandidate && remoteStuckPollCount >= 2;

      if (stuckLoad) {
        const msg = stuckFetchMessage();
        up2Hint.classList.add("is-error");
        up2Hint.textContent = msg;
        lastRemoteStatusError = msg;
        setStatus(msg, true);
        syncPauseButton();
        updateRowPlayButtons();
        return;
      }

      if (stuckCandidate && remoteStuckPollCount === 1) {
        up2Hint.classList.remove("is-error");
        up2Hint.textContent = "Waiting for speaker to fetch the track…";
      }

      up2Hint.classList.remove("is-error");
      const names = selectedDeviceNames().join(", ") || "House Location(s)";
      const hostName = (data && data.group_host_name) || names;
      if (stuckCandidate && remoteStuckPollCount === 1) {
        /* hint set above; keep waiting message through track transition */
      } else if (data && data.grouped && data.group_ready === false && (data.group_missing || []).length) {
        up2Hint.classList.add("is-error");
        up2Hint.textContent = `${data.group_missing.join(", ")} did not join ${hostName}. Allow those speakers to reach each other.`;
      } else {
        up2Hint.textContent = fetched
          ? data && data.grouped
            ? `Synced to ${hostName}`
            : `Playing on ${names}`
          : "Waiting for speaker to fetch the track…";
      }

      if (status === "pause") {
        isPaused = true;
        syncPauseButton();
        updateRowPlayButtons();
      } else if (status === "play" || status === "load") {
        isPaused = false;
        syncPauseButton();
        updateRowPlayButtons();
      } else if (status === "stop" && fetched && Date.now() > ignoreRemoteStopUntil) {
        if (currentYoutube && currentYoutube.speakerStream) {
          const end = Number(currentYoutube.duration_secs) || 0;
          const pos = (Number(currentYoutube.streamStart) || 0) + (Number(data.position_secs) || 0);
          if (!(end > 0 && pos >= end - 20)) return;
        }
        if (suppressQueueAdvance || queueAdvancing) return;
        if (currentYoutube) {
          stopRemotePoll();
          await stopPlayback({ notifyDevice: false });
          setStatus("Playback finished");
          return;
        }
        if (data.song_id && data.song_id !== playingId) {
          const prevSong = resolvePlayingSong();
          if (prevSong) recordPlayOnEndedFallback(prevSong);
          const nextItem = queue.find((item) => item.id === data.song_id);
          if (
            skipDislikedEnabled() &&
            nextItem &&
            isDisliked(songFromQueueItem(nextItem))
          ) {
            advanceQueue().catch((err) => setStatus(err.message, true));
            return;
          }
          if (!applyPlaybackSong(data.song_id) && !adoptingHouseQueue) {
            adoptingHouseQueue = true;
            adoptHouseQueue(
              data.song_id,
              Array.isArray(data.queue) ? data.queue : [],
              data.queue_items
            ).finally(() => {
              adoptingHouseQueue = false;
            });
          }
          ignoreRemoteStopUntil = Date.now() + 4000;
          markHouseTrackLoadStart();
          return;
        }
        if (data.song_id) {
          const song = resolvePlayingSong();
          if (song) recordPlayOnEndedFallback(song);
          return;
        }
        if (playingId) {
          const song = resolvePlayingSong();
          if (song) recordPlayOnEndedFallback(song);
        }
        stopRemotePoll();
        await stopPlayback({ notifyDevice: false });
        setStatus("Playback finished");
      }
    } catch (err) {
      up2Hint.classList.add("is-error");
      up2Hint.textContent = err.message;
    }
  }

  function startRemotePoll() {
    stopRemotePoll();
    remotePollTimer = setInterval(pollRemotePlayback, 1000);
    pollRemotePlayback();
  }

  function syncPauseButton() {
    const btn = $("btn-pause");
    if (!btn) return;
    btn.textContent = playbackPaused() ? "Resume" : "Pause";
  }

  function updateRowPlayButtons() {
    bodyEl.querySelectorAll("tr[data-id]").forEach((row) => {
      const btn = row.querySelector('[data-action="play"], [data-action="pause"]');
      if (!btn) return;
      if (row.dataset.id === playingId) {
        btn.textContent = playbackPaused() ? "Play" : "Pause";
        btn.dataset.action = playbackPaused() ? "play" : "pause";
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

  function playCountLabel(n) {
    return `${n} ${n === 1 ? "play" : "plays"}`;
  }

  let statsRankTab = "tracks";

  function formatPlayedAt(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  function trackRankLabel(row) {
    const artist = row.artist
      ? `<span class="play-rank-artist">${escapeHtml(row.artist)}</span>`
      : "";
    return `<span class="play-rank-title">${escapeHtml(row.title || "Untitled")}</span>${artist}`;
  }

  function renderRankList(rows, labelFor) {
    if (!rows.length) return `<p class="dialog-song">None yet.</p>`;
    return `<ol class="play-rank-list">${rows
      .map(
        (row, i) =>
          `<li><span class="play-rank-n">${i + 1}</span><span class="play-rank-label">${labelFor(row)}</span><span class="play-rank-count">${escapeHtml(playCountLabel(row.plays || 0))}</span></li>`
      )
      .join("")}</ol>`;
  }

  function renderRecentList(rows) {
    if (!rows.length) return `<p class="dialog-song">None yet.</p>`;
    return `<ol class="play-rank-list">${rows
      .map(
        (row, i) =>
          `<li><span class="play-rank-n">${i + 1}</span><span class="play-rank-label">${trackRankLabel(row)}</span><span class="play-rank-time">${escapeHtml(formatPlayedAt(row.played_at))}</span></li>`
      )
      .join("")}</ol>`;
  }

  function setStatsRankTab(tab) {
    statsRankTab = tab;
    statsEl.querySelectorAll("[data-stats-tab]").forEach((btn) => {
      const on = btn.dataset.statsTab === tab;
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
    statsEl.querySelectorAll("[data-stats-panel]").forEach((panel) => {
      panel.hidden = panel.dataset.statsPanel !== tab;
    });
  }

  function renderStats(payload) {
    const items = [
      ["Artists", payload.artists ?? 0],
      ["Albums", payload.albums ?? 0],
      ["Tracks", payload.tracks ?? 0],
      ["Verified", payload.verified ?? 0],
    ];
    const chips = items
      .map(
        ([label, value]) =>
          `<div class="stat"><strong>${value}</strong><span>${label}</span></div>`
      )
      .join("");
    const tracks = payload.top_tracks || [];
    const artists = payload.top_artists || [];
    const recent = payload.recent_plays || [];
    const tabs = [
      { id: "tracks", label: "Tracks" },
      { id: "artists", label: "Artists" },
      { id: "recent", label: "Recently" },
    ];
    const noPlays = !tracks.length && !artists.length && !recent.length;
    const tabBtns = tabs
      .map(
        ({ id, label }) =>
          `<button type="button" class="source-tab" role="tab" data-stats-tab="${id}" aria-selected="false" aria-controls="stats-panel-${id}" tabindex="-1">${escapeHtml(label)}</button>`
      )
      .join("");
    const panels = noPlays
      ? `<p class="dialog-song">Plays are counted from now on. Nothing has been played yet.</p>`
      : `<div id="stats-panel-tracks" class="play-rank-panel" role="tabpanel" data-stats-panel="tracks" hidden>${renderRankList(tracks, (row) => trackRankLabel(row))}</div><div id="stats-panel-artists" class="play-rank-panel" role="tabpanel" data-stats-panel="artists" hidden>${renderRankList(artists, (row) => escapeHtml(row.name || "Unknown"))}</div><div id="stats-panel-recent" class="play-rank-panel" role="tabpanel" data-stats-panel="recent" hidden>${renderRecentList(recent)}</div>`;
    const ranks = noPlays
      ? panels
      : `<div class="stats-rank-tabs"><div class="source-tabs" role="tablist" aria-label="Play rankings">${tabBtns}</div></div><div class="play-ranks">${panels}</div>`;
    statsEl.innerHTML = `<div class="hero-stats">${chips}</div>${ranks}`;
    if (!noPlays) {
      if (!tabs.some((t) => t.id === statsRankTab)) statsRankTab = "tracks";
      if (statsRankTab === "tracks" && !tracks.length) {
        statsRankTab = artists.length ? "artists" : "recent";
      }
      setStatsRankTab(statsRankTab);
    }
  }

  async function loadLibraryStats() {
    statsEl.innerHTML = `<p class="dialog-song">Loading…</p>`;
    try {
      renderStats(await api("/api/library/stats"));
    } catch (err) {
      statsEl.innerHTML = `<p class="dialog-song">${escapeHtml(err.message)}</p>`;
    }
  }

  statsEl.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-stats-tab]");
    if (!btn) return;
    setStatsRankTab(btn.dataset.statsTab);
  });

  const DB_PAGE = 50;
  let dbTables = [];
  let dbName = "";
  let dbOffset = 0;
  let dbQuery = "";
  let dbRequest = 0;
  let dbSearchTimer = null;

  function renderDbTables() {
    const el = $("db-tables");
    if (!dbTables.length) {
      el.innerHTML = `<p class="dialog-song">No tables.</p>`;
      return;
    }
    el.innerHTML = dbTables
      .map((table) => {
        const on = table.name === dbName;
        return `<button type="button" class="btn tiny db-table${on ? " is-active" : ""}" data-table="${escapeHtml(table.name)}" aria-pressed="${on ? "true" : "false"}">${escapeHtml(table.name)} <span class="db-count">${table.rows}</span></button>`;
      })
      .join("");
  }

  function dbCellText(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  }

  function renderDbPage(page) {
    const total = page.total || 0;
    const offset = page.offset || 0;
    const columns = page.columns || [];
    const rows = page.rows || [];
    const start = total ? offset + 1 : 0;
    const end = offset + rows.length;
    const filtered = Boolean(page.q);
    const suffix = filtered ? (total === 1 ? " match" : " matches") : "";
    $("db-page").textContent = total
      ? `${start}–${end} of ${total}${suffix}`
      : filtered
        ? "No matches"
        : "No rows";
    $("db-prev").disabled = offset <= 0;
    $("db-next").disabled = offset + rows.length >= total;
    const grid = $("db-grid");
    if (!columns.length) {
      grid.innerHTML = `<p class="dialog-song">No columns.</p>`;
      return;
    }
    const head = columns.map((col) => `<th>${escapeHtml(col)}</th>`).join("");
    const body = rows.length
      ? rows
          .map(
            (row) =>
              `<tr>${columns
                .map((col) => `<td>${escapeHtml(dbCellText(row[col]))}</td>`)
                .join("")}</tr>`
          )
          .join("")
      : `<tr><td class="db-empty" colspan="${columns.length}">No rows.</td></tr>`;
    grid.innerHTML = `<table class="db-rows"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    if (!page.q) {
      const listed = dbTables.find((table) => table.name === page.name);
      if (listed) listed.rows = total;
      renderDbTables();
    }
  }

  async function loadDbPage() {
    const request = ++dbRequest;
    const name = dbName;
    const offset = dbOffset;
    const grid = $("db-grid");
    if (!name) {
      grid.innerHTML = `<p class="dialog-song">No tables.</p>`;
      $("db-page").textContent = "";
      $("db-prev").disabled = true;
      $("db-next").disabled = true;
      return;
    }
    $("db-prev").disabled = true;
    $("db-next").disabled = true;
    grid.innerHTML = `<p class="dialog-song">Loading…</p>`;
    try {
      const q = dbQuery.trim();
      const qs =
        `offset=${offset}&limit=${DB_PAGE}` + (q ? `&q=${encodeURIComponent(q)}` : "");
      const page = await api(
        `/api/catalog/tables/${encodeURIComponent(name)}?${qs}`
      );
      if (request !== dbRequest) return;
      renderDbPage(page);
    } catch (err) {
      if (request !== dbRequest) return;
      $("db-prev").disabled = offset <= 0;
      $("db-next").disabled = false;
      grid.innerHTML = `<p class="dialog-song">${escapeHtml(err.message)}</p>`;
    }
  }

  function resetDbSearch() {
    dbQuery = "";
    const search = $("db-search");
    if (search) search.value = "";
  }

  async function openDatabase() {
    closeOptionsMenu();
    $("db-dialog").showModal();
    $("db-grid").innerHTML = `<p class="dialog-song">Loading…</p>`;
    $("db-page").textContent = "";
    resetDbSearch();
    try {
      const data = await api("/api/catalog/tables");
      dbTables = data.tables || [];
      if (!dbName || !dbTables.some((table) => table.name === dbName)) {
        dbName = dbTables[0] ? dbTables[0].name : "";
      }
      dbOffset = 0;
      renderDbTables();
      await loadDbPage();
    } catch (err) {
      $("db-grid").innerHTML = `<p class="dialog-song">${escapeHtml(err.message)}</p>`;
    }
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function coverSrc(albumId) {
    const id = String(albumId).replace(/\D/g, "");
    const bust = albumCoverBust.get(id);
    return bust ? `/api/art/albums/${id}?t=${encodeURIComponent(bust)}` : `/api/art/albums/${id}`;
  }

  function coverHtml(albumId, cover, size) {
    if (!albumId || cover === "missing") {
      return `<span class="art art-${size} art-empty" aria-hidden="true"></span>`;
    }
    const id = String(albumId).replace(/\D/g, "");
    if (!id) return `<span class="art art-${size} art-empty" aria-hidden="true"></span>`;
    return `<img class="art art-${size}" alt="" src="${coverSrc(id)}" />`;
  }

  function bumpAlbumCover(albumId, stamp) {
    const id = String(albumId).replace(/\D/g, "");
    if (!id) return;
    albumCoverBust.set(id, stamp || Date.now());
    const next = coverSrc(id);
    document.querySelectorAll("img.art").forEach((img) => {
      const src = img.getAttribute("src") || "";
      if (src.includes(`/api/art/albums/${id}`)) img.src = next;
    });
  }

  function playerDockVisible() {
    return Boolean((nowBox && !nowBox.hidden) || (playerBar && !playerBar.hidden));
  }

  function updateDockSpace() {
    if (!document.documentElement.classList.contains("player-docked") || !playerDock) {
      document.documentElement.style.removeProperty("--player-dock-space");
      return;
    }
    const box = playerDock.getBoundingClientRect();
    let height = box.height;
    if (!height) {
      height = [nowBox, playerBar].reduce((sum, el) => {
        if (!el || el.hidden) return sum;
        return sum + el.getBoundingClientRect().height;
      }, 0);
    }
    document.documentElement.style.setProperty("--player-dock-space", `${Math.ceil(height)}px`);
  }

  function applyPlayerDockCollapsed() {
    document.documentElement.classList.toggle("player-dock-collapsed", playerDockCollapsed);
    const label = playerDockCollapsed ? "Show now playing" : "Hide now playing";
    [dockToggle, dockToggleBar].forEach((btn) => {
      if (!btn) return;
      btn.setAttribute("aria-expanded", playerDockCollapsed ? "false" : "true");
      btn.setAttribute("aria-label", label);
      btn.title = label;
    });
    requestAnimationFrame(updateDockSpace);
  }

  function setPlayerDockCollapsed(on) {
    playerDockCollapsed = Boolean(on);
    localStorage.setItem(PLAYER_DOCK_COLLAPSED_KEY, playerDockCollapsed ? "1" : "0");
    applyPlayerDockCollapsed();
  }

  function syncPlayerDock() {
    const docked = window.matchMedia(DOCK_QUERY).matches && playerDockVisible();
    document.documentElement.classList.toggle("player-docked", docked);
    applyPlayerDockCollapsed();
  }

  function placePlayerBar() {
    const dock = playerDock || playerBar;
    if (!dock) return;
    const playing = Boolean(playingId || currentStation || currentYoutube);
    const hero = document.querySelector(".hero");
    const anchor = playing ? hero : sourceSection;
    if (anchor && anchor.nextElementSibling !== dock) {
      anchor.insertAdjacentElement("afterend", dock);
    }
    syncPlayerDock();
  }

  function setNowPlayingLabel() {
    hideNowPlayingBox();
    placePlayerBar();
  }

  function renderNowPlayingBox({ title, album, year, artist, artHtml, library = false, kicker = "Now Playing", lookup = false }) {
    nowBox.hidden = false;
    nowBoxArt.innerHTML = artHtml || `<span class="art art-now art-empty" aria-hidden="true"></span>`;
    if (nowBoxKicker) nowBoxKicker.textContent = kicker || "Now Playing";
    if (nowBoxLookup) nowBoxLookup.hidden = !lookup;
    nowBoxTitle.textContent = title || "";
    const albumText = String(album || "").trim();
    const yearText = year == null || year === "" ? "" : String(year).trim();
    const artistText = String(artist || "").trim();
    nowBoxAlbum.hidden = !albumText;
    nowBoxAlbum.textContent = albumText;
    nowBoxYear.hidden = !yearText;
    nowBoxYear.textContent = yearText;
    nowBoxArtist.hidden = !artistText;
    nowBoxArtist.textContent = artistText;
    nowBoxInfo.hidden = !library;
    if (!library && nowBoxRating) nowBoxRating.hidden = true;
  }

  function hideNowPlayingBox() {
    nowBox.hidden = true;
    nowBoxArt.replaceChildren();
    if (nowBoxKicker) nowBoxKicker.textContent = "Now Playing";
    nowBoxTitle.textContent = "";
    nowBoxAlbum.textContent = "";
    nowBoxYear.textContent = "";
    nowBoxArtist.textContent = "";
    nowBoxAlbum.hidden = true;
    nowBoxYear.hidden = true;
    nowBoxArtist.hidden = true;
    nowBoxInfo.hidden = true;
    if (nowBoxLookup) nowBoxLookup.hidden = true;
    if (nowBoxRating) nowBoxRating.hidden = true;
    radioNowQuery = null;
    clearOwnPrompt();
  }

  function clearOwnPrompt() {
    if (!nowBoxOwn) return;
    nowBoxOwn.hidden = true;
    nowBoxOwn.textContent = "";
    nowBoxOwn.classList.remove("is-owned", "is-missing");
    if (nowBoxOwnActions) nowBoxOwnActions.hidden = true;
  }

  function showOwnPrompt(message, { ask = false, tone = "" } = {}) {
    if (!nowBoxOwn) return;
    nowBoxOwn.hidden = false;
    nowBoxOwn.textContent = message;
    nowBoxOwn.classList.toggle("is-owned", tone === "owned");
    nowBoxOwn.classList.toggle("is-missing", tone === "missing");
    if (nowBoxOwnActions) nowBoxOwnActions.hidden = !ask;
  }

  function formatAboutProse(text) {
    const blocks = String(text || "")
      .split(/\n\s*\n/)
      .map((block) => block.trim())
      .filter(Boolean);
    return blocks
      .map((block) => {
        let html = escapeHtml(block);
        html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
        html = html.replace(/\n/g, " ");
        return `<p>${html}</p>`;
      })
      .join("");
  }

  function renderAbout(payload) {
    $("about-title").textContent = payload.title || "About this track";
    const meta = [payload.artist_name, payload.album, payload.year].filter((part) => part);
    $("about-meta").textContent = meta.join(" · ");
    const song = payload.song ? `<div class="about-prose">${formatAboutProse(payload.song)}</div>` : "";
    const artist = payload.artist
      ? `<section class="about-section"><h3>About the artist</h3><p>${escapeHtml(payload.artist)}</p></section>`
      : "";
    const empty = !song && !artist ? `<p class="dialog-song">No background note is available for this track.</p>` : "";
    const unsure =
      payload.confidence === "low" && (payload.song || payload.artist)
        ? `<p class="dialog-song">This may be incomplete.</p>`
        : "";
    $("about-body").innerHTML = `<div class="about-body">${song}${artist}${empty}${unsure}<p class="about-credit">Written by the model. It may be wrong.</p></div>`;
  }

  async function openAbout() {
    if (!playingId) return;
    const songId = playingId;
    const request = ++aboutRequest;
    const dialog = $("about-dialog");
    $("about-title").textContent = nowBoxTitle.textContent || "About this track";
    const meta = [nowBoxArtist.textContent, nowBoxAlbum.textContent].filter((part) => part);
    $("about-meta").textContent = meta.join(" · ");
    if (!dialog.open) dialog.showModal();
    const cached = aboutCache.get(songId);
    if (cached) {
      renderAbout(cached);
      return;
    }
    $("about-body").innerHTML = `<p class="dialog-song">Loading…</p>`;
    let pending = aboutPending.get(songId);
    if (!pending) {
      pending = api(`/api/songs/${encodeURIComponent(songId)}/about`, { method: "POST" })
        .then((data) => {
          aboutCache.set(songId, data);
          return data;
        })
        .finally(() => aboutPending.delete(songId));
      aboutPending.set(songId, pending);
    }
    try {
      const data = await pending;
      if (request !== aboutRequest || !dialog.open) return;
      renderAbout(data);
    } catch (err) {
      if (request !== aboutRequest || !dialog.open) return;
      $("about-body").innerHTML = `<p class="dialog-song">${escapeHtml(err.message)}</p>`;
    }
  }

  nowBoxInfo.addEventListener("click", () => {
    openAbout();
  });

  if (nowBoxRating) {
    nowBoxRating.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-rating]");
      if (!btn || !playingId) return;
      const raw = btn.dataset.rating;
      const next = raw === "" ? null : raw;
      try {
        await setSongRating(playingId, next);
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  }

  function applySkipDisliked(on) {
    localStorage.setItem(SKIP_DISLIKED_KEY, on ? "1" : "0");
    if (skipDislikedEl) skipDislikedEl.checked = on;
  }

  function applyAskWhereToPlay(on) {
    localStorage.setItem(ASK_WHERE_KEY, on ? "1" : "0");
    if (askWhereToPlayEl) askWhereToPlayEl.checked = on;
  }

  if (skipDislikedEl) {
    applySkipDisliked(skipDislikedEnabled());
    skipDislikedEl.addEventListener("change", () => {
      applySkipDisliked(skipDislikedEl.checked);
      closeOptionsMenu();
    });
  }

  if (askWhereToPlayEl) {
    applyAskWhereToPlay(askWhereToPlayEnabled());
    askWhereToPlayEl.addEventListener("change", () => {
      applyAskWhereToPlay(askWhereToPlayEl.checked);
      closeOptionsMenu();
    });
  }

  document.body.addEventListener(
    "error",
    (event) => {
      const img = event.target;
      if (!img || !img.classList || !img.classList.contains("art")) return;
      const span = document.createElement("span");
      span.className = `${img.className} art-empty`;
      span.setAttribute("aria-hidden", "true");
      img.replaceWith(span);
    },
    true
  );

  function renderRows() {
    artistRows = [];
    albumRows = [];
    setLibraryTableMode("tracks");
    const cols = Math.max(visibleColumnCount(), 1);
    syncPlayAllButtons();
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
            <td data-col="art">${coverHtml(s.album_id, s.cover, "row")}</td>
            <td data-col="track">${s.track_num ?? "—"}</td>
            <td data-col="artist">${
              s.artist_id
                ? `<button type="button" class="browse-link" data-browse="artist" data-id="${s.artist_id}" data-name="${escapeHtml(s.artist || "")}">${escapeHtml(s.artist || "—")}</button>`
                : escapeHtml(s.artist || "—")
            }</td>
            <td data-col="title">${escapeHtml(s.title)}</td>
            <td data-col="album">${
              s.album_id
                ? `<button type="button" class="browse-link" data-browse="album" data-id="${s.album_id}" data-name="${escapeHtml(s.album || "")}" data-artist-id="${s.album_artist_id || ""}" data-artist-name="${escapeHtml(s.album_artist || "")}">${escapeHtml(s.album || "Untitled")}</button>`
                : escapeHtml(s.album || "—")
            }</td>
            <td data-col="year">${escapeHtml(year === "" || year == null ? "—" : String(year))}</td>
            <td data-col="genre">${escapeHtml(genre)}</td>
            <td data-col="duration">${duration}</td>
            <td data-col="format">${escapeHtml(formatDisplay(s))}</td>
            <td data-col="rating" class="rating-cell">${escapeHtml(ratingLabel(songRating(s)))}</td>
            <td data-col="confidence"><span class="badge ${conf}">${conf}</span></td>
            <td data-col="source">${escapeHtml(s.source || "")}</td>
            <td data-col="actions">
              <div class="row-actions">
                <button type="button" class="btn tiny" data-action="${s.id === playingId && !isPaused ? "pause" : "play"}">${s.id === playingId && !isPaused ? "Pause" : "Play"}</button>
                <button type="button" class="btn tiny" data-action="queue">Queue</button>
                <button type="button" class="btn tiny" data-action="edit">Edit</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
    applyColumnVisibility();
  }

  function unverifiedOnly() {
    return confidenceEl.value === "unverified";
  }

  function applySongFilter(params) {
    if (unverifiedOnly()) params.set("verified", "false");
    else if (confidenceEl.value) params.set("confidence", confidenceEl.value);
    if (ratingFilterEl && ratingFilterEl.value) params.set("rating", ratingFilterEl.value);
  }

  function renderCrumb() {
    const rootLabel = searchMode === "songs" ? "Songs" : searchMode === "albums" ? "Albums" : "Artists";
    const parts = [`<button type="button" class="browse-link" data-browse="root">${rootLabel}</button>`];
    if (libraryView.artistId) {
      parts.push(
        `<button type="button" class="browse-link" data-browse="artist" data-id="${libraryView.artistId}" data-name="${escapeHtml(libraryView.artistName)}">${escapeHtml(libraryView.artistName)}</button>`
      );
    }
    if (libraryView.albumId) parts.push(`<span>${escapeHtml(libraryView.albumName)}</span>`);
    libraryCrumb.innerHTML = parts.join(" / ");
    const albumOpen = Boolean(libraryView.albumId) && !searchEl.value.trim();
    editAlbumBtn.hidden = !albumOpen;
  }

  function renderArtists(rows) {
    artistRows = Array.isArray(rows) ? rows : [];
    albumRows = [];
    setLibraryTableMode("artists");
    const cols = libraryColumnCount();
    syncPlayAllButtons();
    if (!artistRows.length) {
      const empty = searchEl.value.trim()
        ? "No artists match this search."
        : unverifiedOnly()
          ? "Every artist is verified."
          : "No artists yet. Put albums in music/Artist/Album/ and run Rescan.";
      bodyEl.innerHTML = `<tr><td colspan="${cols}" class="empty">${empty}</td></tr>`;
      return;
    }
    bodyEl.innerHTML = rows
      .map((artist) => {
        const tracks = artist.unverified_count
          ? `${artist.unverified_count} / ${artist.track_count} not verified`
          : String(artist.track_count);
        return `
          <tr>
            <td data-col="artist"><button type="button" class="browse-link" data-browse="artist" data-id="${artist.id}" data-name="${escapeHtml(artist.name)}">${escapeHtml(artist.name)}</button></td>
            <td data-col="albums">${artist.album_count}</td>
            <td data-col="tracks">${tracks}</td>
            <td data-col="actions">
              <div class="row-actions">
                <button type="button" class="btn tiny" data-action="play-artist" data-id="${artist.id}">Play</button>
                <button type="button" class="btn tiny" data-action="shuffle-artist" data-id="${artist.id}">Shuffle</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
  }

  function renderAlbums(rows) {
    albumRows = Array.isArray(rows) ? rows : [];
    artistRows = [];
    setLibraryTableMode("albums");
    const cols = libraryColumnCount();
    const showArtist = showAlbumArtistColumn();
    syncPlayAllButtons();
    if (!albumRows.length) {
      const empty = searchEl.value.trim()
        ? "No albums match this search."
        : unverifiedOnly()
          ? "Every album is verified."
          : libraryView.artistId
            ? "No albums for this artist. Choose Songs to see loose songs."
            : "No albums yet.";
      bodyEl.innerHTML = `<tr><td colspan="${cols}" class="empty">${empty}</td></tr>`;
      return;
    }
    bodyEl.innerHTML = rows
      .map((album) => {
        const count = album.unverified_count
          ? `${album.unverified_count} / ${album.track_count} not verified`
          : `${album.track_count} tracks`;
        const artistCell = showArtist
          ? `<td data-col="artist">${
              album.artist_id
                ? `<button type="button" class="browse-link" data-browse="artist" data-id="${album.artist_id}" data-name="${escapeHtml(album.artist || "")}">${escapeHtml(album.artist || "—")}</button>`
                : escapeHtml(album.artist || "—")
            }</td>`
          : "";
        return `
          <tr>
            <td data-col="art">${coverHtml(album.id, album.cover, "row")}</td>
            <td data-col="album"><button type="button" class="browse-link" data-browse="album" data-id="${album.id}" data-name="${escapeHtml(album.title)}" data-artist-id="${album.artist_id || ""}" data-artist-name="${escapeHtml(album.artist || "")}">${escapeHtml(album.title)}</button></td>
            ${artistCell}
            <td data-col="tracks">${count}</td>
            <td data-col="actions">
              <div class="row-actions">
                <button type="button" class="btn tiny" data-action="play-album" data-id="${album.id}">Play</button>
                <button type="button" class="btn tiny" data-action="shuffle-album" data-id="${album.id}">Shuffle</button>
                <button type="button" class="btn tiny" data-action="edit-album" data-id="${album.id}">Edit</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
  }

  function persistSearchMode(mode) {
    searchMode = mode === "songs" ? "songs" : mode === "albums" ? "albums" : "artists";
    localStorage.setItem(SEARCH_MODE_KEY, searchMode);
    applySearchMode();
  }

  function applySearchClear() {
    const btn = $("btn-search-clear");
    if (btn) btn.hidden = !searchEl.value;
  }

  function openBrowse(kind, dataset) {
    if (searchEl.value) searchEl.value = "";
    applySearchClear();
    if (kind === "root") {
      libraryView = { artistId: "", artistName: "", albumId: "", albumName: "" };
    } else if (kind === "artist") {
      libraryView.artistId = dataset.id || "";
      libraryView.artistName = dataset.name || "";
      libraryView.albumId = "";
      libraryView.albumName = "";
      persistSearchMode("albums");
    } else if (kind === "album") {
      libraryView.albumId = dataset.id || "";
      libraryView.albumName = dataset.name || "";
      if (dataset.artistId) {
        libraryView.artistId = dataset.artistId;
        libraryView.artistName = dataset.artistName || libraryView.artistName;
      }
      persistSearchMode("songs");
    }
    return loadSongs();
  }

  function currentListCount() {
    if (searchMode === "artists") return artistRows.length;
    if (searchMode === "albums") return albumRows.length;
    return songs.length;
  }

  function syncPlayAllButtons() {
    const enabled = currentListCount() > 0;
    $("btn-play-all").disabled = !enabled;
    $("btn-shuffle-all").disabled = !enabled;
  }

  function applySearchMode() {
    const artists = searchMode === "artists";
    const albums = searchMode === "albums";
    const songs = searchMode === "songs";
    searchModeArtistsBtn.setAttribute("aria-pressed", artists ? "true" : "false");
    searchModeAlbumsBtn.setAttribute("aria-pressed", albums ? "true" : "false");
    searchModeSongsBtn.setAttribute("aria-pressed", songs ? "true" : "false");
    searchEl.placeholder = songs ? "Artist or title…" : albums ? "Artist or album…" : "Artist…";
  }

  function setSearchMode(mode) {
    persistSearchMode(mode);
    syncPlayAllButtons();
    return loadSongs();
  }

  async function loadSongs() {
    const q = searchEl.value.trim();
    renderCrumb();
    syncPlayAllButtons();
    setStatus("Loading…");
    try {
      if (searchMode === "artists") {
        songs = [];
        const params = new URLSearchParams();
        if (q) params.set("q", q);
        if (unverifiedOnly()) params.set("unverified", "true");
        const query = params.toString();
        const data = await api(`/api/library/artists${query ? `?${query}` : ""}`);
        renderArtists(data.artists || []);
        const note = unverifiedOnly() ? " with unverified tracks" : "";
        setStatus(`${data.total} artist${data.total === 1 ? "" : "s"}${note} · ${data.library_total} tracks`);
        return;
      }
      if (searchMode === "albums") {
        songs = [];
        const params = new URLSearchParams();
        if (q) params.set("q", q);
        if (libraryView.artistId) params.set("artist_id", libraryView.artistId);
        if (unverifiedOnly()) params.set("unverified", "true");
        const data = await api(`/api/library/albums?${params.toString()}`);
        renderAlbums(data.albums || []);
        const note = unverifiedOnly() ? " with unverified tracks" : "";
        setStatus(`${data.total} album${data.total === 1 ? "" : "s"}${note}`);
        return;
      }
      const albumTrackOrder = Boolean(libraryView.albumId) && !q;
      const params = new URLSearchParams({
        sort: albumTrackOrder ? "track" : sortEl.value,
        order: "asc",
      });
      if (q) params.set("q", q);
      if (libraryView.albumId) params.set("album_id", libraryView.albumId);
      else if (libraryView.artistId) params.set("artist_id", libraryView.artistId);
      applySongFilter(params);
      const data = await api(`/api/songs?${params.toString()}`);
      songs = data.songs || [];
      renderRows();
      const more = data.truncated ? `, showing ${songs.length}` : "";
      setStatus(`${data.total} song${data.total === 1 ? "" : "s"}${more}`);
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
    if (playingId && (playingId === id || playingId === updated.id) && !nowBox.hidden) {
      const yearText = updated.year == null || updated.year === "" ? "" : String(updated.year);
      nowBoxYear.hidden = !yearText;
      nowBoxYear.textContent = yearText;
      const queued = queue.find((item) => item.id === id || item.id === updated.id);
      if (queued) {
        queued.year = updated.year ?? null;
        saveQueue();
      }
    }
    return updated;
  }

  function mbCandidateButton(c) {
    return `
      <button type="button" class="candidate" data-year="${c.year ?? ""}"
        data-artist="${escapeHtml(c.artist || "")}"
        data-title="${escapeHtml(c.title || "")}">
        <span>MB · ${c.year ?? "?"} · score ${c.score ?? "?"} · ${escapeHtml(c.artist || "")}${c.artist ? " — " : ""}${escapeHtml(c.title || "")}</span>
        <span>${escapeHtml(c.release_hint || "")}</span>
      </button>`;
  }

  function openEdit(song) {
    editingId = song.id;
    editSongLabel.textContent = `${song.artist} — ${song.title}`;
    editArtist.value = song.artist || "";
    editTitle.value = song.title || "";
    editAlbum.value = song.album || "";
    editAlbumArtist.value = song.collection ? (song.album_artist_credit || "") : (song.album_artist || "");
    editYear.value = song.year ?? "";
    editGenre.value = song.genre || "";
    editNotes.value = song.notes || "";
    clearSongSuggest();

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
    parts.push(...cands.slice(0, 6).map(mbCandidateButton));
    editCandidates.innerHTML = parts.length
      ? parts.join("")
      : `<p class="dialog-song">No saved suggestions. Look up MusicBrainz or type the fields below.</p>`;
    dialog.showModal();
  }

  libraryCrumb.addEventListener("click", (e) => {
    const browseBtn = e.target.closest("[data-browse]");
    if (!browseBtn) return;
    openBrowse(browseBtn.dataset.browse, browseBtn.dataset).catch((err) => setStatus(err.message, true));
  });

  bodyEl.addEventListener("click", async (e) => {
    const browseBtn = e.target.closest("[data-browse]");
    if (browseBtn) {
      try {
        await openBrowse(browseBtn.dataset.browse, browseBtn.dataset);
      } catch (err) {
        setStatus(err.message, true);
      }
      return;
    }
    const albumEditBtn = e.target.closest("[data-action='edit-album']");
    if (albumEditBtn) {
      openAlbumEdit(albumEditBtn.dataset.id).catch((err) => setStatus(err.message, true));
      return;
    }
    const collectionBtn = e.target.closest(
      "[data-action='play-artist'], [data-action='shuffle-artist'], [data-action='play-album'], [data-action='shuffle-album']"
    );
    if (collectionBtn) {
      const action = collectionBtn.dataset.action;
      const params = new URLSearchParams({ order: "asc", full: "1" });
      if (action.endsWith("artist")) {
        params.set("artist_id", collectionBtn.dataset.id);
        params.set("sort", "album");
      } else {
        params.set("album_id", collectionBtn.dataset.id);
        params.set("sort", "track");
      }
      try {
        await playCollection(params, action.startsWith("shuffle"));
      } catch (err) {
        setStatus(err.message, true);
      }
      return;
    }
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
        if (outputIsRemote()) {
          if (playingId === id && isPaused) {
            await api("/api/player/resume", { method: "POST", body: "{}" });
            isPaused = false;
            ignoreRemoteStopUntil = Date.now() + 2000;
            syncPauseButton();
            updateRowPlayButtons();
            startRemotePoll();
            return;
          }
          await beginSong(song);
          return;
        }
        if (playingId === id && (isPaused || player.paused) && player.src) {
          isPaused = false;
          syncPauseButton();
          updateRowPlayButtons();
          await player.play();
          row.classList.add("is-playing");
          return;
        }
        await beginSong(song);
      } else if (action === "queue") {
        enqueue(song);
        setStatus(`Queued: ${song.artist} — ${song.title}`);
      } else if (action === "pause") {
        if (outputIsRemote()) {
          await api("/api/player/pause", { method: "POST", body: "{}" });
        } else {
          player.pause();
        }
        isPaused = true;
        syncPauseButton();
        updateRowPlayButtons();
      } else if (action === "edit") {
        openEdit(song);
      }
    } catch (err) {
      setStatus(err.message, true);
      btn.disabled = false;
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

  let albumEditState = null;
  let albumSuggest = null;
  let songSuggest = null;

  function sharedField(values) {
    const uniq = [...new Set(values)];
    return uniq.length === 1 ? uniq[0] : "";
  }

  async function openAlbumEdit(albumId) {
    setStatus("Loading album…");
    const data = await api(`/api/songs?album_id=${encodeURIComponent(albumId)}&full=1&sort=track`);
    const list = data.songs || [];
    if (!list.length) {
      setStatus("This album has no tracks");
      return;
    }
    const album = list[0].album || "";
    const collection = list[0].collection || "";
    const albumArtist = collection ? (list[0].album_artist_credit || "") : (list[0].album_artist || "");
    const headingArtist = collection || albumArtist;
    const year = sharedField(list.map((s) => (s.year == null ? "" : String(s.year))));
    const genre = sharedField(list.map((s) => (s.genre || "").trim()));
    const cover = list[0].cover || null;
    albumEditState = { id: String(albumId), album, albumArtist, year, genre, cover };
    albumEditLabel.textContent = `${headingArtist ? `${headingArtist} — ` : ""}${album} · ${list.length} tracks`;
    albumEditTitle.value = album;
    albumEditArtist.value = albumArtist;
    albumEditYear.value = year;
    albumEditGenre.value = genre;
    renderAlbumArtCurrent(albumId, cover);
    clearAlbumArtPicker();
    clearAlbumSuggest();
    if (collection) {
      albumEditShelf.hidden = false;
      albumEditShelf.textContent = `This album stays under ${collection} because of its folder. Album title, year, and genre are saved.`;
    } else {
      albumEditShelf.hidden = true;
      albumEditShelf.textContent = "";
    }
    albumDialog.showModal();
    setStatus("");
  }

  editAlbumBtn.addEventListener("click", () => {
    if (!libraryView.albumId) return;
    openAlbumEdit(libraryView.albumId).catch((err) => setStatus(err.message, true));
  });

  $("album-edit-cancel").addEventListener("click", () => albumDialog.close());

  function clearAlbumSuggest() {
    albumSuggest = null;
    albumSuggestResult.hidden = true;
    albumSuggestResult.textContent = "";
    albumSuggestActions.hidden = true;
    albumUseYear.hidden = true;
    albumUseGenre.hidden = true;
  }

  function clearAlbumArtPicker() {
    albumArtStatus.hidden = true;
    albumArtStatus.textContent = "";
    albumArtGrid.hidden = true;
    albumArtGrid.innerHTML = "";
  }

  function renderAlbumArtCurrent(albumId, cover) {
    albumArtCurrent.innerHTML = coverHtml(albumId, cover, "pick");
  }

  function artCandidateCaption(item) {
    const parts = [];
    const types = (item.types || []).filter(Boolean).join(", ");
    if (types) parts.push(types);
    if (item.year) parts.push(String(item.year));
    if (item.country) parts.push(item.country);
    return parts.join(" · ");
  }

  function artCandidateRelease(item) {
    return [item.artist, item.release].filter(Boolean).join(" — ");
  }

  function renderArtCandidates(candidates) {
    albumArtGrid.innerHTML = candidates
      .map((item) => {
        const source = escapeHtml(item.source || "");
        const releaseId = escapeHtml(item.release_id || "");
        const imageId = escapeHtml(item.image_id == null ? "" : String(item.image_id));
        const thumb = escapeHtml(item.thumb || "");
        const caption = escapeHtml(artCandidateCaption(item));
        const release = escapeHtml(artCandidateRelease(item));
        return `<button type="button" class="art-candidate" data-source="${source}" data-release-id="${releaseId}" data-image-id="${imageId}">
          <img alt="" src="${thumb}" />
          <span class="art-candidate-caption">${caption || "Cover"}</span>
          <span class="art-candidate-release">${release}</span>
        </button>`;
      })
      .join("");
    albumArtGrid.hidden = !candidates.length;
  }

  albumFindCoversBtn.addEventListener("click", async () => {
    if (!albumEditState) return;
    albumFindCoversBtn.disabled = true;
    albumArtStatus.hidden = false;
    albumArtStatus.textContent = "Looking up covers…";
    albumArtGrid.hidden = true;
    albumArtGrid.innerHTML = "";
    try {
      const params = new URLSearchParams({
        album: albumEditTitle.value.trim(),
        album_artist: albumEditArtist.value.trim(),
      });
      const data = await api(`/api/library/albums/${albumEditState.id}/art/candidates?${params}`);
      const candidates = data.candidates || [];
      renderArtCandidates(candidates);
      if (!candidates.length) {
        albumArtStatus.textContent = data.failed
          ? "Cover Art Archive could not be reached."
          : "No covers found.";
      } else if (data.failed) {
        albumArtStatus.textContent = `${candidates.length} cover${candidates.length === 1 ? "" : "s"}. Some lookups failed.`;
      } else {
        albumArtStatus.textContent = `${candidates.length} cover${candidates.length === 1 ? "" : "s"}. Click one to use it.`;
      }
    } catch (err) {
      albumArtStatus.textContent = err.message;
    } finally {
      albumFindCoversBtn.disabled = false;
    }
  });

  albumArtGrid.addEventListener("click", async (event) => {
    const btn = event.target.closest(".art-candidate");
    if (!btn || !albumEditState) return;
    const source = btn.dataset.source || "";
    const body = { source };
    if (source === "caa") {
      body.release_id = btn.dataset.releaseId || "";
      body.image_id = btn.dataset.imageId || "";
    }
    albumArtGrid.querySelectorAll(".art-candidate").forEach((el) => {
      el.disabled = true;
    });
    albumArtStatus.hidden = false;
    albumArtStatus.textContent = "Saving cover…";
    try {
      const data = await api(`/api/library/albums/${albumEditState.id}/art`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      albumEditState.cover = "present";
      bumpAlbumCover(albumEditState.id, data.t);
      renderAlbumArtCurrent(albumEditState.id, "present");
      albumArtGrid.querySelectorAll(".art-candidate").forEach((el) => {
        el.classList.toggle("is-selected", el === btn);
      });
      albumArtStatus.textContent = "Cover saved.";
      await loadSongs();
    } catch (err) {
      albumArtStatus.textContent = err.message;
    } finally {
      albumArtGrid.querySelectorAll(".art-candidate").forEach((el) => {
        el.disabled = false;
      });
    }
  });

  function albumSuggestLine(data) {
    const who = [data.release, data.artist].filter(Boolean).join(" — ");
    const what = [data.year, data.genre].filter((value) => value != null && value !== "").join(" · ");
    const body = [who, what].filter(Boolean).join(" · ");
    return body ? `MusicBrainz: ${body}` : "MusicBrainz: no matching album";
  }

  albumSuggestBtn.addEventListener("click", async () => {
    if (!albumEditState) return;
    albumSuggestBtn.disabled = true;
    setStatus("Looking up album on MusicBrainz…");
    try {
      const data = await api(`/api/library/albums/${albumEditState.id}/suggest`, {
        method: "POST",
        body: JSON.stringify({
          album: albumEditTitle.value.trim(),
          album_artist: albumEditArtist.value.trim(),
        }),
      });
      albumSuggest = data;
      const hasYear = data.year != null && data.year !== "";
      const hasGenre = !!(data.genre || "").trim();
      albumSuggestResult.hidden = false;
      albumSuggestResult.textContent = hasYear || hasGenre
        ? albumSuggestLine(data)
        : "MusicBrainz: no matching album";
      albumUseYear.hidden = !hasYear;
      albumUseGenre.hidden = !hasGenre;
      albumSuggestActions.hidden = !hasYear && !hasGenre;
      setStatus("");
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      albumSuggestBtn.disabled = false;
    }
  });

  albumUseYear.addEventListener("click", () => {
    if (albumSuggest && albumSuggest.year != null) albumEditYear.value = String(albumSuggest.year);
  });

  albumUseGenre.addEventListener("click", () => {
    if (albumSuggest && albumSuggest.genre) albumEditGenre.value = albumSuggest.genre;
  });

  function clearSongSuggest() {
    songSuggest = null;
    songSuggestResult.hidden = true;
    songSuggestResult.textContent = "";
    songSuggestActions.hidden = true;
    songUseYear.hidden = true;
  }

  songSuggestBtn.addEventListener("click", async () => {
    if (!editingId) return;
    const artist = editArtist.value.trim();
    const title = editTitle.value.trim();
    if (!artist || !title) {
      setStatus("Artist and title are required", true);
      return;
    }
    songSuggestBtn.disabled = true;
    setStatus("Looking up song on MusicBrainz…");
    try {
      const data = await api(`/api/songs/${editingId}/suggest`, {
        method: "POST",
        body: JSON.stringify({ artist, title }),
      });
      songSuggest = data;
      const hasYear = data.year != null && data.year !== "";
      const cands = data.candidates || [];
      songSuggestResult.hidden = false;
      songSuggestResult.textContent = hasYear
        ? `MusicBrainz: ${data.year}${data.confidence ? ` · ${data.confidence}` : ""}`
        : (cands.length ? "MusicBrainz: pick a match below" : "MusicBrainz: no matching recording");
      songUseYear.hidden = !hasYear;
      songSuggestActions.hidden = !hasYear;
      editCandidates.innerHTML = cands.length
        ? cands.slice(0, 6).map(mbCandidateButton).join("")
        : `<p class="dialog-song">No MusicBrainz matches. Type the fields below.</p>`;
      setStatus("");
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      songSuggestBtn.disabled = false;
    }
  });

  songUseYear.addEventListener("click", () => {
    if (songSuggest && songSuggest.year != null) editYear.value = String(songSuggest.year);
  });

  albumEditForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!albumEditState) return;
    const album = albumEditTitle.value.trim();
    const albumArtist = albumEditArtist.value.trim();
    const yearRaw = albumEditYear.value.trim();
    const genre = albumEditGenre.value.trim();
    const body = {};
    if (album && album !== albumEditState.album) body.album = album;
    if (albumArtist && albumArtist !== albumEditState.albumArtist) body.album_artist = albumArtist;
    if (yearRaw && yearRaw !== albumEditState.year) body.year = Number(yearRaw);
    if (genre && genre !== albumEditState.genre) body.genre = genre;
    try {
      const result = await api(`/api/library/albums/${albumEditState.id}/metadata`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      const saved = result.album;
      if (saved && String(libraryView.albumId) === albumEditState.id) {
        libraryView.albumId = String(saved.id);
        libraryView.albumName = saved.title || libraryView.albumName;
        if (saved.artist_id) libraryView.artistId = String(saved.artist_id);
        if (saved.artist) libraryView.artistName = saved.artist;
      }
      albumDialog.close();
      const updated = result.updated || 0;
      const verified = result.verified || 0;
      const parts = [];
      if (updated) parts.push(`Updated ${updated} track${updated === 1 ? "" : "s"}`);
      parts.push(`verified ${verified} track${verified === 1 ? "" : "s"}`);
      const message = parts.join(", ");
      setStatus(updated ? message : message.charAt(0).toUpperCase() + message.slice(1));
      await loadSongs();
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!editingId) return;
    const year = Number(editYear.value);
    const artist = editArtist.value.trim();
    const title = editTitle.value.trim();
    const notes = editNotes.value;
    try {
      await patchSong(editingId, {
        year,
        artist,
        title,
        album: editAlbum.value.trim(),
        album_artist: editAlbumArtist.value.trim(),
        genre: editGenre.value.trim(),
        notes,
        verified: true,
      });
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

  rescanBtn.addEventListener("click", async () => {
    if (
      !confirm(
        "Add songs in music/ that are not in the library yet?\n\n" +
          "Tags are left as they are. Previously added tracks are skipped."
      )
    ) {
      return;
    }
    const btn = rescanBtn;
    btn.disabled = true;
    setStatus("Scanning for new songs…");
    try {
      const data = await api("/api/library/rescan?ingest=true", { method: "POST" });
      await loadSongs();
      const n = data.new_count || 0;
      const dupes = data.duplicates || [];
      let detail = n === 0
        ? "No new files found in music/."
        : `Added ${n} song${n === 1 ? "" : "s"}. Tags were not changed.`;
      if (dupes.length) {
        detail += ` Warning: ${dupes.length} possible duplicate${dupes.length === 1 ? "" : "s"} (same artist/title as an existing track).`;
      }
      showLookupResult({
        title: "Rescan complete",
        detail,
        tone: n === 0 ? "muted" : "success",
      });
      setStatus(n === 0 ? "No new songs" : `Added ${n} new song${n === 1 ? "" : "s"}`);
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

  async function resumeOrRestart() {
    if (outputIsRemote() && remotePollTimer) {
      await api("/api/player/resume", { method: "POST", body: "{}" });
      ignoreRemoteStopUntil = Date.now() + 2000;
      startRemotePoll();
      isPaused = false;
      return;
    }
    if (currentStation) {
      if (!outputIsRemote() && player.getAttribute("src")) {
        await player.play();
        isPaused = false;
        return;
      }
      await playStation(currentStation);
      return;
    }
    if (currentYoutube) {
      if (!outputIsRemote() && player.getAttribute("src")) {
        await player.play();
        isPaused = false;
        return;
      }
      const url = currentYoutube.url || (currentYoutube.id
        ? `https://www.youtube.com/watch?v=${encodeURIComponent(currentYoutube.id)}`
        : "");
      if (url) await playYoutube(url);
      return;
    }
    if (playingId) {
      if (!outputIsRemote() && player.getAttribute("src")) {
        await player.play();
        isPaused = false;
        return;
      }
      const song = songById(playingId) || (queueIndex >= 0 ? songFromQueueItem(queue[queueIndex]) : null);
      if (song) await playSong(song);
    }
  }

  $("btn-pause").addEventListener("click", async () => {
    try {
      if (playbackPaused()) {
        await resumeOrRestart();
      } else if (currentStation || playingId || currentYoutube) {
        if (outputIsRemote()) {
          await api("/api/player/pause", { method: "POST", body: "{}" });
        } else {
          player.pause();
        }
        isPaused = true;
      }
      syncPauseButton();
      updateRowPlayButtons();
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  $("btn-next").addEventListener("click", () => {
    if (currentStation) {
      setStatus("This station is live");
      return;
    }
    if (currentYoutube) {
      setStatus("This video is not in the queue");
      return;
    }
    advanceQueue().catch((err) => setStatus(err.message, true));
  });

  $("btn-stop").addEventListener("click", async () => {
    await stopPlayback();
    setStatus("Playback stopped");
  });

  function playVisible(shuffle) {
    const q = searchEl.value.trim();
    if (searchMode === "songs") {
      if (libraryView.albumId && !q) {
        const params = new URLSearchParams({
          order: "asc",
          full: "1",
          album_id: libraryView.albumId,
          sort: "track",
        });
        return playCollection(params, shuffle);
      }
      return playListed(shuffle);
    }
    if (searchMode === "albums") {
      const ids = albumRows.map((album) => album.id).filter(Boolean);
      if (!ids.length) {
        setStatus("No songs to play");
        return Promise.resolve();
      }
      if (ids.length === 1) {
        const params = new URLSearchParams({
          order: "asc",
          full: "1",
          album_id: String(ids[0]),
          sort: "track",
        });
        return playCollection(params, shuffle);
      }
      if (libraryView.artistId && !q) {
        const params = new URLSearchParams({
          order: "asc",
          full: "1",
          artist_id: libraryView.artistId,
          sort: "album",
        });
        return playCollection(params, shuffle);
      }
      const params = new URLSearchParams({
        order: "asc",
        full: "1",
        sort: "album",
        album_ids: ids.join(","),
      });
      return playCollection(params, shuffle);
    }
    const ids = artistRows.map((artist) => artist.id).filter(Boolean);
    if (!ids.length) {
      setStatus("No songs to play");
      return Promise.resolve();
    }
    if (ids.length === 1) {
      const params = new URLSearchParams({
        order: "asc",
        full: "1",
        artist_id: String(ids[0]),
        sort: "album",
      });
      return playCollection(params, shuffle);
    }
    if (!q) {
      const params = new URLSearchParams({ order: "asc", full: "1", sort: "album" });
      return playCollection(params, shuffle);
    }
    const params = new URLSearchParams({
      order: "asc",
      full: "1",
      sort: "album",
      artist_ids: ids.join(","),
    });
    return playCollection(params, shuffle);
  }

  $("btn-play-all").addEventListener("click", () => {
    playVisible(false).catch((err) => setStatus(err.message, true));
  });

  $("btn-shuffle-all").addEventListener("click", () => {
    playVisible(true).catch((err) => setStatus(err.message, true));
  });

  queueToggle.addEventListener("click", () => {
    setQueueCollapsed(!queueCollapsed);
  });

  $("btn-queue-clear").addEventListener("click", async () => {
    queue = [];
    queueIndex = -1;
    queueActivated = false;
    saveQueue();
    await stopPlayback();
    setStatus("Queue cleared");
  });

  queueList.addEventListener("click", async (e) => {
    const row = e.target.closest("[data-queue-index]");
    if (!row) return;
    const index = Number(row.dataset.queueIndex);
    if (e.target.closest("[data-action='remove-queue']")) {
      try {
        await removeQueued(index);
      } catch (err) {
        setStatus(err.message, true);
      }
      return;
    }
    if (!queue[index]) return;
    try {
      if (!(await ensureOutputChosen())) return;
      queueIndex = index;
      saveQueue();
      await playSong(songFromQueueItem(queue[index]));
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  player.addEventListener("play", () => {
    if (outputIsRemote()) return;
    isPaused = false;
    syncPauseButton();
    updateRowPlayButtons();
  });

  player.addEventListener("pause", () => {
    if (outputIsRemote()) return;
    if ((!playingId && !currentYoutube) || !player.src) return;
    if (!player.ended) {
      isPaused = true;
      syncPauseButton();
      updateRowPlayButtons();
    }
  });

  player.addEventListener("loadedmetadata", () => {
    updateScrubberFromPlayer();
    completeHandoffBrowserResume().catch((err) => setStatus(err.message, true));
  });
  player.addEventListener("durationchange", updateScrubberFromPlayer);
  player.addEventListener("timeupdate", updateScrubberFromPlayer);

  player.addEventListener("ended", () => {
    if (currentStation || outputIsRemote() || suppressQueueAdvance || queueAdvancing) return;
    if (currentYoutube) {
      currentYoutube = null;
      isPaused = false;
      syncPauseButton();
      clearNowPlaying();
      if (queue.length) setNowPlayingLabel(`${queue.length} queued`);
      else {
        setNowPlayingLabel("");
        playerBar.hidden = true;
      }
      setStatus("Playback finished");
      return;
    }
    if (!player.ended) return;
    const song = resolvePlayingSong();
    if (song) recordPlayOnEndedFallback(song);
    advanceQueue();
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
    if (currentStation) return;
    const t = Number(scrubber.value);
    timeElapsed.textContent = formatTime(t);
    if (!outputIsRemote() && Number.isFinite(t)) {
      player.currentTime = t;
    }
  });

  scrubber.addEventListener("change", async () => {
    scrubbing = false;
    const t = Number(scrubber.value);
    if (outputIsRemote() && Number.isFinite(t)) {
      try {
        if (currentYoutube && currentYoutube.speakerStream) {
          currentYoutube.streamStart = t;
          ignoreRemoteStopUntil = Date.now() + 15000;
          remotePlayStartedAt = Date.now();
          const data = await api("/api/youtube/seek", {
            method: "POST",
            body: JSON.stringify({
              video_id: currentYoutube.id,
              seconds: t,
              media_base_url: window.location.origin,
            }),
          });
          if (Number.isFinite(data.seconds)) currentYoutube.streamStart = data.seconds;
        } else {
          await api("/api/player/seek", {
            method: "POST",
            body: JSON.stringify({ seconds: t }),
          });
        }
      } catch (err) {
        setStatus(err.message, true);
      }
      return;
    }
    updateScrubberFromPlayer();
  });

  applyLibrarySearchOpen();
  if (librarySearchBtn) {
    librarySearchBtn.addEventListener("click", () => setLibrarySearchOpen(!librarySearchOpen));
  }

  searchEl.addEventListener("input", () => {
    applySearchClear();
    scheduleLoad();
  });
  const searchClearBtn = $("btn-search-clear");
  if (searchClearBtn) {
    searchClearBtn.addEventListener("click", () => {
      searchEl.value = "";
      applySearchClear();
      searchEl.focus();
      loadSongs();
    });
  }
  applySearchClear();
  searchModeArtistsBtn.addEventListener("click", () => {
    if (searchMode === "artists") return;
    libraryView = { artistId: "", artistName: "", albumId: "", albumName: "" };
    setSearchMode("artists").catch((err) => setStatus(err.message, true));
  });
  searchModeAlbumsBtn.addEventListener("click", () => {
    if (searchMode === "albums") return;
    libraryView.albumId = "";
    libraryView.albumName = "";
    setSearchMode("albums").catch((err) => setStatus(err.message, true));
  });
  searchModeSongsBtn.addEventListener("click", () => {
    if (searchMode === "songs") return;
    setSearchMode("songs").catch((err) => setStatus(err.message, true));
  });
  applySearchMode();
  confidenceEl.addEventListener("change", () => {
    closeLibraryFiltersAfterApply();
    loadSongs();
  });
  if (ratingFilterEl) {
    ratingFilterEl.addEventListener("change", () => {
      closeLibraryFiltersAfterApply();
      loadSongs();
    });
  }
  sortEl.addEventListener("change", () => {
    closeLibraryFiltersAfterApply();
    loadSongs();
  });
  $("columns-panel").addEventListener("change", onColumnToggle);

  outputSelect.addEventListener("change", async () => {
    const wasBrowser = lastOutput === "browser";
    const wasHouse = lastOutput === "up2stream";
    const nowHouse = outputIsRemote();
    const nowBrowser = !nowHouse;
    localStorage.setItem(OUTPUT_STORAGE_KEY, outputSelect.value);
    lastOutput = outputSelect.value;
    if (wasBrowser && nowHouse && playingId && !currentStation && !currentYoutube) {
      if (!selectedDeviceNames().length) {
        await applyOutputQuietly("browser");
        setStatus("Select at least one house location", true);
        syncOutputUi();
        return;
      }
      try {
        await handoffBrowserToHouse();
        syncOutputUi();
        await loadPlayerConfig();
        setStatus("Sent playback to house location(s)");
      } catch (err) {
        handoffSeekPending = null;
        handoffSeekApplying = false;
        await applyOutputQuietly("browser");
        const resume = resolvePlayingSong();
        if (resume?.id) {
          try {
            stopRemotePoll();
            player.src = `/api/media/${resume.id}`;
            showNowPlaying(resume);
            if (!isPaused) await player.play();
          } catch {
            /* handoff failed and could not restore browser audio */
          }
        }
        setStatus(err.message, true);
      }
      return;
    }
    if (wasHouse && nowBrowser && playingId && !currentStation && !currentYoutube) {
      try {
        await handoffHouseToBrowser();
        setStatus("Moved playback to this browser");
      } catch (err) {
        handoffBrowserPending = null;
        await applyOutputQuietly("up2stream");
        const resume = resolvePlayingSong();
        if (resume?.id) {
          try {
            await playOnDevice(resume);
          } catch {
            startRemotePoll();
          }
        }
        setStatus(err.message, true);
      }
      syncOutputUi();
      return;
    }
    const hadRadioOrYoutube =
      wasBrowser && nowHouse && Boolean(currentStation || currentYoutube);
    const leavingSpeakers = !outputIsRemote();
    await stopPlayback({ notifyDevice: true, ungroup: leavingSpeakers });
    if (hadRadioOrYoutube) {
      setStatus(
        "Switching output stops playback. Start again on House Location(s) if supported.",
        true
      );
    }
    syncOutputUi();
    if (outputIsRemote()) loadPlayerConfig();
  });

  async function persistSelection() {
    const ids = playerDevices.filter((d) => d.selected).map((d) => d.id);
    const data = await api("/api/player/selection", {
      method: "PUT",
      body: JSON.stringify({ ids }),
    });
    if (data.group_host_id) playerGroupHostId = data.group_host_id;
    syncOutputDest();
  }

  function paintDeviceVolume(id, volume) {
    const row = up2DevicesEl.querySelector(`[data-device-id="${id}"]`);
    if (!row) return;
    const slider = row.querySelector("[data-action='volume-device']");
    const label = row.querySelector(".device-vol");
    if (slider) slider.value = String(volume);
    if (label) label.textContent = String(volume);
  }

  function queueDeviceVolumeSave(id, volume) {
    const device = playerDevices.find((d) => d.id === id);
    if (device) device.volume = volume;
    paintDeviceVolume(id, volume);
    clearTimeout(volumeSaveTimers[id]);
    volumeSaveTimers[id] = setTimeout(() => {
      api("/api/player/volume", {
        method: "POST",
        body: JSON.stringify({ device_id: id, volume }),
      }).catch((err) => setStatus(err.message, true));
    }, 120);
  }

  function nudgeDeviceVolume(id, delta) {
    const device = playerDevices.find((d) => d.id === id);
    const current = device ? deviceVolume(device) : null;
    const row = up2DevicesEl.querySelector(`[data-device-id="${id}"]`);
    const slider = row && row.querySelector("[data-action='volume-device']");
    const from = current != null ? current : Number(slider && slider.value);
    if (!Number.isFinite(from)) return;
    const next = Math.max(0, Math.min(100, Math.round(from) + delta));
    queueDeviceVolumeSave(id, next);
  }

  function queueGroupVolumeSave() {
    clearTimeout(groupVolumeSaveTimer);
    groupVolumeSaveTimer = setTimeout(() => {
      const jobs = checkedDevices().map((device) => {
        const volume = deviceVolume(device);
        if (volume == null) return Promise.resolve();
        return api("/api/player/volume", {
          method: "POST",
          body: JSON.stringify({ device_id: device.id, volume }),
        });
      });
      Promise.all(jobs).catch((err) => setStatus(err.message, true));
    }, 120);
  }

  function releaseGroupVolumeDrag() {
    clearTimeout(groupVolumeDragTimer);
    groupVolumeDragTimer = setTimeout(() => {
      groupVolumeDragging = false;
    }, 400);
  }

  function onGroupVolumeInput() {
    const next = Number(groupVolumeSlider.value);
    if (!Number.isFinite(next)) return;
    if (!groupVolumePointer) {
      groupVolumeDragging = true;
      releaseGroupVolumeDrag();
    }
    if (groupVolumeAnchor == null) groupVolumeAnchor = next;
    const delta = next - groupVolumeAnchor;
    groupVolumeAnchor = next;
    groupVolumeValue.textContent = String(next);
    if (!delta) return;
    checkedDevices().forEach((device) => {
      const current = deviceVolume(device);
      if (current == null) return;
      const updated = Math.max(0, Math.min(100, current + delta));
      device.volume = updated;
      paintDeviceVolume(device.id, updated);
    });
    queueGroupVolumeSave();
  }

  groupVolumeSlider.addEventListener("pointerdown", (e) => {
    if (groupVolumeSlider.disabled) return;
    groupVolumePointer = true;
    groupVolumeDragging = true;
    clearTimeout(groupVolumeDragTimer);
    if (e.pointerId != null) groupVolumeSlider.setPointerCapture(e.pointerId);
  });
  groupVolumeSlider.addEventListener("pointerup", () => {
    groupVolumePointer = false;
    releaseGroupVolumeDrag();
  });
  groupVolumeSlider.addEventListener("pointercancel", () => {
    groupVolumePointer = false;
    releaseGroupVolumeDrag();
  });
  groupVolumeSlider.addEventListener("lostpointercapture", () => {
    if (!groupVolumePointer) return;
    groupVolumePointer = false;
    releaseGroupVolumeDrag();
  });
  groupVolumeSlider.addEventListener("input", onGroupVolumeInput);

  function nudgeGroupVolume(delta) {
    if (groupVolumeSlider.disabled) return;
    const current = Number(groupVolumeSlider.value);
    if (!Number.isFinite(current)) return;
    const next = Math.max(0, Math.min(100, Math.round(current) + delta));
    if (next === current) return;
    groupVolumeSlider.value = String(next);
    onGroupVolumeInput();
  }

  groupVolumeDown.addEventListener("click", () => nudgeGroupVolume(-1));
  groupVolumeUp.addEventListener("click", () => nudgeGroupVolume(1));

  up2DevicesEl.addEventListener("pointerdown", (e) => {
    const slider = e.target.closest("[data-action='volume-device']");
    if (!slider) return;
    const row = slider.closest("[data-device-id]");
    volumeDraggingId = row && row.dataset.deviceId;
  });
  up2DevicesEl.addEventListener("pointerup", () => {
    volumeDraggingId = null;
  });
  up2DevicesEl.addEventListener("pointercancel", () => {
    volumeDraggingId = null;
  });

  up2DevicesEl.addEventListener("toggle", (e) => {
    const details = e.target.closest("details.device-tone");
    if (!details || !up2DevicesEl.contains(details)) return;
    const row = details.closest("[data-device-id]");
    const id = row && row.dataset.deviceId;
    if (!id) return;
    if (details.open) toneOpenIds.add(id);
    else toneOpenIds.delete(id);
  }, true);

  up2DevicesEl.addEventListener("input", (e) => {
    const toneSlider = e.target.closest("[data-action='tone-device']");
    if (toneSlider) {
      const row = toneSlider.closest("[data-device-id]");
      const band = toneSlider.getAttribute("data-band");
      const value = Number(toneSlider.value);
      if (row && (band === "bass" || band === "treble") && Number.isFinite(value)) {
        queueDeviceToneSave(row.dataset.deviceId, band, value);
      }
      return;
    }
    const slider = e.target.closest("[data-action='volume-device']");
    if (!slider) return;
    const row = slider.closest("[data-device-id]");
    if (!row) return;
    const id = row.dataset.deviceId;
    const volume = Number(slider.value);
    if (!Number.isFinite(volume)) return;
    queueDeviceVolumeSave(id, volume);
  });

  up2DevicesEl.addEventListener("change", async (e) => {
    const selectBox = e.target.closest("[data-action='select-device']");
    if (selectBox) {
      const row = selectBox.closest("[data-device-id]");
      const device = playerDevices.find((d) => d.id === row.dataset.deviceId);
      if (device) device.selected = selectBox.checked;
      syncGroupVolume();
      try {
        await persistSelection();
        syncGroupVolume();
      } catch (err) {
        setStatus(err.message, true);
      }
    }
  });

  up2DevicesEl.addEventListener("submit", async (e) => {
    const form = e.target.closest("[data-action='save-device']");
    if (!form) return;
    e.preventDefault();
    const row = form.closest("[data-device-id]");
    const id = row && row.dataset.deviceId;
    const name = form.querySelector('[name="name"]').value.trim();
    const host = form.querySelector('[name="host"]').value.trim();
    const note = (form.querySelector('[name="note"]') || {}).value.trim() || "";
    const yamaha = Boolean(form.querySelector('[name="yamaha"]') && form.querySelector('[name="yamaha"]').checked);
    try {
      await api(`/api/player/devices/${id}`, {
        method: "PUT",
        body: JSON.stringify({ name, host, note, yamaha }),
      });
      editingDeviceId = null;
      await loadPlayerConfig();
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  function setDeviceAddOpen(open) {
    deviceAddForm.hidden = !open;
    deviceAddToggle.setAttribute("aria-expanded", open ? "true" : "false");
    syncDeviceHeaderButtons();
    if (!open) deviceAddForm.reset();
    else deviceAddForm.querySelector('[name="name"]').focus();
  }

  deviceAddToggle.addEventListener("click", () => setDeviceAddOpen(true));
  if (deviceReorderToggle) {
    deviceReorderToggle.addEventListener("click", () => setDeviceReorderMode(!deviceReorderMode));
  }
  $("device-add-cancel").addEventListener("click", () => setDeviceAddOpen(false));

  deviceAddForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = deviceAddForm.querySelector('[name="name"]').value.trim();
    const host = deviceAddForm.querySelector('[name="host"]').value.trim();
    const note = (deviceAddForm.querySelector('[name="note"]') || {}).value.trim() || "";
    const submit = deviceAddForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await api("/api/player/devices", {
        method: "POST",
        body: JSON.stringify({ name, host, note }),
      });
      setDeviceAddOpen(false);
      await loadPlayerConfig();
      setStatus(`Added ${name}`);
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  up2DevicesEl.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const row = btn.closest("[data-device-id]");
    const id = row && row.dataset.deviceId;
    const action = btn.dataset.action;
    const device = playerDevices.find((d) => d.id === id);
    try {
      if (action === "volume-nudge") {
        const delta = Number(btn.dataset.delta);
        if (id && Number.isFinite(delta)) nudgeDeviceVolume(id, delta);
      } else if (action === "tone-nudge") {
        const delta = Number(btn.dataset.delta);
        const band = btn.dataset.band;
        if (id && Number.isFinite(delta) && (band === "bass" || band === "treble")) {
          nudgeDeviceTone(id, band, delta);
        }
      } else if (action === "mute-device" && device) {
        const data = await api("/api/player/mute", {
          method: "POST",
          body: JSON.stringify({ device_id: id, mute: !device.mute }),
        });
        device.mute = Boolean(data.mute);
        renderDevices();
      } else if (action === "open-receiver") {
        openReceiverDialog();
      } else if (action === "move-device-up" && id) {
        await moveDevice(id, -1);
      } else if (action === "move-device-down" && id) {
        await moveDevice(id, 1);
      } else if (action === "edit-device") {
        editingDeviceId = id;
        renderDevices();
      } else if (action === "cancel-edit") {
        editingDeviceId = null;
        renderDevices();
      } else if (action === "remove-device") {
        if (!confirm(`Remove ${device ? device.name : "this device"}?`)) return;
        await api(`/api/player/devices/${id}`, { method: "DELETE" });
        editingDeviceId = null;
        await loadPlayerConfig();
      }
    } catch (err) {
      setStatus(err.message, true);
    }
  });

  async function loadPlayerConfig() {
    try {
      const data = await api("/api/player/devices");
      playerDevices = data.devices || [];
      playerGroupHostId = data.group_host_id || playerGroupHostId;
      syncDeviceHeaderButtons();
      renderDevices();
      if (outputIsRemote()) {
        const selected = playerDevices.filter((d) => d.selected);
        const unreachable = selected.filter((d) => d.reachable === false);
        const missing = data.group_missing || [];
        up2Hint.classList.toggle(
          "is-error",
          (selected.length > 0 && unreachable.length === selected.length) || Boolean(data.group_error)
        );
        if (!selected.length) {
          up2Hint.textContent = playerDevices.length
            ? "Check a speaker to send Play"
            : "Add a house location";
        } else if (unreachable.length === selected.length) {
          up2Hint.textContent = unreachable[0].error || "Device not reachable";
        } else if (selected.length > 1 && data.group_error) {
          up2Hint.textContent = data.group_error;
        } else if (selected.length > 1 && data.group_ready) {
          up2Hint.textContent = `Synced to ${data.group_host_name}`;
        } else if (selected.length > 1) {
          up2Hint.textContent = `Sync host: ${data.group_host_name || "speaker"}. Speakers join on Play.`;
        } else {
          up2Hint.textContent = `Ready: ${selected.map((d) => d.name).join(", ")}`;
        }
      }
    } catch (err) {
      if (outputIsRemote()) {
        up2Hint.classList.add("is-error");
        up2Hint.textContent = err.message;
      }
    }
  }

  function renderSoundProgram(data) {
    const on = (data.power || "").toLowerCase() === "on";
    const program = (data.program || "").toLowerCase();
    sound2ch.disabled = !on;
    sound7ch.disabled = !on;
    sound2ch.classList.toggle("is-active", on && program === SOUND_2CH.toLowerCase());
    sound7ch.classList.toggle("is-active", on && program === SOUND_7CH.toLowerCase());
  }

  function renderReceiverPower(data) {
    const on = (data.power || "").toLowerCase() === "on";
    receiverPower.disabled = false;
    receiverPower.dataset.power = on ? "on" : "off";
    receiverPower.textContent = on ? "Turn off" : "Turn on";
  }

  function renderReceiverVolume(data) {
    const on = (data.power || "").toLowerCase() === "on";
    const vol = Number(data.volume);
    const ready = Boolean(data.reachable) && on && Number.isFinite(vol);
    if (receiverVolumeSlider) {
      if (Number.isFinite(vol) && !receiverVolumeDragging) {
        receiverVolumeSlider.value = String(Math.round(vol));
        if (receiverVolumeValue) receiverVolumeValue.textContent = String(Math.round(vol));
      }
      receiverVolumeSlider.disabled = !ready;
    }
    if (receiverVolumeDown) receiverVolumeDown.disabled = !ready;
    if (receiverVolumeUp) receiverVolumeUp.disabled = !ready;
  }

  function queueReceiverVolumeSave(volume) {
    if (receiverVolumeValue) receiverVolumeValue.textContent = String(volume);
    clearTimeout(receiverVolumeTimer);
    receiverVolumeTimer = setTimeout(() => {
      api("/api/yamaha/volume", {
        method: "POST",
        body: JSON.stringify({ volume }),
      })
        .then(renderReceiver)
        .catch((err) => {
          if (!receiverHint) return;
          receiverHint.hidden = false;
          receiverHint.classList.add("is-error");
          receiverHint.textContent = err.message;
        });
    }, 120);
  }

  function openReceiverDialog() {
    if (receiverDialog && receiverDialog.showModal) receiverDialog.showModal();
    loadReceiver();
  }

  function renderReceiver(data) {
    const inputs = data.inputs || [];
    const current = data.input || "";
    receiverInput.replaceChildren();
    if (!data.reachable || !inputs.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Unavailable";
      receiverInput.appendChild(option);
      receiverInput.disabled = true;
      receiverPower.disabled = true;
      receiverPower.textContent = "Power";
      renderSoundProgram({ power: "standby", program: "" });
      renderReceiverVolume({ reachable: false, power: "standby" });
      receiverHint.hidden = false;
      receiverHint.classList.add("is-error");
      receiverHint.textContent = "Receiver not reachable";
      return;
    }
    for (const item of inputs) {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name || item.id;
      receiverInput.appendChild(option);
    }
    if (current && ![...receiverInput.options].some((option) => option.value === current)) {
      const option = document.createElement("option");
      option.value = current;
      option.textContent = current;
      receiverInput.appendChild(option);
    }
    receiverInput.value = current;
    receiverInput.disabled = false;
    renderReceiverPower(data);
    renderSoundProgram(data);
    renderReceiverVolume(data);
    receiverHint.hidden = true;
    receiverHint.textContent = "";
    receiverHint.classList.remove("is-error");
  }

  async function loadReceiver() {
    try {
      const data = await api("/api/yamaha");
      const target = (data.inputs || []).find((item) => (item.name || "").trim() === "4Stream");
      const poweredOn = (data.power || "").toLowerCase() === "on";
      if (poweredOn && target && data.input !== target.id) {
        renderReceiver(await api("/api/yamaha/input", {
          method: "POST",
          body: JSON.stringify({ input: target.id }),
        }));
        return;
      }
      renderReceiver(data);
      if (poweredOn && !target) {
        receiverHint.hidden = false;
        receiverHint.classList.add("is-error");
        receiverHint.textContent = "4Stream input was not found";
      }
    } catch (err) {
      receiverInput.disabled = true;
      receiverPower.disabled = true;
      renderSoundProgram({ power: "standby", program: "" });
      renderReceiverVolume({ reachable: false, power: "standby" });
      receiverHint.hidden = false;
      receiverHint.classList.add("is-error");
      receiverHint.textContent = err.message;
    }
  }

  const themeButton = $("btn-theme");

  function applyThemeLabel() {
    const dark = document.documentElement.dataset.theme === "dark";
    themeButton.textContent = dark ? "Light" : "Dark";
    themeButton.setAttribute("aria-pressed", dark ? "true" : "false");
  }

  applyThemeLabel();
  themeButton.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("coda-theme", next);
    applyThemeLabel();
  });

  const optionsMenu = $("options-menu");

  function closeOptionsMenu() {
    optionsMenu.open = false;
  }

  $("btn-rescan").addEventListener("click", closeOptionsMenu);

  $("btn-directions").addEventListener("click", () => {
    closeOptionsMenu();
    $("directions-dialog").showModal();
  });

  const SEEN_DIRECTIONS_KEY = "coda.seenDirections";
  const directionsDialog = $("directions-dialog");
  if (directionsDialog) {
    directionsDialog.addEventListener("close", () => {
      localStorage.setItem(SEEN_DIRECTIONS_KEY, "1");
    });
    if (!localStorage.getItem(SEEN_DIRECTIONS_KEY)) {
      directionsDialog.showModal();
    }
  }

  $("btn-library-stats").addEventListener("click", () => {
    closeOptionsMenu();
    $("stats-dialog").showModal();
    loadLibraryStats();
  });

  $("btn-database").addEventListener("click", () => {
    openDatabase();
  });

  $("db-tables").addEventListener("click", (e) => {
    const button = e.target.closest("[data-table]");
    if (!button || button.dataset.table === dbName) return;
    dbName = button.dataset.table;
    dbOffset = 0;
    resetDbSearch();
    renderDbTables();
    loadDbPage();
  });

  $("db-search").addEventListener("input", () => {
    clearTimeout(dbSearchTimer);
    dbSearchTimer = setTimeout(() => {
      dbQuery = $("db-search").value;
      dbOffset = 0;
      loadDbPage();
    }, 200);
  });

  $("db-prev").addEventListener("click", () => {
    dbOffset = Math.max(0, dbOffset - DB_PAGE);
    loadDbPage();
  });

  $("db-next").addEventListener("click", () => {
    dbOffset += DB_PAGE;
    loadDbPage();
  });

  document.addEventListener("click", (e) => {
    if (!optionsMenu.open || optionsMenu.contains(e.target)) return;
    closeOptionsMenu();
  });

  receiverPower.addEventListener("click", async () => {
    const turnOn = receiverPower.dataset.power !== "on";
    receiverPower.disabled = true;
    receiverHint.hidden = true;
    try {
      renderReceiver(await api("/api/yamaha/power", {
        method: "POST",
        body: JSON.stringify({ on: turnOn }),
      }));
    } catch (err) {
      receiverHint.hidden = false;
      receiverHint.classList.add("is-error");
      receiverHint.textContent = err.message;
      receiverPower.disabled = false;
    }
  });

  async function selectSoundProgram(program, button) {
    sound2ch.disabled = true;
    sound7ch.disabled = true;
    receiverHint.hidden = true;
    try {
      renderReceiver(await api("/api/yamaha/program", {
        method: "POST",
        body: JSON.stringify({ program }),
      }));
    } catch (err) {
      receiverHint.hidden = false;
      receiverHint.classList.add("is-error");
      receiverHint.textContent = err.message;
      button.disabled = false;
      if (button !== sound2ch) sound2ch.disabled = false;
      if (button !== sound7ch) sound7ch.disabled = false;
    }
  }

  sound2ch.addEventListener("click", () => {
    if (!sound2ch.classList.contains("is-active")) selectSoundProgram(SOUND_2CH, sound2ch);
  });
  sound7ch.addEventListener("click", () => {
    if (!sound7ch.classList.contains("is-active")) selectSoundProgram(SOUND_7CH, sound7ch);
  });

  if (receiverVolumeSlider) {
    receiverVolumeSlider.addEventListener("pointerdown", () => {
      receiverVolumeDragging = true;
    });
    const endReceiverDrag = () => {
      receiverVolumeDragging = false;
    };
    receiverVolumeSlider.addEventListener("pointerup", endReceiverDrag);
    receiverVolumeSlider.addEventListener("pointercancel", endReceiverDrag);
    receiverVolumeSlider.addEventListener("input", () => {
      const volume = Number(receiverVolumeSlider.value);
      if (!Number.isFinite(volume)) return;
      queueReceiverVolumeSave(volume);
    });
  }
  function nudgeReceiverVolume(delta) {
    if (!receiverVolumeSlider || receiverVolumeSlider.disabled) return;
    const next = Math.max(0, Math.min(100, Math.round(Number(receiverVolumeSlider.value) + delta)));
    receiverVolumeSlider.value = String(next);
    queueReceiverVolumeSave(next);
  }
  if (receiverVolumeDown) receiverVolumeDown.addEventListener("click", () => nudgeReceiverVolume(-1));
  if (receiverVolumeUp) receiverVolumeUp.addEventListener("click", () => nudgeReceiverVolume(1));

  receiverInput.addEventListener("change", async () => {
    const code = receiverInput.value;
    if (!code) return;
    receiverInput.disabled = true;
    receiverHint.hidden = true;
    try {
      renderReceiver(await api("/api/yamaha/input", {
        method: "POST",
        body: JSON.stringify({ input: code }),
      }));
      closeOptionsMenu();
    } catch (err) {
      receiverHint.hidden = false;
      receiverHint.classList.add("is-error");
      receiverHint.textContent = err.message;
      receiverInput.disabled = false;
    }
  });

  const savedOutput = localStorage.getItem(OUTPUT_STORAGE_KEY);
  outputSelect.value = savedOutput === "up2stream" ? "up2stream" : "browser";
  lastOutput = outputSelect.value;
  syncOutputUi();
  initSourceTabs();
  loadPlayerConfig();
  loadReceiver();

  renderColumnsPanel();
  applyColumnVisibility();
  const radioSearchForm = $("radio-search-form");
  const radioSearchInput = $("radio-search");
  const radioStatus = $("radio-status");
  const radioResults = $("radio-results");
  const radioFavorites = $("radio-favorites");
  let radioHits = [];
  let radioSaved = [];

  function stationDetail(station) {
    const bits = [station.country, station.codec, station.tags].filter(Boolean);
    if (station.hls) bits.push("HLS");
    return bits.join(" · ");
  }

  function stationRow(station, { saved = false } = {}) {
    const playing = currentStation && currentStation.stream_url === station.stream_url;
    const id = saved ? station.id : station.stationuuid || "";
    return `
      <div class="radio-row${playing ? " is-playing" : ""}" data-radio-id="${escapeHtml(id)}" data-radio-saved="${saved ? "1" : "0"}">
        <div class="radio-meta">
          <strong>${escapeHtml(station.name)}</strong>
          <span>${escapeHtml(stationDetail(station))}</span>
        </div>
        <div class="radio-actions">
          <button type="button" class="btn tiny" data-radio-action="play">Play</button>
          ${saved
            ? `<button type="button" class="btn tiny" data-radio-action="remove">Remove</button>`
            : `<button type="button" class="btn tiny" data-radio-action="save">Save</button>`}
        </div>
      </div>`;
  }

  function renderRadio() {
    radioFavorites.innerHTML = radioSaved.length
      ? radioSaved.map((station) => stationRow(station, { saved: true })).join("")
      : `<p class="device-host">No saved stations.</p>`;
    radioResults.innerHTML = radioHits.map((station) => stationRow(station)).join("");
  }

  function stationFromRow(row) {
    const id = row.dataset.radioId;
    if (row.dataset.radioSaved === "1") {
      return radioSaved.find((station) => station.id === id);
    }
    return radioHits.find((station) => (station.stationuuid || "") === id);
  }

  function showRadioStatus(message, isError = false) {
    radioStatus.hidden = !message;
    radioStatus.textContent = message || "";
    radioStatus.classList.toggle("is-error", isError);
  }

  async function loadRadioFavorites() {
    const data = await api("/api/radio/favorites");
    radioSaved = data.stations || [];
    renderRadio();
  }

  const toBuyList = $("to-buy");
  const toBuySection = $("to-buy-section");
  const toBuyToggle = $("btn-to-buy-toggle");
  let toBuy = [];
  let toBuyExpanded = false;

  function applyToBuyCollapsed() {
    if (!toBuySection || !toBuyToggle) return;
    toBuySection.classList.toggle("is-collapsed", !toBuyExpanded);
    toBuyToggle.setAttribute("aria-expanded", toBuyExpanded ? "true" : "false");
    toBuyToggle.textContent = toBuyExpanded ? "−" : "+";
    toBuyToggle.title = toBuyExpanded ? "Hide to buy list" : "Show to buy list";
    toBuyToggle.setAttribute(
      "aria-label",
      toBuyExpanded ? "Hide to buy list" : "Show to buy list"
    );
  }

  function renderToBuy() {
    if (!toBuyList) return;
    toBuyList.innerHTML = toBuy.length
      ? toBuy.map((item) => `
        <div class="radio-row" data-buy-id="${escapeHtml(item.id)}">
          <div class="radio-meta">
            <strong>${escapeHtml(item.artist)} — ${escapeHtml(item.title)}</strong>
            <span>${escapeHtml(item.station || "")}</span>
          </div>
          <div class="radio-actions">
            <button type="button" class="btn tiny" data-buy-action="remove">Remove</button>
          </div>
        </div>`).join("")
      : `<p class="device-host">No songs to buy.</p>`;
  }

  async function loadToBuy() {
    const data = await api("/api/library/to-buy");
    toBuy = data.items || [];
    renderToBuy();
  }

  if (nowBoxLookup) {
    nowBoxLookup.addEventListener("click", async () => {
      const query = radioNowQuery;
      if (!query || !query.artist || !query.title) return;
      nowBoxLookup.disabled = true;
      try {
        const data = await api("/api/radio/library-check", {
          method: "POST",
          body: JSON.stringify(query),
        });
        if (data.found) {
          showOwnPrompt("You Own This Track", { tone: "owned" });
        } else {
          const buyArtist = data.buy_artist || query.artist;
          const buyTitle = data.buy_title || query.title;
          radioNowQuery = { ...query, artist: buyArtist, title: buyTitle };
          const named = buyTitle && buyTitle !== query.title ? `\n${buyArtist} — ${buyTitle}` : "";
          showOwnPrompt(`You Don't Own This Track, Add it to buy list?${named}`, { ask: true, tone: "missing" });
        }
      } catch (err) {
        showOwnPrompt(err.message, { tone: "missing" });
      } finally {
        nowBoxLookup.disabled = false;
      }
    });
  }

  if (nowBoxOwnAdd) {
    nowBoxOwnAdd.addEventListener("click", async () => {
      const query = radioNowQuery;
      if (!query || !query.artist || !query.title) return;
      nowBoxOwnAdd.disabled = true;
      try {
        const data = await api("/api/radio/library-check", {
          method: "POST",
          body: JSON.stringify({ ...query, add: true }),
        });
        if (data.found) {
          showOwnPrompt("You Own This Track", { tone: "owned" });
        } else if (data.added) {
          const item = data.item || {};
          const line = [item.artist, item.title].filter(Boolean).join(" — ");
          showOwnPrompt(line ? `Added to the buy list\n${line}` : "Added to the buy list", { tone: "missing" });
          await loadToBuy();
        } else {
          showOwnPrompt("Already on the buy list", { tone: "missing" });
        }
      } catch (err) {
        showOwnPrompt(err.message, { tone: "missing" });
      } finally {
        nowBoxOwnAdd.disabled = false;
      }
    });
  }

  const nowBoxOwnDismiss = $("now-box-own-dismiss");
  if (nowBoxOwnDismiss) {
    nowBoxOwnDismiss.addEventListener("click", () => clearOwnPrompt());
  }

  if (toBuyToggle) {
    toBuyToggle.addEventListener("click", () => {
      toBuyExpanded = !toBuyExpanded;
      applyToBuyCollapsed();
    });
    applyToBuyCollapsed();
  }

  if (toBuyList) {
    toBuyList.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-buy-action='remove']");
      if (!btn) return;
      const row = btn.closest("[data-buy-id]");
      const id = row && row.dataset.buyId;
      if (!id) return;
      try {
        await api(`/api/library/to-buy/${encodeURIComponent(id)}`, { method: "DELETE" });
        await loadToBuy();
      } catch (err) {
        setStatus(err.message, true);
      }
    });
  }

  let radioNowTimer = null;
  let radioNowToken = 0;
  let radioNowKey = "";

  function stopRadioNowPlaying() {
    radioNowToken += 1;
    radioNowKey = "";
    if (radioNowTimer) {
      clearTimeout(radioNowTimer);
      radioNowTimer = null;
    }
  }

  function emptyNowArt() {
    return `<span class="art art-now art-empty" aria-hidden="true"></span>`;
  }

  function applyRadioNowPlaying(station, data) {
    if (!currentStation || currentStation.stream_url !== station.stream_url) return;
    const track = data && data.track;
    if (!track || (!track.artist && !track.title)) return;
    const key = String(track.performance_id || `${track.artist}|${track.title}`);
    if (key === radioNowKey) return;
    radioNowKey = key;
    clearOwnPrompt();
    const queryArtist = track.query_artist || track.artist || "";
    const queryTitle = track.query_title || track.title || "";
    radioNowQuery = queryArtist && queryTitle
      ? { artist: queryArtist, title: queryTitle, station: station.name || "" }
      : null;
    renderNowPlayingBox({
      title: track.title || station.name || "",
      album: track.album || "",
      year: track.year,
      artist: track.artist || "",
      kicker: station.name || "Now Playing",
      lookup: Boolean(radioNowQuery),
      artHtml: track.art
        ? `<img class="art art-now" alt="" src="${escapeHtml(track.art)}" />`
        : emptyNowArt(),
    });
    saveNowPlaying();
    const line = [track.artist, track.title].filter(Boolean).join(" — ");
    if (line) setStatus(line);
  }

  function startRadioNowPlaying(station) {
    stopRadioNowPlaying();
    const token = radioNowToken;
    const tick = async () => {
      if (token !== radioNowToken || !currentStation || currentStation.stream_url !== station.stream_url) return;
      let again = false;
      try {
        const data = await api(`/api/radio/now-playing?stream_url=${encodeURIComponent(station.stream_url)}`);
        if (token !== radioNowToken || !currentStation || currentStation.stream_url !== station.stream_url) return;
        if (data && data.available) {
          again = true;
          applyRadioNowPlaying(station, data);
        }
      } catch {
        again = true;
      }
      if (again && token === radioNowToken && currentStation && currentStation.stream_url === station.stream_url) {
        radioNowTimer = setTimeout(tick, 25000);
      }
    };
    tick();
  }

  async function playStation(station) {
    if (!station) return;
    if (
      !(await ensureOutputChosen({
        houseDisabled: Boolean(station.hls),
        houseReason: "This station can only play on this device",
      }))
    ) {
      return;
    }
    if (station.hls && outputIsRemote()) {
      setStatus("This station uses HLS and cannot play on the speakers", true);
      return;
    }
    await stopPlayback({ notifyDevice: outputIsRemote() });
    const data = await api("/api/radio/play", {
      method: "POST",
      body: JSON.stringify({
        name: station.name,
        stream_url: station.stream_url,
        stationuuid: station.stationuuid || null,
        output: outputIsRemote() ? "up2stream" : "browser",
        hls: Boolean(station.hls),
      }),
    });
    currentStation = station;
    playingId = null;
    isPaused = false;
    setNowPlayingLabel(station.name);
    renderNowPlayingBox({
      title: station.name || "",
      kicker: station.name || "Now Playing",
      artHtml: emptyNowArt(),
    });
    playerBar.hidden = false;
    scrubber.disabled = true;
    timeElapsed.textContent = "LIVE";
    timeDuration.textContent = "";
    syncPauseButton();
    renderRadio();
    saveNowPlaying();
    if (!outputIsRemote()) {
      player.src = data.stream_url;
      await player.play();
    }
    startRadioNowPlaying(station);
  }

  radioSearchForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = radioSearchInput.value.trim();
    if (!q) return;
    showRadioStatus("Searching…");
    try {
      const data = await api(`/api/radio/search?q=${encodeURIComponent(q)}`);
      radioHits = data.stations || [];
      renderRadio();
      showRadioStatus(radioHits.length ? "" : "No stations found");
    } catch (err) {
      showRadioStatus(err.message, true);
    }
  });

  async function onRadioClick(e) {
    const btn = e.target.closest("[data-radio-action]");
    if (!btn) return;
    const row = btn.closest("[data-radio-id]");
    const station = row && stationFromRow(row);
    if (!station) return;
    try {
      if (btn.dataset.radioAction === "play") {
        await playStation(station);
      } else if (btn.dataset.radioAction === "save") {
        await api("/api/radio/favorites", {
          method: "POST",
          body: JSON.stringify(station),
        });
        await loadRadioFavorites();
        setStatus(`Saved ${station.name}`);
      } else if (btn.dataset.radioAction === "remove") {
        await api(`/api/radio/favorites/${encodeURIComponent(station.id)}`, { method: "DELETE" });
        await loadRadioFavorites();
      }
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  radioResults.addEventListener("click", onRadioClick);
  radioFavorites.addEventListener("click", onRadioClick);

  const youtubeSearchForm = $("youtube-search-form");
  const youtubeSearchInput = $("youtube-search");
  const youtubeResults = $("youtube-results");
  const youtubeForm = $("youtube-form");
  const youtubeUrl = $("youtube-url");
  const youtubeStatus = $("youtube-status");
  let youtubeHits = [];

  function showYoutubeStatus(message, isError = false) {
    youtubeStatus.hidden = !message;
    youtubeStatus.textContent = message || "";
    youtubeStatus.classList.toggle("is-error", isError);
  }

  function showYoutubeNowPlaying(video, { paused = false } = {}) {
    const label = video.channel ? `${video.channel} — ${video.title}` : video.title;
    setNowPlayingLabel(label);
    const videoId = String(video.id || "").replace(/[^A-Za-z0-9_-]/g, "");
    renderNowPlayingBox({
      title: video.title || "",
      artist: video.channel || "",
      artHtml: videoId
        ? `<img class="art art-now" alt="" src="https://i.ytimg.com/vi/${videoId}/hqdefault.jpg" />`
        : `<span class="art art-now art-empty" aria-hidden="true"></span>`,
    });
    playerBar.hidden = false;
    playingId = null;
    isPaused = paused;
    scrubbing = false;
    resetScrubber();
    if (video.duration_secs) {
      remoteDurationSecs = video.duration_secs;
      scrubber.max = String(video.duration_secs);
      timeDuration.textContent = formatTime(video.duration_secs);
    }
    syncPauseButton();
    if (libraryTableMode === "tracks") renderRows();
    renderQueue();
    renderRadio();
    renderYoutubeResults();
    saveNowPlaying();
  }

  function youtubeDetail(video) {
    const bits = [video.channel, video.duration_secs ? formatTime(video.duration_secs) : ""].filter(
      Boolean
    );
    return bits.join(" · ");
  }

  function youtubeRow(video) {
    const playing = currentYoutube && currentYoutube.id === video.id;
    const thumb = video.id
      ? `https://i.ytimg.com/vi/${String(video.id).replace(/[^A-Za-z0-9_-]/g, "")}/hqdefault.jpg`
      : "";
    return `
      <div class="radio-row youtube-result${playing ? " is-playing" : ""}" data-youtube-id="${escapeHtml(video.id)}">
        ${thumb ? `<img class="youtube-thumb" alt="" src="${escapeHtml(thumb)}" />` : ""}
        <div class="radio-meta">
          <strong>${escapeHtml(video.title || "YouTube")}</strong>
          <span>${escapeHtml(youtubeDetail(video))}</span>
        </div>
        <div class="radio-actions">
          <button type="button" class="btn tiny" data-youtube-action="play">Play</button>
        </div>
      </div>`;
  }

  function renderYoutubeResults() {
    if (!youtubeResults) return;
    youtubeResults.innerHTML = youtubeHits.length
      ? youtubeHits.map((video) => youtubeRow(video)).join("")
      : "";
  }

  function youtubeFromRow(row) {
    const id = row.dataset.youtubeId;
    return youtubeHits.find((video) => video.id === id);
  }

  async function playYoutube(url, { videoId = "" } = {}) {
    if (!(await ensureOutputChosen())) return;
    if (outputIsRemote() && !selectedDeviceNames().length) {
      showYoutubeStatus("Select at least one house location", true);
      return;
    }
    const playBtn = $("youtube-play");
    if (playBtn) playBtn.disabled = true;
    showYoutubeStatus("Preparing…");
    if (outputIsRemote() && selectedDeviceNames().length > 1) {
      up2Hint.classList.remove("is-error");
      up2Hint.textContent = "Joining speakers…";
    }
    try {
      await stopPlayback({ notifyDevice: outputIsRemote() });
      const epoch = playbackEpoch;
      const playBody = {
        output: outputIsRemote() ? "up2stream" : "browser",
        media_base_url: window.location.origin,
      };
      const id = String(videoId || "").replace(/[^A-Za-z0-9_-]/g, "");
      if (id) playBody.video_id = id;
      else playBody.url = url;
      const data = await api("/api/youtube/play", {
        method: "POST",
        body: JSON.stringify(playBody),
      });
      if (epoch !== playbackEpoch) {
        showYoutubeStatus("");
        return;
      }
      currentYoutube = {
        id: data.id,
        title: data.title,
        channel: data.channel || "",
        duration_secs: data.duration_secs,
        speakerStream: Boolean(data.speaker_stream),
        streamStart: 0,
        url: url || `https://www.youtube.com/watch?v=${encodeURIComponent(data.id)}`,
      };
      currentStation = null;
      showYoutubeNowPlaying(currentYoutube);
      if (outputIsRemote()) {
        ignoreRemoteStopUntil = Date.now() + (currentYoutube.speakerStream ? 15000 : 4000);
        remotePlayStartedAt = Date.now();
        up2Hint.classList.remove("is-error");
        up2Hint.textContent = "Waiting for speaker to fetch the track…";
        startRemotePoll();
      } else {
        stopRemotePoll();
        player.src = data.media_path;
        await player.play();
      }
      showYoutubeStatus("");
    } catch (err) {
      showYoutubeStatus(err.message, true);
      setStatus(err.message, true);
    } finally {
      if (playBtn) playBtn.disabled = false;
    }
  }

  const youtubeSearchClearBtn = $("btn-youtube-search-clear");

  function applyYoutubeSearchClear() {
    if (youtubeSearchClearBtn && youtubeSearchInput) {
      youtubeSearchClearBtn.hidden = !youtubeSearchInput.value;
    }
  }

  function clearYoutubeSearch() {
    if (youtubeSearchInput) youtubeSearchInput.value = "";
    youtubeHits = [];
    renderYoutubeResults();
    showYoutubeStatus("");
    applyYoutubeSearchClear();
    if (youtubeSearchInput) youtubeSearchInput.focus();
  }

  if (youtubeSearchInput) {
    youtubeSearchInput.addEventListener("input", applyYoutubeSearchClear);
    applyYoutubeSearchClear();
  }

  if (youtubeSearchClearBtn) {
    youtubeSearchClearBtn.addEventListener("click", clearYoutubeSearch);
  }

  if (youtubeSearchForm) {
    youtubeSearchForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = youtubeSearchInput.value.trim();
      if (!q) return;
      showYoutubeStatus("Searching…");
      try {
        const data = await api(`/api/youtube/search?q=${encodeURIComponent(q)}`);
        youtubeHits = data.videos || [];
        renderYoutubeResults();
        showYoutubeStatus(youtubeHits.length ? "" : "No videos found");
      } catch (err) {
        showYoutubeStatus(err.message, true);
      }
    });
  }

  async function onYoutubeClick(e) {
    const btn = e.target.closest("[data-youtube-action]");
    if (!btn || btn.dataset.youtubeAction !== "play") return;
    const row = btn.closest("[data-youtube-id]");
    const video = row && youtubeFromRow(row);
    if (!video) return;
    try {
      await playYoutube("", { videoId: video.id });
    } catch (err) {
      showYoutubeStatus(err.message, true);
      setStatus(err.message, true);
    }
  }

  if (youtubeResults) youtubeResults.addEventListener("click", onYoutubeClick);

  youtubeForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const url = youtubeUrl.value.trim();
    if (!url) return;
    playYoutube(url).catch((err) => {
      showYoutubeStatus(err.message, true);
      setStatus(err.message, true);
    });
  });

  function restoreLibraryNowPlaying(saved) {
    if (saved.songId) {
      const idx = queue.findIndex((item) => item.id === saved.songId);
      if (idx >= 0 && idx !== queueIndex) {
        queueIndex = idx;
        saveQueue();
      } else if (idx >= 0) {
        queueIndex = idx;
      }
    }
    if (queueIndex < 0 || queueIndex >= queue.length) return false;
    const song = songFromQueueItem(queue[queueIndex]);
    if (saved.duration_secs && !song.duration_secs) song.duration_secs = saved.duration_secs;
    queueActivated = true;
    showNowPlaying(song, { paused: true });
    return true;
  }

  function restoreRadioNowPlaying(saved) {
    const station = saved.station;
    if (!station || !station.stream_url) return false;
    currentStation = station;
    playingId = null;
    isPaused = true;
    const card = saved.card || {};
    if (card.lookup && card.artist && card.title) {
      radioNowQuery = { artist: card.artist, title: card.title, station: station.name || "" };
    }
    renderNowPlayingBox({
      title: card.title || station.name || "",
      album: card.album || "",
      year: card.year || "",
      artist: card.artist || "",
      kicker: card.kicker || station.name || "Now Playing",
      lookup: Boolean(card.lookup),
      artHtml: card.art
        ? `<img class="art art-now" alt="" src="${escapeHtml(card.art)}" />`
        : emptyNowArt(),
    });
    playerBar.hidden = false;
    scrubber.disabled = true;
    timeElapsed.textContent = "LIVE";
    timeDuration.textContent = "";
    syncPauseButton();
    renderRadio();
    placePlayerBar();
    return true;
  }

  function restoreYoutubeNowPlaying(saved) {
    const video = saved.video;
    if (!video || !video.id) return false;
    currentYoutube = video;
    currentStation = null;
    showYoutubeNowPlaying(video, { paused: true });
    return true;
  }

  async function reattachRemotePlayback() {
    let data;
    try {
      data = await api("/api/player/playback");
    } catch {
      return;
    }
    const status = String(data.status || "stop").toLowerCase();
    const songId = data.song_id || "";
    const remaining = Array.isArray(data.queue) ? data.queue.filter(Boolean) : [];
    const live = status === "play" || status === "pause" || status === "loading" || status === "load";
    if (songId) {
      if (typeof stopRadioNowPlaying === "function") stopRadioNowPlaying();
      currentStation = null;
      currentYoutube = null;
      await selectHouseOutputQuietly();
      await adoptHouseQueue(songId, remaining, data.queue_items);
      if (!playingId && !songId) return;
      isPaused = status !== "play";
      ignoreRemoteStopUntil = Date.now() + 4000;
      remotePlayStartedAt = Date.now();
      startRemotePoll();
      syncPauseButton();
      updateRowPlayButtons();
      return;
    }
    if (!outputIsRemote()) return;
    if (currentStation || currentYoutube) {
      if (!live) return;
      isPaused = status !== "play";
      ignoreRemoteStopUntil = Date.now() + 4000;
      remotePlayStartedAt = Date.now();
      if (currentStation) {
        if (!isPaused) startRadioNowPlaying(currentStation);
      } else {
        startRemotePoll();
      }
      syncPauseButton();
      updateRowPlayButtons();
      return;
    }
    if (!live) return;
    isPaused = status !== "play";
    ignoreRemoteStopUntil = Date.now() + 4000;
    remotePlayStartedAt = Date.now();
    startRemotePoll();
    syncPauseButton();
    updateRowPlayButtons();
  }

  function restoreSession() {
    const saved = loadNowPlaying();
    let restored = false;
    if (saved) {
      if (saved.kind === "radio") restored = restoreRadioNowPlaying(saved);
      else if (saved.kind === "youtube") restored = restoreYoutubeNowPlaying(saved);
      else restored = restoreLibraryNowPlaying(saved);
    }
    if (!restored && queue.length) {
      playerBar.hidden = false;
      placePlayerBar();
    }
    reattachRemotePlayback().catch(() => {});
  }

  function bindPlayerDock() {
    const sync = () => syncPlayerDock();
    [nowBox, playerBar, queuePanel].forEach((el) => {
      if (!el) return;
      const mo = new MutationObserver(sync);
      mo.observe(el, { attributes: true, attributeFilter: ["hidden", "class"] });
    });
    if (typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(sync);
      if (playerDock) ro.observe(playerDock);
      if (nowBox) ro.observe(nowBox);
      if (playerBar) ro.observe(playerBar);
      if (queuePanel) ro.observe(queuePanel);
    }
    const mql = window.matchMedia(DOCK_QUERY);
    if (mql.addEventListener) mql.addEventListener("change", sync);
    else mql.addListener(sync);
    window.addEventListener("orientationchange", sync);
    const toggleDock = () => setPlayerDockCollapsed(!playerDockCollapsed);
    if (dockToggle) dockToggle.addEventListener("click", toggleDock);
    if (dockToggleBar) dockToggleBar.addEventListener("click", toggleDock);
    const outputBar = $("output-bar");
    if (outputBar) {
      outputBar.addEventListener("toggle", () => {
        if (outputBar.open && document.documentElement.classList.contains("player-docked")) {
          setPlayerDockCollapsed(true);
        }
      });
    }
    sync();
  }

  window.addEventListener("pagehide", flushQueueKeepalive);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") flushQueueKeepalive();
  });

  void (async () => {
    await loadQueueFromServer();
    renderQueue();
    bindPlayerDock();
    restoreSession();
    loadRadioFavorites().catch((err) => showRadioStatus(err.message, true));
    loadToBuy().catch((err) => showRadioStatus(err.message, true));
    loadSongs();
  })();
})();
