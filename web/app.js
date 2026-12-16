(() => {
  'use strict';

  const MAX_PTS = 2500;
  let encyclopedia = { species: [], encounters: [] };
  let speciesFilter = { size: 'ALL', behavior: 'ALL' };
  const clipCache = new Map();
  const reconCache = new Map();
  let specimenViewers = [];
  let specimenVisibilityObserver = null;

  // Active inline 3D viewer state
  let openEncounterId = null;
  let currentClip = null;
  let clipFrameIdx = 0;
  let isPlaying = true;
  let isLooping = true;
  let playbackSpeed = 1.0;
  let lastTickTime = 0;
  let cameraMode = 'bev';

  // Three.js objects (single shared WebGL context, zoom strictly blocked)
  let scene, camera, renderer, controls;
  let pointCloud, pointGeo, positionsArr, colorsArr;
  let corridorMesh, anomaloidGroup, anomaloidBoxMesh, anomaloidEdges;
  let trailLine, trailGeo;
  let trailCoords = [];
  let isThreeReady = false;
  let scrollObserver = null;

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function showToast(msg) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.remove('show'), 2800);
  }

  function getSpecies(speciesId) {
    return encyclopedia.species.find((s) => s.id === speciesId) || {
      id: speciesId,
      name: 'Unclassified Anomaloid',
      scientific_name: 'Anomaloides incertus',
      accent_color: '#00e5ff',
      threat_level: 'MEDIUM',
    };
  }

  function hexToRgbNorm(hex) {
    const clean = (hex || '#00e5ff').replace('#', '');
    const num = parseInt(clean.length === 3 ? clean.split('').map((c) => c + c).join('') : clean, 16);
    return [((num >> 16) & 255) / 255, ((num >> 8) & 255) / 255, (num & 255) / 255];
  }

  const LOCAL_OVERLAY_KEY = 'anomaloids_local_overlay_v1';
  let isStaticMode = false;

  function loadLocalOverlay() {
    try {
      return JSON.parse(localStorage.getItem(LOCAL_OVERLAY_KEY) || '{"species":[],"encounters":[],"patches":{}}');
    } catch {
      return { species: [], encounters: [], patches: {} };
    }
  }

  function saveLocalOverlay(ov) {
    try {
      localStorage.setItem(LOCAL_OVERLAY_KEY, JSON.stringify(ov));
    } catch { /* ignore quota */ }
  }

  function applyLocalOverlay(baseData) {
    const ov = loadLocalOverlay();
    const species = [...(baseData.species || []), ...(ov.species || [])];
    const encounters = [...(ov.encounters || []), ...(baseData.encounters || [])].map((e) => {
      const p = ov.patches && ov.patches[e.id];
      return p ? { ...e, ...p } : e;
    });
    return { ...baseData, species, encounters, total_encounters: encounters.length };
  }

  async function fetchClipCached(clipPath) {
    if (!clipPath) return null;
    const relPath = clipPath.replace(/^\/+/, '');
    if (clipCache.has(relPath)) return clipCache.get(relPath);
    const res = await fetch(relPath);
    if (!res.ok) return null;
    const data = await res.json();
    clipCache.set(relPath, data);
    return data;
  }

  // =========================================================================
  // DATA LOADING & PAGE RENDERING
  // =========================================================================
  async function loadEncyclopedia() {
    let data = null;
    try {
      const apiRes = await fetch('api/encyclopedia');
      if (apiRes.ok) {
        data = await apiRes.json();
        isStaticMode = false;
      }
    } catch { /* static fallback */ }

    if (!data) {
      const staticRes = await fetch('data/encyclopedia.json');
      if (!staticRes.ok) throw new Error('Failed to load encyclopedia');
      data = applyLocalOverlay(await staticRes.json());
      isStaticMode = true;
    }

    encyclopedia = data;

    parkSharedViewer();
    renderHeaderKPIs();
    renderDossierBanner();
    populateSpeciesSelects();
    renderEncyclopediaContent();
  }

  function renderHeaderKPIs() {
    $('#kpi-species').textContent = encyclopedia.species.length;
    $('#kpi-encounters').textContent = encyclopedia.encounters.length;
    const minAcc = encyclopedia.encounters.reduce((m, e) => Math.min(m, e.min_acc_ms2 || 0), 0);
    const maxStop = encyclopedia.encounters.reduce((m, e) => Math.max(m, e.stop_duration_s || 0), 0);
    $('#kpi-max-decel').textContent = `${minAcc.toFixed(2)} m/s²`;
    $('#kpi-max-stop').textContent = `${maxStop.toFixed(1)} s`;
  }

  function renderDossierBanner() {
    const banner = $('#dossier-banner');
    if (!banner) return;
    const ov = encyclopedia.dossier_overview || {
      classification: 'FIELD RESEARCH DOSSIER // PROVISIONAL TAXONOMY',
      title: 'The Anomaloid Phenomenon — Unclassified Point-Cloud Intrusions',
      summary: 'Fragmented 10 Hz LiDAR encounters logged from autonomous shuttle deployments.',
      methodology_note: 'Hypotheses are provisional and derived from sparse sensor telemetry.',
    };
    banner.innerHTML = `
      <div class="dossier-stamp-row">
        <span class="dossier-stamp">${ov.classification}</span>
        <span class="badge badge-MEDIUM">${encyclopedia.encounters.length} CASE FILES ARCHIVED</span>
      </div>
      <div class="dossier-title">${ov.title}</div>
      <p class="dossier-summary">${ov.summary}</p>
      <div class="dossier-methodology">METHODOLOGY: ${ov.methodology_note}</div>
    `;
  }

  function populateSpeciesSelects() {
    const opts = encyclopedia.species
      .map((s) => `<option value="${s.id}">${s.name} (${s.size_class} • ${s.behavior_class})</option>`)
      .join('');
    $('#le-species').innerHTML = opts;
  }

  function getFilteredSpecies() {
    return encyclopedia.species.filter((sp) => {
      if (speciesFilter.size !== 'ALL' && !sp.size_class.toLowerCase().includes(speciesFilter.size.toLowerCase())) {
        return false;
      }
      if (speciesFilter.behavior !== 'ALL' && !sp.behavior_class.toLowerCase().includes(speciesFilter.behavior.toLowerCase())) {
        return false;
      }
      return true;
    });
  }

  function renderEncyclopediaContent() {
    parkSharedViewer();
    disposeSpecimen3DViewers();
    const filteredSpecies = getFilteredSpecies();
    renderTOC(filteredSpecies);
    renderPreviewGrid(filteredSpecies);
    renderScrollableEntries(filteredSpecies);
    setupScrollSpy();
    drawAllSpecimenPreviews(filteredSpecies);
    initSpecimen3DViewers(filteredSpecies);
  }

  function toRoman(num) {
    const map = [
      [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I'],
    ];
    let n = num;
    let out = '';
    for (const [val, sym] of map) {
      while (n >= val) { out += sym; n -= val; }
    }
    return out || String(num);
  }

  function renderTOC(speciesList) {
    const toc = $('#toc-species-list');
    toc.innerHTML = speciesList.map((sp, idx) => {
      const count = encyclopedia.encounters.filter((e) => e.species_id === sp.id).length;
      const roman = toRoman(idx + 1);
      return `
        <a class="toc-link" href="#entry-${sp.id}" data-toc-id="entry-${sp.id}">
          <span class="toc-num">${roman}.</span>
          <span class="status-dot" style="background:${sp.accent_color}"></span>
          <span class="toc-name">${sp.name}</span>
          <span class="toc-count">${count}</span>
        </a>
      `;
    }).join('');
  }

  function renderPreviewGrid(speciesList) {
    const grid = $('#preview-grid');
    if (speciesList.length === 0) {
      grid.innerHTML = `<div class="dossier-block">No cataloged entries match the active index filters.</div>`;
      return;
    }

    grid.innerHTML = speciesList.map((sp, idx) => {
      const count = encyclopedia.encounters.filter((e) => e.species_id === sp.id).length;
      const color = sp.accent_color || '#2c4a70';
      const roman = toRoman(idx + 1);
      return `
        <a class="preview-card" href="#entry-${sp.id}" style="--species-color:${color}">
          <div class="preview-canvas-wrap">
            <canvas class="preview-canvas" data-specimen-canvas="${sp.id}" width="320" height="200"></canvas>
            <span class="preview-code-tag">PLATE ${roman} • ${sp.dossier_code || 'ANM'}</span>
          </div>
          <div class="preview-body">
            <div class="preview-name">
              <span class="status-dot" style="background:${color}"></span>
              ${sp.name}
            </div>
            <div class="preview-sci">${sp.scientific_name || ''}</div>
            <div class="preview-traits">${sp.size_class} • ${sp.behavior_class} • ${count} sighting${count === 1 ? '' : 's'}</div>
          </div>
        </a>
      `;
    }).join('');
  }

  function renderScrollableEntries(speciesList) {
    const container = $('#entries-container');
    if (speciesList.length === 0) {
      container.innerHTML = '';
      return;
    }

    const speciesOptionsHtml = encyclopedia.species
      .map((s) => `<option value="${s.id}">${s.name}</option>`)
      .join('');

    container.innerHTML = speciesList.map((sp, idx) => {
      const color = sp.accent_color || '#2c4a70';
      const roman = toRoman(idx + 1);
      const encs = encyclopedia.encounters.filter((e) => e.species_id === sp.id);
      const flagship = encs.find((e) => e.clip_path) || encs[0];

      return `
        <article class="encyclopedia-entry" id="entry-${sp.id}" style="--species-color:${color}">
          <header class="entry-header">
            <div>
              <div class="entry-meta-line">
                <span class="entry-file-code">ENTRY ${roman} — ${sp.dossier_code || 'FILE-ANM'}</span>
                <span>•</span>
                <span>Evidentiary Status: ${sp.confidence_level || 'PROVISIONAL'}</span>
              </div>
              <h2 class="entry-title">
                <span class="status-dot" style="width:11px; height:11px; background:${color}"></span>
                ${sp.name}
              </h2>
              <div class="entry-sci">${sp.scientific_name || ''}</div>
              <div class="trait-pills">
                <span class="trait-pill">Morphology: ${sp.size_class}</span>
                <span class="trait-pill">Velocity: ${sp.speed_class}</span>
                <span class="trait-pill">Behavior: ${sp.behavior_class}</span>
                <span class="trait-pill">${encs.length} Documented Sighting${encs.length === 1 ? '' : 's'}</span>
              </div>
            </div>
            <span class="badge badge-${sp.threat_level || 'MEDIUM'}">ASSESSED RISK: ${sp.threat_level || 'MEDIUM'}</span>
          </header>

          <div class="entry-body-grid">
            <figure class="specimen-plate">
              <div class="specimen-3d-stage" data-recon-stage="${sp.id}">
                <span class="specimen-3d-badge">3D RECONSTRUCTION</span>
                <span class="specimen-3d-hint">Drag to rotate • Zoom locked</span>
              </div>
              <div class="specimen-plate-controls" data-recon-controls="${sp.id}">
                <button type="button" class="plate-btn active" data-recon-mode="both">Solid + Cloud</button>
                <button type="button" class="plate-btn" data-recon-mode="points">Points</button>
                <button type="button" class="plate-btn" data-recon-mode="shell">Shell</button>
                <button type="button" class="plate-btn active" data-recon-spin="toggle">Spin: ON</button>
              </div>
              <figcaption class="specimen-plate-caption">
                <strong>Plate ${roman} — <em>${sp.scientific_name || sp.name}</em></strong>
                <span data-recon-caption="${sp.id}">${flagship ? `Multi-frame 3D reconstruction (${flagship.id})` : 'Awaiting point-cloud capture'}</span>
              </figcaption>
            </figure>

            <div class="dossier-prose">
              <p class="entry-lead">${sp.description || sp.tagline || ''}</p>
              <div class="dossier-tri-grid">
                <div class="dossier-block">
                  <div class="dossier-block-label">Behavioral Hypothesis</div>
                  <p>${sp.behavior_hypothesis || 'Insufficient encounters to form a behavioral hypothesis.'}</p>
                </div>
                <div class="dossier-block">
                  <div class="dossier-block-label">Proposed Origin</div>
                  <p>${sp.origin_hypothesis || 'Origin remains unconfirmed from fragmented LiDAR returns.'}</p>
                </div>
                <div class="dossier-block">
                  <div class="dossier-block-label">Risk &amp; Operational Guidance</div>
                  <p>${sp.threat_assessment || 'Monitor and archive further encounters.'}</p>
                </div>
              </div>
              ${sp.field_notes ? `<div class="field-note-quote"><strong>Archivist's Note:</strong> ${sp.field_notes}</div>` : ''}
            </div>
          </div>

          <section class="encounters-block">
            <div class="encounters-block-head">
              <span class="encounters-block-title">Documented Field Encounters (${encs.length})</span>
              <span class="brand-sub">Anonymised telemetry record, field account, pointcloud-only ROS bag, and observation plate</span>
            </div>

            <div class="encounter-rows">
              ${encs.length === 0 ? `<div class="brand-sub">No sightings have been archived under this entry.</div>` : encs.map((enc) => {
                const m = enc.metrics || {};
                const hasClip = Boolean(enc.clip_path);
                const hasBag = Boolean(enc.bag_path);
                return `
                  <div class="encounter-row-card" id="enc-card-${enc.id}" data-enc-card="${enc.id}">
                    <div class="encounter-row-main">
                      <!-- TELEMETRY RECORD -->
                      <div>
                        <div class="enc-col-label">Telemetry Record</div>
                        <div class="enc-id-line">
                          <span>${enc.id}</span>
                          <span class="badge badge-${enc.severity}">${enc.severity}</span>
                          <span class="enc-data-pill">${enc.trigger_type}</span>
                        </div>
                        <div class="enc-row-title">${enc.title}</div>
                        <div class="enc-data-pills">
                          <span class="enc-data-pill alert">Peak ${enc.min_acc_ms2.toFixed(2)} m/s²</span>
                          <span class="enc-data-pill">${enc.v_before_kmh.toFixed(1)} → ${enc.v_after_kmh.toFixed(1)} km/h</span>
                          ${enc.stop_duration_s > 0 ? `<span class="enc-data-pill alert">Hold ${enc.stop_duration_s.toFixed(1)}s</span>` : ''}
                          ${m.avg_lx ? `<span class="enc-data-pill">${m.avg_lx}×${m.avg_wy}×${m.avg_hz} m</span>` : ''}
                          <span class="enc-data-pill">${(m.world_speed_kmh || 0).toFixed(1)} km/h cloud</span>
                          ${m.max_pts ? `<span class="enc-data-pill">${m.max_pts} pts</span>` : ''}
                        </div>
                      </div>

                      <!-- FIELD ACCOUNT -->
                      <div>
                        <div class="enc-col-label">Field Account</div>
                        <p class="enc-details-text">${enc.field_notes || 'No narrative notes recorded.'}</p>
                        <div class="enc-data-pills">
                          <span class="enc-data-pill">Observed: ${enc.behavior_class}</span>
                          <span class="enc-data-pill">Clip: ${enc.clip_duration_s || enc.duration_s || 0}s (${enc.clip_frame_count || 0} frames)</span>
                        </div>
                      </div>

                      <!-- ARCHIVE SECTOR & ROS BAG -->
                      <div>
                        <div class="enc-col-label">Archive &amp; ROS Bag</div>
                        <div class="enc-location-box">
                          <strong>${enc.sector || 'Anonymised Sector'}</strong>
                          <span class="enc-location-sub">PointCloud2 only (/points_raw)</span>
                          ${hasBag
                            ? `<a class="btn btn-sm" style="margin-top:4px; width:fit-content; text-decoration:none;" href="${enc.bag_path.replace(/^\/+/, '')}" download="${enc.id}.bag">Download ${enc.id}.bag</a>`
                            : `<span class="enc-location-sub">No ROS bag attached</span>`
                          }
                        </div>
                      </div>

                      <!-- OBSERVATION PLATE & EDIT -->
                      <div class="enc-actions-col">
                        ${hasClip
                          ? `<button type="button" class="btn btn-sm btn-primary" data-toggle-viewer="${enc.id}">Inspect Observation</button>`
                          : `<span class="brand-sub">No LiDAR plate</span>`
                        }
                        <button type="button" class="btn btn-sm" data-toggle-edit="${enc.id}">Edit Record</button>
                      </div>
                    </div>

                    <!-- INLINE EDIT DRAWER -->
                    <div class="enc-edit-drawer" id="edit-drawer-${enc.id}">
                      <form class="form-grid" data-reclassify-form="${enc.id}">
                        <div class="field">
                          <label>Assigned Entry</label>
                          <select name="species_id">${speciesOptionsHtml}</select>
                        </div>
                        <div class="field">
                          <label>Observed Behavior</label>
                          <select name="behavior_class">
                            <option value="Stays">Stays</option>
                            <option value="Flees Away">Flees Away</option>
                            <option value="Crosses">Crosses</option>
                            <option value="Crosses Slowly">Crosses Slowly</option>
                            <option value="Sweeps Past">Sweeps Past</option>
                            <option value="Vanishes (Phantom)">Vanishes (Phantom)</option>
                          </select>
                        </div>
                        <div class="field full">
                          <label>Field Account &amp; Notes</label>
                          <textarea name="field_notes" rows="2">${enc.field_notes || ''}</textarea>
                        </div>
                        <div class="field full" style="align-items:flex-end;">
                          <button type="submit" class="btn btn-sm btn-primary">Save Record</button>
                        </div>
                      </form>
                    </div>

                    <!-- INLINE 3D OBSERVATION PLATE SLOT -->
                    <div class="enc-viewer-slot" id="viewer-slot-${enc.id}"></div>
                  </div>
                `;
              }).join('')}
            </div>
          </section>
        </article>
      `;
    }).join('');

    // Initialize select values + bind encounter row controls
    encyclopedia.encounters.forEach((enc) => {
      const form = document.querySelector(`[data-reclassify-form="${enc.id}"]`);
      if (form) {
        form.elements.species_id.value = enc.species_id;
        form.elements.behavior_class.value = enc.behavior_class;
        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          const payload = {
            species_id: form.elements.species_id.value,
            behavior_class: form.elements.behavior_class.value,
            field_notes: form.elements.field_notes.value,
          };
          if (!isStaticMode) {
            try {
              const res = await fetch(`api/encounters/${enc.id}`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
              });
              if (res.ok) {
                showToast(`Updated ${enc.id} dossier record.`);
                await loadEncyclopedia();
                return;
              }
            } catch { /* fallback to localStorage */ }
          }
          const ov = loadLocalOverlay();
          ov.patches[enc.id] = { ...(ov.patches[enc.id] || {}), ...payload };
          saveLocalOverlay(ov);
          showToast(`Updated ${enc.id} locally in your browser.`);
          await loadEncyclopedia();
        });
      }
    });

    $$('[data-toggle-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('data-toggle-edit');
        const drawer = $(`#edit-drawer-${id}`);
        if (drawer) drawer.classList.toggle('open');
      });
    });

    $$('[data-toggle-viewer]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('data-toggle-viewer');
        if (openEncounterId === id) {
          parkSharedViewer();
        } else {
          openInlineViewer(id);
        }
      });
    });
  }

  // =========================================================================
  // 2D CANVAS LIDAR SPECIMEN PREVIEWS (REAL POINT-CLOUD SILHOUETTES)
  // =========================================================================
  async function drawAllSpecimenPreviews(speciesList) {
    for (const sp of speciesList) {
      const canvases = $$(`[data-specimen-canvas="${sp.id}"]`);
      if (canvases.length === 0) continue;

      const enc = encyclopedia.encounters.find((e) => e.species_id === sp.id && e.clip_path);
      let clip = null;
      if (enc) {
        try {
          clip = await fetchClipCached(enc.clip_path);
        } catch (err) {
          console.warn('Preview clip load failed:', err);
        }
      }

      canvases.forEach((canvas) => drawSpecimenPlate(canvas, sp, clip));
    }
  }

  function drawSpecimenPlate(canvas, species, clip) {
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    const accent = species.accent_color || '#00e5ff';

    ctx.fillStyle = '#171b22';
    ctx.fillRect(0, 0, w, h);

    // Coordinate transform: shuttle sits near bottom center, +xRos goes UP, +yRos goes LEFT
    const originX = w * 0.5;
    const originY = h * 0.84;
    const scale = h / 32.0; // ~26m forward visible

    // Subtle polar range arcs
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.12)';
    ctx.lineWidth = 1;
    [5, 10, 15, 20, 25].forEach((r) => {
      ctx.beginPath();
      ctx.arc(originX, originY, r * scale, Math.PI, Math.PI * 2);
      ctx.stroke();
    });

    // Forward driving corridor
    ctx.fillStyle = 'rgba(0, 229, 255, 0.06)';
    ctx.fillRect(originX - 1.4 * scale, originY - 24 * scale, 2.8 * scale, 24 * scale);

    // Ego shuttle silhouette
    ctx.strokeStyle = 'rgba(0, 229, 255, 0.75)';
    ctx.fillStyle = 'rgba(12, 27, 51, 0.9)';
    ctx.lineWidth = 1.5;
    const sw = 2.18 * scale;
    const sl = 4.5 * scale;
    ctx.fillRect(originX - sw / 2, originY - sl / 2, sw, sl);
    ctx.strokeRect(originX - sw / 2, originY - sl / 2, sw, sl);

    // Pick best representative frame from clip (one with the strongest anomaloid sighting)
    let bestFrame = null;
    if (clip && clip.frames && clip.frames.length) {
      bestFrame = clip.frames.reduce((best, f) => {
        if (!f.anomaloid) return best;
        if (!best || !best.anomaloid || f.anomaloid.n > best.anomaloid.n) return f;
        return best;
      }, clip.frames[Math.floor(clip.frames.length / 2)]);
    }

    if (bestFrame && bestFrame.pts) {
      const pts = bestFrame.pts;
      const anom = bestFrame.anomaloid;
      const n = Math.floor(pts.length / 4);

      for (let i = 0; i < n; i++) {
        const x = pts[i * 4];
        const y = pts[i * 4 + 1];
        const z = pts[i * 4 + 2];
        if (x < -4 || x > 28 || Math.abs(y) > 18) continue;

        const px = originX - y * scale;
        const py = originY - x * scale;

        let inAnom = false;
        if (anom) {
          const pad = 0.6;
          if (
            Math.abs(x - anom.cx) <= anom.lx / 2 + pad &&
            Math.abs(y - anom.cy) <= anom.wy / 2 + pad
          ) {
            inAnom = true;
          }
        }

        ctx.fillStyle = inAnom ? accent : (z > 0.35 ? 'rgba(148, 163, 184, 0.42)' : 'rgba(71, 85, 105, 0.25)');
        ctx.fillRect(px - (inAnom ? 1.6 : 1), py - (inAnom ? 1.6 : 1), inAnom ? 3.2 : 2, inAnom ? 3.2 : 2);
      }

      // Draw glowing bounding box around the Anomaloid cluster
      if (anom) {
        const bx = originX - anom.cy * scale;
        const by = originY - anom.cx * scale;
        const bw = Math.max(10, anom.wy * scale);
        const bh = Math.max(10, anom.lx * scale);
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2;
        ctx.shadowColor = accent;
        ctx.shadowBlur = 10;
        ctx.strokeRect(bx - bw / 2, by - bh / 2, bw, bh);
        ctx.shadowBlur = 0;
      } else {
        // Phantom Wisp visual cue (dashed empty corridor indicator)
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.5;
        ctx.strokeRect(originX - 24, originY - 11 * scale, 48, 42);
        ctx.setLineDash([]);
        ctx.fillStyle = accent;
        ctx.font = 'bold 10px monospace';
        ctx.textAlign = 'center';
        ctx.fillText('ZERO SOLID MASS', originX, originY - 11 * scale - 6);
      }
    }
  }

  // =========================================================================
  // 3D SPECIMEN RECONSTRUCTION VIEWERS (ROTATABLE, ZOOM-BLOCKED)
  // =========================================================================
  async function fetchReconCached(speciesId) {
    if (reconCache.has(speciesId)) return reconCache.get(speciesId);
    try {
      const res = await fetch(`data/reconstructions/${speciesId}.json`);
      if (!res.ok) return null;
      const data = await res.json();
      reconCache.set(speciesId, data);
      return data;
    } catch {
      return null;
    }
  }

  function disposeSpecimen3DViewers() {
    if (specimenVisibilityObserver) {
      specimenVisibilityObserver.disconnect();
      specimenVisibilityObserver = null;
    }
    specimenViewers.forEach((v) => {
      if (v.controls) v.controls.dispose();
      if (v.renderer) {
        v.renderer.dispose();
        if (v.renderer.domElement && v.renderer.domElement.parentNode) {
          v.renderer.domElement.parentNode.removeChild(v.renderer.domElement);
        }
      }
    });
    specimenViewers = [];
  }

  async function initSpecimen3DViewers(speciesList) {
    if (typeof THREE === 'undefined') return;

    specimenVisibilityObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const viewer = specimenViewers.find((v) => v.stage === entry.target);
          if (viewer) viewer.isVisible = entry.isIntersecting;
        });
      },
      { rootMargin: '120px 0px 120px 0px', threshold: 0.01 }
    );

    for (const sp of speciesList) {
      const stage = document.querySelector(`[data-recon-stage="${sp.id}"]`);
      if (!stage) continue;

      const recon = await fetchReconCached(sp.id);
      if (!recon) continue;

      const captionEl = document.querySelector(`[data-recon-caption="${sp.id}"]`);
      if (captionEl && recon.stats) {
        const bb = recon.bbox;
        captionEl.textContent = `${recon.stats.total_points} LiDAR pts • ${recon.stats.total_voxels} voxels • ${bb.lx}×${bb.wy}×${bb.hz} m (${recon.stats.source_frames} scans)`;
      }

      const w = stage.clientWidth || 302;
      const h = stage.clientHeight || 255;

      const sScene = new THREE.Scene();
      sScene.background = new THREE.Color(0x171b22);

      const sCamera = new THREE.PerspectiveCamera(42, w / h, 0.1, 120);
      const sRenderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
      sRenderer.setSize(w, h);
      sRenderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      sRenderer.domElement.style.touchAction = 'pan-y';
      stage.appendChild(sRenderer.domElement);

      const sControls = new THREE.OrbitControls(sCamera, sRenderer.domElement);
      sControls.enableDamping = true;
      sControls.dampingFactor = 0.08;
      sControls.enableZoom = false; // Strictly block wheel zoom for smooth page scrolling
      sControls.enablePan = false;
      sControls.autoRotate = true;
      sControls.autoRotateSpeed = 1.8;

      // Museum-grade studio lighting
      sScene.add(new THREE.HemisphereLight(0xfbf8f1, 0x263142, 0.95));
      const keyLight = new THREE.DirectionalLight(0xfff5e4, 0.9);
      keyLight.position.set(6, 10, 7);
      sScene.add(keyLight);
      const rimLight = new THREE.DirectionalLight(0x88b8e6, 0.45);
      rimLight.position.set(-7, 5, -6);
      sScene.add(rimLight);

      const accentHex = parseInt((sp.accent_color || '#38bdf8').replace('#', ''), 16);
      const [ar, ag, ab] = hexToRgbNorm(sp.accent_color || '#38bdf8');
      const isPhantom = Boolean(recon.stats && recon.stats.is_phantom);

      // Calibrated circular scale pedestal on y = 0
      const bb = recon.bbox;
      const maxHoriz = Math.max(bb.lx, bb.wy, 1.2);
      const ringRadii = maxHoriz > 3.5 ? [1, 2, 3, 4] : [0.5, 1, 1.5, 2];
      ringRadii.forEach((r, rIdx) => {
        const rg = new THREE.BufferGeometry();
        const rPts = [];
        for (let i = 0; i <= 48; i++) {
          const th = (i / 48) * Math.PI * 2;
          rPts.push(Math.cos(th) * r, 0, Math.sin(th) * r);
        }
        rg.setAttribute('position', new THREE.Float32BufferAttribute(rPts, 3));
        sScene.add(new THREE.Line(rg, new THREE.LineBasicMaterial({
          color: rIdx === 1 ? 0x6b7c93 : 0x2e3746,
          transparent: true,
          opacity: 0.65,
        })));
      });

      // Subtle pedestal crosshair
      const axisGeo = new THREE.BufferGeometry();
      const axLen = ringRadii[ringRadii.length - 1];
      axisGeo.setAttribute('position', new THREE.Float32BufferAttribute([
        -axLen, 0.005, 0, axLen, 0.005, 0,
        0, 0.005, -axLen, 0, 0.005, axLen,
      ], 3));
      sScene.add(new THREE.LineSegments(axisGeo, new THREE.LineBasicMaterial({ color: 0x394457, transparent: true, opacity: 0.6 })));

      // 1. Sculpted 3D Volumetric Shell (InstancedMesh of smoothed voxels)
      let voxelMesh = null;
      const voxArr = recon.voxels || [];
      const numVox = Math.floor(voxArr.length / 4);
      if (numVox > 0) {
        const vs = recon.voxel_size * 0.94;
        const vGeo = new THREE.BoxGeometry(vs, vs, vs);
        const vMat = new THREE.MeshStandardMaterial({
          color: accentHex,
          roughness: 0.55,
          metalness: 0.15,
          transparent: true,
          opacity: isPhantom ? 0.28 : 0.62,
        });
        voxelMesh = new THREE.InstancedMesh(vGeo, vMat, numVox);
        const dummy = new THREE.Object3D();
        const tmpColor = new THREE.Color();

        for (let i = 0; i < numVox; i++) {
          const vx = voxArr[i * 4];
          const vy = voxArr[i * 4 + 1];
          const vz = voxArr[i * 4 + 2];
          const dens = voxArr[i * 4 + 3];
          // Map ROS (x,y,z) -> Three.js (-y, z, -x)
          dummy.position.set(-vy, vz, -vx);
          const sc = 0.72 + dens * 0.32;
          dummy.scale.set(sc, sc, sc);
          dummy.updateMatrix();
          voxelMesh.setMatrixAt(i, dummy.matrix);

          // Shade slightly brighter toward crown/higher density
          const shade = 0.65 + 0.45 * Math.min(1, vz / Math.max(0.5, bb.hz));
          tmpColor.setRGB(
            Math.min(1, ar * shade + 0.12),
            Math.min(1, ag * shade + 0.12),
            Math.min(1, ab * shade + 0.12)
          );
          voxelMesh.setColorAt(i, tmpColor);
        }
        voxelMesh.instanceMatrix.needsUpdate = true;
        if (voxelMesh.instanceColor) voxelMesh.instanceColor.needsUpdate = true;
        sScene.add(voxelMesh);
      }

      // 2. Raw Accumulated LiDAR Points
      let ptsObj = null;
      const pArr = recon.points || [];
      const numPts = Math.floor(pArr.length / 4);
      if (numPts > 0) {
        const pos = new Float32Array(numPts * 3);
        const col = new Float32Array(numPts * 3);
        for (let i = 0; i < numPts; i++) {
          const px = pArr[i * 4];
          const py = pArr[i * 4 + 1];
          const pz = pArr[i * 4 + 2];
          pos[i * 3] = -py;
          pos[i * 3 + 1] = pz;
          pos[i * 3 + 2] = -px;

          const hMix = Math.min(1, Math.max(0, pz / Math.max(0.5, bb.hz)));
          col[i * 3] = Math.min(1, ar * 0.75 + 0.25 + hMix * 0.15);
          col[i * 3 + 1] = Math.min(1, ag * 0.75 + 0.25 + hMix * 0.15);
          col[i * 3 + 2] = Math.min(1, ab * 0.75 + 0.25 + hMix * 0.15);
        }
        const pGeo = new THREE.BufferGeometry();
        pGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        pGeo.setAttribute('color', new THREE.BufferAttribute(col, 3));
        const pMat = new THREE.PointsMaterial({
          size: maxHoriz > 3.5 ? 0.14 : 0.08,
          vertexColors: true,
          sizeAttenuation: true,
          transparent: true,
          opacity: 0.95,
        });
        ptsObj = new THREE.Points(pGeo, pMat);
        sScene.add(ptsObj);
      }

      // 3. Canonical Wireframe Envelope
      const envGeo = new THREE.BoxGeometry(bb.wy, bb.hz, bb.lx);
      const envEdges = new THREE.LineSegments(
        new THREE.EdgesGeometry(envGeo),
        new THREE.LineBasicMaterial({ color: accentHex, transparent: true, opacity: isPhantom ? 0.55 : 0.32 })
      );
      envEdges.position.set(0, bb.hz * 0.5, 0);
      sScene.add(envEdges);

      // Auto-fit camera distance to specimen dimensions
      const radius = Math.max(bb.lx, bb.wy, bb.hz, 1.1) * 0.65;
      const dist = Math.max(2.6, radius * 2.45);
      sCamera.position.set(dist * 0.85, bb.hz * 0.55 + dist * 0.45, dist * 0.85);
      sControls.target.set(0, bb.hz * 0.45, 0);
      sControls.update();

      const viewerEntry = {
        speciesId: sp.id,
        stage,
        scene: sScene,
        camera: sCamera,
        renderer: sRenderer,
        controls: sControls,
        voxelMesh,
        ptsObj,
        envEdges,
        isVisible: true,
      };
      specimenViewers.push(viewerEntry);
      specimenVisibilityObserver.observe(stage);

      // Wire up Plate Mode Controls (Solid + Cloud / Points / Shell / Spin)
      const ctrlWrap = document.querySelector(`[data-recon-controls="${sp.id}"]`);
      if (ctrlWrap) {
        ctrlWrap.querySelectorAll('[data-recon-mode]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const mode = btn.getAttribute('data-recon-mode');
            ctrlWrap.querySelectorAll('[data-recon-mode]').forEach((b) => b.classList.toggle('active', b === btn));
            if (voxelMesh) voxelMesh.visible = (mode === 'both' || mode === 'shell');
            if (ptsObj) ptsObj.visible = (mode === 'both' || mode === 'points');
            envEdges.visible = (mode === 'shell' || isPhantom);
          });
        });

        const spinBtn = ctrlWrap.querySelector('[data-recon-spin]');
        if (spinBtn) {
          spinBtn.addEventListener('click', () => {
            sControls.autoRotate = !sControls.autoRotate;
            spinBtn.classList.toggle('active', sControls.autoRotate);
            spinBtn.textContent = `Spin: ${sControls.autoRotate ? 'ON' : 'OFF'}`;
          });
        }
      }
    }

    startSpecimenRenderLoop();
  }

  let specimenLoopStarted = false;
  function startSpecimenRenderLoop() {
    if (specimenLoopStarted) return;
    specimenLoopStarted = true;
    function tick() {
      requestAnimationFrame(tick);
      for (const v of specimenViewers) {
        if (!v.isVisible) continue;
        v.controls.update();
        v.renderer.render(v.scene, v.camera);
      }
    }
    requestAnimationFrame(tick);
  }

  // =========================================================================
  // SCROLL-SPY FOR LEFT TABLE OF CONTENTS
  // =========================================================================
  function setupScrollSpy() {
    if (scrollObserver) scrollObserver.disconnect();
    const targets = $$('.encyclopedia-entry, #section-preview');
    scrollObserver = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (!visible.length) return;
        const id = visible[0].target.id;
        $$('.toc-link').forEach((link) => {
          link.classList.toggle('active', link.getAttribute('href') === `#${id}`);
        });
      },
      { rootMargin: '-15% 0px -65% 0px', threshold: 0.01 }
    );
    targets.forEach((t) => scrollObserver.observe(t));
  }

  // =========================================================================
  // INLINE 3D POINT-CLOUD VIEWER (ZOOM STRICTLY BLOCKED!)
  // =========================================================================
  function parkSharedViewer() {
    const viewer = $('#shared-3d-viewer');
    const parking = $('#shared-viewer-parking');
    if (viewer && parking && viewer.parentElement !== parking) {
      parking.appendChild(viewer);
    }
    if (openEncounterId) {
      const prevCard = $(`#enc-card-${openEncounterId}`);
      if (prevCard) prevCard.classList.remove('viewer-open');
      const prevBtn = document.querySelector(`[data-toggle-viewer="${openEncounterId}"]`);
      if (prevBtn) prevBtn.textContent = 'Inspect Observation';
    }
    openEncounterId = null;
    currentClip = null;
    isPlaying = false;
  }

  async function openInlineViewer(encId) {
    const enc = encyclopedia.encounters.find((e) => e.id === encId);
    if (!enc || !enc.clip_path) return;

    parkSharedViewer();
    const slot = $(`#viewer-slot-${encId}`);
    const card = $(`#enc-card-${encId}`);
    const viewer = $('#shared-3d-viewer');
    if (!slot || !viewer) return;

    slot.appendChild(viewer);
    if (card) card.classList.add('viewer-open');
    const btn = document.querySelector(`[data-toggle-viewer="${encId}"]`);
    if (btn) btn.textContent = 'Close Observation';
    openEncounterId = encId;

    $('#v-title').textContent = `${enc.id} — ${enc.title}`;

    if (!isThreeReady) {
      initThreeViewport();
    } else {
      resizeThreeViewport();
    }

    try {
      const clip = await fetchClipCached(enc.clip_path);
      if (!clip) throw new Error('Empty clip');
      currentClip = clip;
      clipFrameIdx = 0;
      trailCoords = [];
      isPlaying = true;
      $('#btn-play-pause').textContent = 'Pause';
      $('#clip-slider').max = Math.max(0, currentClip.frames.length - 1);
      $('#clip-slider').value = 0;
      updateEventHighlightBar();
      applyCameraPreset(cameraMode);
      renderClipFrame(0);
    } catch (err) {
      showToast('Failed to load point-cloud clip.');
      console.error(err);
    }
  }

  function resizeThreeViewport() {
    const container = $('#pc-viewport');
    if (!container || !renderer || !camera) return;
    const nw = container.clientWidth || 720;
    const nh = container.clientHeight || 390;
    camera.aspect = nw / nh;
    camera.updateProjectionMatrix();
    renderer.setSize(nw, nh);
  }

  function initThreeViewport() {
    const container = $('#pc-viewport');
    if (!container || isThreeReady) return;
    const w = container.clientWidth || 720;
    const h = container.clientHeight || 390;

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x171b22);

    camera = new THREE.PerspectiveCamera(52, w / h, 0.2, 220);
    renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setSize(w, h);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.style.touchAction = 'pan-y';
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    // BLOCK VIEWER ZOOM so mouse wheel always scrolls the encyclopedia page!
    controls.enableZoom = false;

    // Ground Grid & Range Rings
    const grid = new THREE.GridHelper(80, 40, 0x1e3a5f, 0x0d1626);
    scene.add(grid);

    [5, 10, 20, 30].forEach((r) => {
      const rg = new THREE.BufferGeometry();
      const pts = [];
      for (let i = 0; i <= 64; i++) {
        const th = (i / 64) * Math.PI * 2;
        pts.push(Math.sin(th) * r, 0.02, Math.cos(th) * r);
      }
      rg.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
      scene.add(new THREE.Line(rg, new THREE.LineBasicMaterial({ color: 0x1e293b, transparent: true, opacity: 0.7 })));
    });

    // Shuttle Ego Vehicle Box
    const egoGeo = new THREE.BoxGeometry(2.18, 2.35, 4.7);
    const egoMat = new THREE.MeshBasicMaterial({ color: 0x0c1b33, transparent: true, opacity: 0.8 });
    const egoMesh = new THREE.Mesh(egoGeo, egoMat);
    egoMesh.position.set(0, 1.18, 0);
    egoMesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(egoGeo), new THREE.LineBasicMaterial({ color: 0x00e5ff })));
    scene.add(egoMesh);

    // Forward Corridor
    const corrGeo = new THREE.PlaneGeometry(2.8, 26.0);
    const corrMat = new THREE.MeshBasicMaterial({ color: 0x00e5ff, transparent: true, opacity: 0.14, side: THREE.DoubleSide });
    corridorMesh = new THREE.Mesh(corrGeo, corrMat);
    corridorMesh.rotation.x = -Math.PI / 2;
    corridorMesh.position.set(0, 0.04, -15.35);
    scene.add(corridorMesh);

    // Point Cloud Buffer
    positionsArr = new Float32Array(MAX_PTS * 3);
    colorsArr = new Float32Array(MAX_PTS * 3);
    pointGeo = new THREE.BufferGeometry();
    pointGeo.setAttribute('position', new THREE.BufferAttribute(positionsArr, 3));
    pointGeo.setAttribute('color', new THREE.BufferAttribute(colorsArr, 3));
    pointGeo.setDrawRange(0, 0);

    pointCloud = new THREE.Points(pointGeo, new THREE.PointsMaterial({
      size: 0.28,
      vertexColors: true,
      sizeAttenuation: true,
      transparent: true,
      opacity: 0.95,
    }));
    scene.add(pointCloud);

    // Highlighted Anomaloid Box
    anomaloidGroup = new THREE.Group();
    const unitGeo = new THREE.BoxGeometry(1, 1, 1);
    anomaloidBoxMesh = new THREE.Mesh(unitGeo, new THREE.MeshBasicMaterial({ color: 0xff4d6d, transparent: true, opacity: 0.22, depthWrite: false }));
    anomaloidEdges = new THREE.LineSegments(new THREE.EdgesGeometry(unitGeo), new THREE.LineBasicMaterial({ color: 0xff4d6d }));
    anomaloidBoxMesh.add(anomaloidEdges);
    anomaloidGroup.add(anomaloidBoxMesh);
    anomaloidGroup.visible = false;
    scene.add(anomaloidGroup);

    // Trajectory Trail
    trailGeo = new THREE.BufferGeometry();
    trailLine = new THREE.Line(trailGeo, new THREE.LineBasicMaterial({ color: 0xff4d6d, transparent: true, opacity: 0.9 }));
    scene.add(trailLine);

    applyCameraPreset('bev');
    isThreeReady = true;

    window.addEventListener('resize', resizeThreeViewport);
    requestAnimationFrame(animateLoop);
  }

  function applyCameraPreset(mode) {
    cameraMode = mode;
    $$('[data-cam]').forEach((b) => b.classList.toggle('active', b.getAttribute('data-cam') === mode));
    if (!camera || !controls) return;

    if (mode === 'bev') {
      camera.position.set(0, 32, -8);
      controls.target.set(0, 0, -10);
    } else if (mode === 'chase') {
      camera.position.set(0, 8.5, 11.5);
      controls.target.set(0, 1.0, -12);
    } else if (mode === 'specimen') {
      const fr = currentClip && currentClip.frames[clipFrameIdx];
      const anom = fr && fr.anomaloid;
      if (anom) {
        const tx = -anom.cy;
        const ty = anom.cz;
        const tz = -anom.cx;
        controls.target.set(tx, ty, tz);
        camera.position.set(tx + 5.5, ty + 4.5, tz + 6.5);
      } else {
        camera.position.set(0, 12, 6);
        controls.target.set(0, 1, -10);
      }
    }
    controls.update();
  }

  function updateEventHighlightBar() {
    const bar = $('#event-highlight-bar');
    if (!bar || !currentClip || currentClip.frames.length < 2) return;
    const frames = currentClip.frames;
    const total = frames.length - 1;
    let startIdx = frames.findIndex((f) => f.t >= currentClip.t_event_start);
    let endIdx = frames.findIndex((f) => f.t >= currentClip.t_event_end);
    if (startIdx < 0) startIdx = 0;
    if (endIdx < 0) endIdx = total;
    bar.style.left = `${(startIdx / total) * 100}%`;
    bar.style.width = `${Math.max(3, ((endIdx - startIdx) / total) * 100)}%`;
  }

  function renderClipFrame(idx) {
    if (!currentClip || !currentClip.frames.length || !isThreeReady) return;
    clipFrameIdx = Math.max(0, Math.min(idx, currentClip.frames.length - 1));
    const fr = currentClip.frames[clipFrameIdx];
    const enc = encyclopedia.encounters.find((e) => e.id === openEncounterId);
    const sp = enc ? getSpecies(enc.species_id) : { accent_color: '#00e5ff' };
    const [ar, ag, ab] = hexToRgbNorm(sp.accent_color);
    const spHexNum = parseInt((sp.accent_color || '#00e5ff').replace('#', ''), 16);

    $('#clip-slider').value = clipFrameIdx;
    $('#clip-frame-label').textContent = `${clipFrameIdx + 1} / ${currentClip.frames.length}`;
    $('#clip-rel-time').textContent = `${fr.rel_t >= 0 ? '+' : ''}${fr.rel_t.toFixed(1)}s`;
    $('#hud-time').textContent = `T+${fr.t.toFixed(1)}s`;
    $('#hud-speed').textContent = `${fr.speed_kmh.toFixed(1)} km/h`;
    $('#hud-acc').textContent = `${fr.acc_ms2 >= 0 ? '+' : ''}${fr.acc_ms2.toFixed(2)} m/s²`;

    const isBraking = fr.acc_ms2 <= -1.2;
    $('#hud-acc-pill').classList.toggle('braking', isBraking);
    if (corridorMesh) {
      corridorMesh.material.color.setHex(isBraking ? 0xff1744 : 0x00e5ff);
      corridorMesh.material.opacity = isBraking ? 0.30 : 0.14;
    }

    const pts = fr.pts || [];
    const numPts = Math.min(MAX_PTS, Math.floor(pts.length / 4));
    const anom = fr.anomaloid;

    for (let i = 0; i < numPts; i++) {
      const xRos = pts[i * 4];
      const yRos = pts[i * 4 + 1];
      const zRos = pts[i * 4 + 2];

      positionsArr[i * 3] = -yRos;
      positionsArr[i * 3 + 1] = zRos;
      positionsArr[i * 3 + 2] = -xRos;

      let insideAnom = false;
      if (anom) {
        const pad = 0.55;
        if (
          Math.abs(xRos - anom.cx) <= anom.lx / 2 + pad &&
          Math.abs(yRos - anom.cy) <= anom.wy / 2 + pad &&
          Math.abs(zRos - anom.cz) <= anom.hz / 2 + pad
        ) {
          insideAnom = true;
        }
      }

      if (insideAnom) {
        colorsArr[i * 3] = ar;
        colorsArr[i * 3 + 1] = ag;
        colorsArr[i * 3 + 2] = ab;
      } else {
        const hNorm = Math.max(0, Math.min(1, (zRos + 0.3) / 3.5));
        colorsArr[i * 3] = 0.18 + hNorm * 0.16;
        colorsArr[i * 3 + 1] = 0.28 + hNorm * 0.26;
        colorsArr[i * 3 + 2] = 0.44 + hNorm * 0.25;
      }
    }

    pointGeo.attributes.position.needsUpdate = true;
    pointGeo.attributes.color.needsUpdate = true;
    pointGeo.setDrawRange(0, numPts);

    if (anom) {
      anomaloidGroup.visible = true;
      const tx = -anom.cy;
      const ty = anom.cz;
      const tz = -anom.cx;
      anomaloidGroup.position.set(tx, ty, tz);
      anomaloidBoxMesh.scale.set(Math.max(0.6, anom.wy), Math.max(0.6, anom.hz), Math.max(0.6, anom.lx));
      anomaloidBoxMesh.material.color.setHex(spHexNum);
      anomaloidEdges.material.color.setHex(spHexNum);
      trailLine.material.color.setHex(spHexNum);

      if (clipFrameIdx === 0) trailCoords = [];
      trailCoords.push(tx, Math.max(0.15, ty), tz);
      if (trailCoords.length > 180) trailCoords.splice(0, 3);
      trailGeo.setAttribute('position', new THREE.Float32BufferAttribute(trailCoords, 3));

      $('#hud-anomaloid').textContent = `${anom.lx}×${anom.wy}×${anom.hz}m • ${anom.n} pts • ${anom.dist}m`;
      $('#hud-anomaloid-pill').style.borderColor = sp.accent_color;

      if (cameraMode === 'specimen') {
        controls.target.lerp(new THREE.Vector3(tx, ty, tz), 0.15);
      }
    } else {
      anomaloidGroup.visible = false;
      $('#hud-anomaloid').textContent = 'No Corridor Cluster (Phantom)';
      $('#hud-anomaloid-pill').style.borderColor = 'var(--border-subtle)';
    }
  }

  function animateLoop(now) {
    requestAnimationFrame(animateLoop);
    if (isThreeReady && currentClip && isPlaying && openEncounterId) {
      const intervalMs = 100 / playbackSpeed;
      if (now - lastTickTime >= intervalMs) {
        lastTickTime = now;
        if (clipFrameIdx < currentClip.frames.length - 1) {
          renderClipFrame(clipFrameIdx + 1);
        } else if (isLooping) {
          trailCoords = [];
          renderClipFrame(0);
        } else {
          isPlaying = false;
          $('#btn-play-pause').textContent = 'Play';
        }
      }
    }
    if (controls && openEncounterId) controls.update();
    if (renderer && scene && camera && openEncounterId) {
      renderer.render(scene, camera);
    }
  }

  function exportWebmClip() {
    if (!currentClip || !renderer || typeof MediaRecorder === 'undefined') {
      showToast('WebM export requires an active clip and MediaRecorder support.');
      return;
    }
    const status = $('#export-status');
    const stream = renderer.domElement.captureStream(20);
    const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp9') ? 'video/webm;codecs=vp9' : 'video/webm';
    const recorder = new MediaRecorder(stream, { mimeType: mime });
    const chunks = [];

    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) chunks.push(e.data);
    };

    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: 'video/webm' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${openEncounterId || 'anomaloid'}_pointcloud.webm`;
      a.click();
      URL.revokeObjectURL(url);
      status.textContent = 'Exported .webm video clip!';
      showToast(`Downloaded ${a.download}`);
      isLooping = true;
      $('#btn-loop').classList.add('active');
      $('#btn-loop').textContent = 'Loop: ON';
    };

    isLooping = false;
    $('#btn-loop').classList.remove('active');
    $('#btn-loop').textContent = 'Loop: OFF';
    playbackSpeed = 1.0;
    trailCoords = [];
    renderClipFrame(0);
    isPlaying = true;
    $('#btn-play-pause').textContent = 'Pause';
    status.textContent = 'Recording .webm clip...';
    recorder.start();

    setTimeout(() => {
      if (recorder.state === 'recording') recorder.stop();
    }, Math.max(1500, currentClip.frames.length * 100 + 250));
  }

  // =========================================================================
  // GLOBAL EVENT BINDINGS
  // =========================================================================
  function bindEvents() {
    $$('[data-filter-size]').forEach((b) => {
      b.addEventListener('click', () => {
        speciesFilter.size = b.getAttribute('data-filter-size');
        $$('[data-filter-size]').forEach((x) => x.classList.toggle('active', x === b));
        renderEncyclopediaContent();
      });
    });

    $$('[data-filter-behavior]').forEach((b) => {
      b.addEventListener('click', () => {
        speciesFilter.behavior = b.getAttribute('data-filter-behavior');
        $$('[data-filter-behavior]').forEach((x) => x.classList.toggle('active', x === b));
        renderEncyclopediaContent();
      });
    });

    // Shared 3D Viewer Controls
    $$('[data-cam]').forEach((b) => {
      b.addEventListener('click', () => applyCameraPreset(b.getAttribute('data-cam')));
    });

    $('#btn-close-viewer').addEventListener('click', parkSharedViewer);

    $('#btn-play-pause').addEventListener('click', () => {
      isPlaying = !isPlaying;
      $('#btn-play-pause').textContent = isPlaying ? 'Pause' : 'Play';
    });

    $('#btn-loop').addEventListener('click', () => {
      isLooping = !isLooping;
      $('#btn-loop').classList.toggle('active', isLooping);
      $('#btn-loop').textContent = `Loop: ${isLooping ? 'ON' : 'OFF'}`;
    });

    $$('[data-speed]').forEach((b) => {
      b.addEventListener('click', () => {
        playbackSpeed = parseFloat(b.getAttribute('data-speed'));
        $$('[data-speed]').forEach((x) => x.classList.toggle('active', x === b));
      });
    });

    $('#clip-slider').addEventListener('input', (e) => {
      isPlaying = false;
      $('#btn-play-pause').textContent = 'Play';
      renderClipFrame(parseInt(e.target.value, 10));
    });

    $('#btn-export-webm').addEventListener('click', exportWebmClip);

    // Modals
    $('#btn-open-new-species').addEventListener('click', () => $('#dialog-new-species').showModal());
    $('#btn-open-log-encounter').addEventListener('click', () => $('#dialog-log-encounter').showModal());

    $$('[data-close-dialog]').forEach((b) => {
      b.addEventListener('click', () => {
        const dlg = document.getElementById(b.getAttribute('data-close-dialog'));
        if (dlg) dlg.close();
      });
    });

    $$('dialog').forEach((dlg) => {
      dlg.addEventListener('click', (e) => {
        if (e.target === dlg) dlg.close();
      });
    });

    $('#form-new-species').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      if (!isStaticMode) {
        try {
          const res = await fetch('api/species', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          if (res.ok) {
            $('#dialog-new-species').close();
            e.target.reset();
            showToast(`Added "${payload.name}" to the Encyclopedia.`);
            await loadEncyclopedia();
            return;
          }
        } catch { /* static fallback */ }
      }
      const ov = loadLocalOverlay();
      const sid = payload.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || `species-${Date.now()}`;
      ov.species.push({
        id: sid,
        dossier_code: `FILE-ANM-${String(encyclopedia.species.length + 1).padStart(2, '0')}`,
        confidence_level: 'PROVISIONAL (Local Field Entry)',
        name: payload.name,
        scientific_name: payload.scientific_name || `Anomaloides ${sid}`,
        tagline: payload.tagline || '',
        size_class: payload.size_class || 'Medium',
        speed_class: payload.speed_class || 'Slow',
        behavior_class: payload.behavior_class || 'Stays',
        threat_level: payload.threat_level || 'MEDIUM',
        accent_color: payload.accent_color || '#2c4a70',
        description: payload.description || '',
        behavior_hypothesis: payload.behavior_hypothesis || '',
        origin_hypothesis: payload.origin_hypothesis || '',
        threat_assessment: payload.threat_assessment || '',
        field_notes: '',
      });
      saveLocalOverlay(ov);
      $('#dialog-new-species').close();
      e.target.reset();
      showToast(`Added "${payload.name}" locally in your browser.`);
      await loadEncyclopedia();
    });

    $('#form-log-encounter').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      if (!isStaticMode) {
        try {
          const res = await fetch('api/encounters', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          if (res.ok) {
            const data = await res.json();
            $('#dialog-log-encounter').close();
            e.target.reset();
            showToast(`Logged wild encounter ${data.encounter.id}.`);
            await loadEncyclopedia();
            return;
          }
        } catch { /* static fallback */ }
      }
      const ov = loadLocalOverlay();
      const encId = `ENC-${String(encyclopedia.encounters.length + 1).padStart(3, '0')}`;
      ov.encounters.unshift({
        id: encId,
        title: payload.title,
        species_id: payload.species_id,
        sector: payload.sector || 'Field Sector',
        trigger_type: payload.trigger_type || 'Sudden Brake',
        severity: 'HIGH',
        duration_s: parseFloat(payload.stop_duration_s || 0),
        clip_duration_s: 0,
        stop_duration_s: parseFloat(payload.stop_duration_s || 0),
        v_before_kmh: 0,
        v_after_kmh: 0,
        min_acc_ms2: parseFloat(payload.min_acc_ms2 || -2.5),
        size_class: 'Medium',
        speed_class: 'Slow',
        behavior_class: payload.behavior_class || 'Stays',
        metrics: { world_speed_kmh: 0, max_pts: 0 },
        clip_path: null,
        bag_path: null,
        clip_frame_count: 0,
        field_notes: payload.field_notes || '',
      });
      saveLocalOverlay(ov);
      $('#dialog-log-encounter').close();
      e.target.reset();
      showToast(`Logged ${encId} locally in your browser.`);
      await loadEncyclopedia();
    });
  }

  window.addEventListener('DOMContentLoaded', () => {
    bindEvents();
    loadEncyclopedia().catch((err) => {
      console.error(err);
      showToast('Failed to load encyclopedia data.');
    });
  });
})();
