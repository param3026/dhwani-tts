const sourceText = document.querySelector('#sourceText');
const cleanedText = document.querySelector('#cleanedText');
const cleanedWrap = document.querySelector('#cleanedWrap');
const fileInput = document.querySelector('#fileInput');
const uploadZone = document.querySelector('#uploadZone');
const wordCount = document.querySelector('#wordCount');
const languageSelect = document.querySelector('#language');
const genderSelect = document.querySelector('#gender');
const artistSelect = document.querySelector('#artist');
const audioPlayer = document.querySelector('#audioPlayer');
const seekBar = document.querySelector('#seekBar');

const el = (id) => document.querySelector(id);

function showError(message) {
  el('#errorMessage').textContent = message;
  bootstrap.Toast.getOrCreateInstance(el('#errorToast')).show();
}

function formatTime(seconds) {
  if (!Number.isFinite(seconds)) return '0:00';
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.floor(seconds % 60);
  return `${minutes}:${String(remainder).padStart(2, '0')}`;
}

function updateWordCount(text) {
  const count = text.trim() ? text.trim().split(/\s+/).length : 0;
  wordCount.textContent = `${count} word${count === 1 ? '' : 's'}`;
}

sourceText.addEventListener('input', () => updateWordCount(sourceText.value));
cleanedText.addEventListener('input', () => updateWordCount(cleanedText.value));

// ─── Voices ───
async function loadVoices() {
  const response = await fetch('/api/voices');
  if (!response.ok) throw new Error('Could not load local voices');
  const data = await response.json();
  window.voiceCatalog = data.voices;
  updateArtists();
}

function updateArtists() {
  const language = languageSelect.value;
  const gender = genderSelect.value;
  const artists = window.voiceCatalog.filter((voice) => {
    const languageMatches = voice.language.toLowerCase() === language;
    const genderMatches = gender === 'any' || voice.gender === 'any' || voice.gender === gender;
    return languageMatches && genderMatches;
  });

  artistSelect.innerHTML = '<option value="">Recommended</option>';
  artists.forEach((voice) => {
    artistSelect.insertAdjacentHTML('beforeend', `<option value="${voice.artist}">${voice.artist}</option>`);
  });
}

languageSelect.addEventListener('change', updateArtists);
genderSelect.addEventListener('change', updateArtists);

// ─── File upload ───
fileInput.addEventListener('change', async () => {
  if (!fileInput.files.length) return;
  await uploadFile(fileInput.files[0]);
  fileInput.value = '';
});

async function uploadFile(file) {
  const form = new FormData();
  form.append('file', file);
  el('#uploadLabelText').textContent = 'Uploading...';

  try {
    const response = await fetch('/api/upload', { method: 'POST', body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not read file');
    sourceText.value = data.text;
    cleanedText.value = data.cleanedText;
    cleanedWrap.hidden = false;
    updateWordCount(data.cleanedText);
    el('#uploadLabelText').textContent = file.name;
  } catch (error) {
    showError(error.message);
    el('#uploadLabelText').textContent = 'Choose a text file';
  }
}

['dragenter', 'dragover'].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.add('dragging');
  });
});
['dragleave', 'drop'].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.remove('dragging');
  });
});
uploadZone.addEventListener('drop', (event) => {
  const file = event.dataTransfer.files[0];
  if (file) uploadFile(file);
});

// ─── Clean text ───
el('#cleanButton').addEventListener('click', async () => {
  if (!sourceText.value.trim()) {
    showError('Paste or upload text first');
    sourceText.focus();
    return;
  }

  el('#cleanButton').disabled = true;
  el('#cleanButton').innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i>Cleaning...';

  try {
    const response = await fetch('/api/clean', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: sourceText.value }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not clean text');
    cleanedText.value = data.cleanedText;
    cleanedWrap.hidden = false;
    updateWordCount(data.cleanedText);
    bootstrap.Collapse.getOrCreateInstance(el('#sourceContent')).hide();
  } catch (error) {
    showError(error.message);
  } finally {
    el('#cleanButton').disabled = false;
    el('#cleanButton').innerHTML = '<i class="fa-solid fa-broom me-2"></i>Clean text';
  }
});

el('#copyCleaned').addEventListener('click', async () => {
  await navigator.clipboard.writeText(cleanedText.value);
  el('#copyCleaned').innerHTML = '<i class="fa-solid fa-check"></i>';
  setTimeout(() => (el('#copyCleaned').innerHTML = '<i class="fa-regular fa-copy"></i>'), 1200);
});

// ─── Range slider labels ───
const rangeBindings = [
  ['#speed', '#speedOut', (value) => `${Number(value).toFixed(2)}×`],
  ['#pause', '#pauseOut', (value) => `${Number(value).toFixed(2)} s`],
  ['#volume', '#volumeOut', (value) => `${Math.round(Number(value) * 100)}%`],
];
rangeBindings.forEach(([rangeId, outputId, formatter]) => {
  const range = el(rangeId);
  const output = el(outputId);
  range.addEventListener('input', () => (output.textContent = formatter(range.value)));
});

