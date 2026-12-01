(() => {
  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('fileInput');
  const dialRing = document.getElementById('dialRing');
  const dialStage = document.getElementById('dialStage');
  const coreTitle = document.getElementById('coreTitle');
  const coreSub = document.getElementById('coreSub');
  const srcExtLabel = document.getElementById('srcExtLabel');
  const dstExtLabel = document.getElementById('dstExtLabel');
  const formatSlider = document.getElementById('formatSlider');
  const prevFmtBtn = document.getElementById('prevFmtBtn');
  const nextFmtBtn = document.getElementById('nextFmtBtn');
  const convertBtn = document.getElementById('convertBtn');
  const saveBtn = document.getElementById('saveBtn');
  const microLog = document.getElementById('microLog');
  const statusText = document.getElementById('statusText');
  const catStrip = document.getElementById('catStrip');
  const pinBtn = document.getElementById('pinBtn');
  const minBtn = document.getElementById('minBtn');
  const closeBtn = document.getElementById('closeBtn');

  let formatRegistry = { categories: {}, extension_to_category: {} };
  let activeCat = 'auto';
  let currentFile = null;
  let currentLocalPath = null;
  let currentFileName = '';
  let currentSrcExt = '';
  let availableFormats = ['jpg', 'webp', 'gif', 'png', 'pdf', 'docx', 'mp3', 'mp4', 'zip', '7z', 'json', 'xml'];
  let selectedIndex = 1; // default .webp
  let resultUrl = null;
  let lastBlob = null;
  let lastOutName = '';

  function setLog(msg, cls = '') {
    microLog.textContent = msg;
    microLog.className = `micro-log ${cls}`;
  }

  function getExt(filename) {
    const parts = filename.split('.');
    if (parts.length < 2) return '';
    let ext = parts.pop().toLowerCase();
    if (ext === 'tif') ext = 'tiff';
    return ext;
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function computeFormats() {
    if (activeCat !== 'auto' && formatRegistry.categories[activeCat]) {
      const list = formatRegistry.categories[activeCat].targets || [];
      availableFormats = list.filter((f) => f !== currentSrcExt);
    } else if (currentSrcExt) {
      const cat = formatRegistry.extension_to_category[currentSrcExt];
      if (cat && formatRegistry.categories[cat]) {
        const base = formatRegistry.categories[cat].targets.filter((t) => t !== currentSrcExt);
        for (const arch of ['zip', '7z']) {
          if (arch !== currentSrcExt && !base.includes(arch)) base.push(arch);
        }
        availableFormats = base;
      } else {
        availableFormats = ['txt', 'json', 'zip', '7z'];
      }
    } else {
      availableFormats = ['jpg', 'webp', 'gif', 'png', 'pdf', 'docx', 'mp3', 'mp4', 'zip', '7z', 'json', 'xml'];
    }

    if (selectedIndex >= availableFormats.length) selectedIndex = 0;
    renderDial();
  }

  function renderDial() {
    dialRing.innerHTML = '';
    const count = availableFormats.length;
    if (!count) return;

    const radius = 112; // distance from center of 260px ring
    const stepAngle = 360 / count;
    const rotationOffset = -selectedIndex * stepAngle;
    dialRing.style.transform = `rotate(${rotationOffset}deg)`;

    availableFormats.forEach((fmt, idx) => {
      const angleDeg = idx * stepAngle - 90; // 0 index at top (-90deg)
      const angleRad = (angleDeg * Math.PI) / 180;
      const x = Math.cos(angleRad) * radius;
      const y = Math.sin(angleRad) * radius;

      const node = document.createElement('button');
      node.type = 'button';
      node.className = `dial-node ${idx === selectedIndex ? 'active' : ''}`;
      node.textContent = fmt.toUpperCase();
      // Counter-rotate label so text stays upright!
      node.style.transform = `translate(${x}px, ${y}px) rotate(${-rotationOffset}deg) ${idx === selectedIndex ? 'scale(1.12)' : ''}`;
      node.addEventListener('click', (e) => {
        e.stopPropagation();
        selectIndex(idx);
      });
      dialRing.appendChild(node);
    });

    formatSlider.max = String(Math.max(0, count - 1));
    formatSlider.value = String(selectedIndex);
    dstExtLabel.textContent = `.${availableFormats[selectedIndex].toUpperCase()}`;
  }

  function selectIndex(idx) {
    const count = availableFormats.length;
    if (!count) return;
    selectedIndex = ((idx % count) + count) % count;
    saveBtn.classList.add('hidden');
    renderDial();
  }

  function getAllowedCategories(srcExt) {
    if (!srcExt) return null; // null = all allowed
    const primary = formatRegistry.extension_to_category[srcExt];
    const allowed = new Set(['auto', 'archive']);
    if (primary) allowed.add(primary);
    // Cross-compatible categories
    if (primary === 'video') allowed.add('audio');
    if (primary === 'document') allowed.add('data');
    if (primary === 'data') allowed.add('document');
    if (primary === 'code') {
      allowed.add('document');
      allowed.add('data');
    }
    return allowed;
  }

  function updateCategoryStates() {
    const allowed = getAllowedCategories(currentSrcExt);
    document.querySelectorAll('.cat-pill').forEach((btn) => {
      const cat = btn.dataset.cat;
      const isAllowed = !allowed || allowed.has(cat);
      btn.disabled = !isAllowed;
      btn.classList.toggle('disabled', !isAllowed);
    });
  }

  function _applyLoadedMeta(name, size) {
    currentFileName = name;
    currentSrcExt = getExt(name);
    dropzone.classList.add('has-file');
    coreTitle.textContent = name;
    coreSub.textContent = `${(currentSrcExt || 'BIN').toUpperCase()} • ${formatBytes(size)}`;
    srcExtLabel.textContent = `.${(currentSrcExt || 'BIN').toUpperCase()}`;
    convertBtn.disabled = false;
    saveBtn.classList.add('hidden');

    if (resultUrl) {
      URL.revokeObjectURL(resultUrl);
      resultUrl = null;
    }

    activeCat = 'auto';
    document.querySelectorAll('.cat-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.cat === 'auto');
    });
    updateCategoryStates();
    computeFormats();
    setLog(`[LOADED] ${name} — showing supported formats`);
  }

  function loadFile(file) {
    if (!file) return;
    currentFile = file;
    currentLocalPath = null;
    _applyLoadedMeta(file.name, file.size);
  }

  function loadLocalPath(path, name, size) {
    currentFile = null;
    currentLocalPath = path;
    _applyLoadedMeta(name, size);
  }

  async function convertNow() {
    if ((!currentFile && !currentLocalPath) || !availableFormats.length) return;
    const targetFmt = availableFormats[selectedIndex];
    convertBtn.disabled = true;
    convertBtn.textContent = 'WORKING...';
    saveBtn.classList.add('hidden');
    setLog(`[TRANSMUTING] -> .${targetFmt.toUpperCase()}...`, 'work');

    const form = new FormData();
    let endpoint = '/api/convert';
    if (currentLocalPath) {
      endpoint = '/api/convert-local';
      form.append('file_path', currentLocalPath);
    } else {
      form.append('file', currentFile);
    }
    form.append('target_format', targetFmt);

    try {
      const res = await fetch(endpoint, { method: 'POST', body: form });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
          const j = await res.json();
          msg = j.detail || msg;
        } catch (_) {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const timeMs = res.headers.get('X-Conversion-Time-Ms') || '?';
      const outSize = Number(res.headers.get('X-Output-Size') || blob.size);
      const stem = currentFileName.replace(/\.[^/.]+$/, '') || 'converted';
      const outName = `${stem}.${targetFmt}`;

      if (resultUrl) URL.revokeObjectURL(resultUrl);
      resultUrl = URL.createObjectURL(blob);
      lastBlob = blob;
      lastOutName = outName;
      saveBtn.href = resultUrl;
      saveBtn.download = outName;
      saveBtn.classList.remove('hidden');
      setLog(`[DONE] ${outName} (${formatBytes(outSize)} • ${timeMs}ms)`, 'ok');
    } catch (err) {
      setLog(`[ERR] ${err.message}`, 'err');
    } finally {
      convertBtn.disabled = false;
      convertBtn.textContent = '⚡ TRANSMUTE';
    }
  }

  // Events
  // Prevent WebView2 / browser from ever navigating away on accidental file drop anywhere in window
  window.addEventListener('dragover', (e) => {
    e.preventDefault();
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
    if (e.dataTransfer?.files?.[0]) loadFile(e.dataTransfer.files[0]);
  });

  dropzone.addEventListener('click', () => {
    fileInput.click();
  });
  dropzone.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') fileInput.click();
  });
  fileInput.addEventListener('change', (e) => {
    if (e.target.files?.[0]) loadFile(e.target.files[0]);
    fileInput.value = '';
  });

  ['dragenter', 'dragover'].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add('drag-over');
    });
  });
  ['dragleave', 'drop'].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.remove('drag-over');
    });
  });
  dropzone.addEventListener('drop', (e) => {
    if (e.dataTransfer?.files?.[0]) loadFile(e.dataTransfer.files[0]);
  });

  // Mouse wheel on dial spins formats
  dialStage.addEventListener('wheel', (e) => {
    e.preventDefault();
    selectIndex(selectedIndex + (e.deltaY > 0 ? 1 : -1));
  }, { passive: false });

  prevFmtBtn.addEventListener('click', () => selectIndex(selectedIndex - 1));
  nextFmtBtn.addEventListener('click', () => selectIndex(selectedIndex + 1));
  formatSlider.addEventListener('input', (e) => selectIndex(Number(e.target.value)));
  convertBtn.addEventListener('click', convertNow);

  // Theme & Text Size Preferences + External Links
  function applyTheme(theme) {
    document.body.classList.remove('theme-cyan', 'theme-crimson', 'theme-matrix', 'theme-gold');
    if (theme && theme !== 'cyan') document.body.classList.add(`theme-${theme}`);
    document.querySelectorAll('.theme-dot').forEach((d) => {
      d.classList.toggle('active', d.dataset.theme === theme);
    });
    localStorage.setItem('cc_theme', theme);
  }

  function applyTextSize(size) {
    document.body.classList.remove('size-sm', 'size-md', 'size-lg');
    document.body.classList.add(`size-${size}`);
    document.querySelectorAll('.size-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.size === size);
    });
    localStorage.setItem('cc_size', size);
  }

  document.querySelectorAll('.theme-dot').forEach((dot) => {
    dot.addEventListener('click', () => applyTheme(dot.dataset.theme || 'cyan'));
  });

  document.querySelectorAll('.size-btn').forEach((btn) => {
    btn.addEventListener('click', () => applyTextSize(btn.dataset.size || 'md'));
  });

  document.querySelectorAll('.ext-link').forEach((link) => {
    link.addEventListener('click', (e) => {
      const url = link.dataset.url || link.href;
      if (window.pywebview?.api?.open_url) {
        e.preventDefault();
        window.pywebview.api.open_url(url);
      }
    });
  });

  applyTheme(localStorage.getItem('cc_theme') || 'cyan');
  applyTextSize(localStorage.getItem('cc_size') || 'md');

  pinBtn?.addEventListener('click', async () => {
    if (window.pywebview?.api?.toggle_top) {
      const pinned = await window.pywebview.api.toggle_top();
      pinBtn.classList.toggle('active', Boolean(pinned));
    }
  });

  minBtn?.addEventListener('click', () => {
    window.pywebview?.api?.minimize?.();
  });

  closeBtn?.addEventListener('click', () => {
    window.pywebview?.api?.close?.();
  });

  catStrip.addEventListener('click', (e) => {
    const btn = e.target.closest('.cat-pill');
    if (!btn || btn.disabled) return;
    activeCat = btn.dataset.cat || 'auto';
    document.querySelectorAll('.cat-pill').forEach((p) => p.classList.remove('active'));
    btn.classList.add('active');
    computeFormats();
  });

  async function init() {
    try {
      const [hRes, fRes] = await Promise.all([fetch('/api/health'), fetch('/api/formats')]);
      const health = await hRes.json();
      formatRegistry = await fRes.json();
      statusText.textContent = health.status || 'ONLINE';
      computeFormats();
    } catch (err) {
      statusText.textContent = 'OFFLINE';
      setLog('[ERR] Backend unreachable', 'err');
      renderDial();
    }
  }

  init();
})();