// ─── Generate ───
el('#generateButton').addEventListener('click', async () => {
  const text = cleanedText.value.trim() || sourceText.value.trim();
  if (!text) {
    showError('Paste or upload text first');
    sourceText.focus();
    return;
  }

  const payload = {
    text,
    language: languageSelect.value,
    gender: genderSelect.value,
    artist: artistSelect.value,
    speed: Number(el('#speed').value),
    noiseScale: Number(el('#noiseScale').value),
    noiseW: Number(el('#noiseW').value),
    volume: Number(el('#volume').value),
    normalize: el('#normalize').checked,
    pause: Number(el('#pause').value),
    maxChars: Number(el('#maxChars').value),
    format: el('#format').value,
    mp3Bitrate: el('#mp3Bitrate').value,
  };

  // Stop any currently playing audio and reset the player
  audioPlayer.pause();
  audioPlayer.src = '';
  seekBar.value = 0;
  seekBar.style.setProperty('--seek-pct', '0%');
  el('#timeLabel').textContent = '0:00 / 0:00';
  updatePlayPauseIcon();

  el('#generateButton').disabled = true;
  el('#generateButton').innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i>Generating';
  el('#progressCard').hidden = false;
  el('#playerCard').hidden = true;
  updateProgress(2, 'Preparing local synthesis...');

  try {
    const response = await fetch('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not start synthesis');
    pollProgress(data.jobId);
  } catch (error) {
    el('#progressCard').hidden = true;
    showError(error.message);
    resetGenerateButton();
  }
});

function resetGenerateButton() {
  el('#generateButton').disabled = false;
  el('#generateButton').innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i>Generate audio';
}

function updateProgress(percent, message) {
  percent = Math.max(0, Math.min(100, Number(percent) || 0));
  el('#progressPercent').textContent = `${percent}%`;
  el('#progressMessage').textContent = message;
  el('#progressBar').style.width = `${percent}%`;
  el('#progressBar').parentElement.setAttribute('aria-valuenow', String(percent));
}

async function pollProgress(jobId) {
  const timer = window.setInterval(async () => {
    try {
      const response = await fetch(`/api/progress/${jobId}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not read progress');

      updateProgress(data.progress, data.message);

      if (data.status === 'complete') {
        window.clearInterval(timer);
        el('#progressCard').hidden = true;
        resetGenerateButton();
        el('#playerCard').hidden = false;
        el('#downloadButton').href = data.downloadUrl;
        el('#downloadButton').download = data.filename;
        el('#durationLabel').textContent = `${data.duration} seconds`;
        el('#speedBadge').textContent = `${Number(el('#speed').value).toFixed(1)}×`;
        audioPlayer.src = data.downloadUrl.replace('/api/download/', '/api/audio/');
        audioPlayer.load();
        bootstrap.Collapse.getOrCreateInstance(el('#voiceContent')).hide();
      } else if (data.status === 'error') {
        window.clearInterval(timer);
        el('#progressCard').hidden = true;
        resetGenerateButton();
        showError(data.message);
      }
    } catch (error) {
      window.clearInterval(timer);
      el('#progressCard').hidden = true;
      resetGenerateButton();
      showError(error.message);
    }
  }, 500);
}

// ─── Player controls ───
function updatePlayPauseIcon() {
  const btn = el('#playPauseBtn');
  const icon = btn.querySelector('i');
  if (audioPlayer.paused) {
    icon.className = 'fa-solid fa-play';
    btn.setAttribute('aria-label', 'Play');
  } else {
    icon.className = 'fa-solid fa-pause';
    btn.setAttribute('aria-label', 'Pause');
  }
}

el('#playPauseBtn').addEventListener('click', () => {
  if (audioPlayer.paused) {
    audioPlayer.play();
  } else {
    audioPlayer.pause();
  }
});

el('#rewindBtn').addEventListener('click', () => {
  audioPlayer.currentTime = Math.max(0, audioPlayer.currentTime - 10);
});

el('#stopButton').addEventListener('click', () => {
  audioPlayer.pause();
  audioPlayer.currentTime = 0;
  seekBar.value = 0;
  seekBar.style.setProperty('--seek-pct', '0%');
  updatePlayPauseIcon();
});

audioPlayer.addEventListener('play', updatePlayPauseIcon);
audioPlayer.addEventListener('pause', updatePlayPauseIcon);
audioPlayer.addEventListener('ended', () => {
  seekBar.value = 0;
  seekBar.style.setProperty('--seek-pct', '0%');
  updatePlayPauseIcon();
});

audioPlayer.addEventListener('loadedmetadata', () => {
  el('#timeLabel').textContent = `0:00 / ${formatTime(audioPlayer.duration)}`;
});

audioPlayer.addEventListener('timeupdate', () => {
  const pct = audioPlayer.duration ? (audioPlayer.currentTime / audioPlayer.duration) * 100 : 0;
  seekBar.value = pct;
  seekBar.style.setProperty('--seek-pct', `${pct}%`);
  el('#timeLabel').textContent = `${formatTime(audioPlayer.currentTime)} / ${formatTime(audioPlayer.duration)}`;
});

seekBar.addEventListener('input', () => {
  if (audioPlayer.duration) {
    audioPlayer.currentTime = (Number(seekBar.value) / 100) * audioPlayer.duration;
    seekBar.style.setProperty('--seek-pct', `${seekBar.value}%`);
  }
});

// ─── Collapse toggles ───
function setupCollapseToggle(toggleId, contentId) {
  const toggle = el(toggleId);
  const content = el(contentId);
  if (!toggle || !content) return;

  content.addEventListener('shown.bs.collapse', () => {
    toggle.innerHTML = '<i class="fa-solid fa-chevron-up" aria-hidden="true"></i>';
    toggle.title = 'Minimize';
  });
  content.addEventListener('hidden.bs.collapse', () => {
    toggle.innerHTML = '<i class="fa-solid fa-chevron-down" aria-hidden="true"></i>';
    toggle.title = 'Maximize';
  });
}

setupCollapseToggle('#sourceToggle', '#sourceContent');
setupCollapseToggle('#voiceToggle', '#voiceContent');

loadVoices().catch((error) => showError(error.message));
