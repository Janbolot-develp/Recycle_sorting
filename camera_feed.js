// ====================================================================
//  CONFIG & CONFIGURATION
// ====================================================================

const RULES = {
  plastic: { label: "Plastic", bin: "Blue Bin", color: "#2979ff", emoji: "🔵", voice: "This is plastic! Throw it in the blue bin." },
  metal:   { label: "Metal", bin: "Grey Bin", color: "#90a4ae", emoji: "⚫", voice: "This is metal! Throw it in the grey bin." },
  ewaste:  { label: "E-Waste", bin: "Orange Bin", color: "#ff6d00", emoji: "🟠", voice: "This is electronic waste! Throw it in the orange bin." },
  paper:   { label: "Paper", bin: "Yellow Bin", color: "#ffca28", emoji: "🟡", voice: "This is paper! Throw it in the yellow bin." },
  general: { label: "General Waste", bin: "Green Bin", color: "#78909c", emoji: "🟢", voice: "This is general waste! Throw it in the green bin." }
};

const DIRECT = {
  "bottle": "plastic", "wine glass": "plastic", "cup": "plastic", "vase": "plastic",
  "scissors": "metal", "fork": "metal", "spoon": "metal", "knife": "metal", "can": "metal",
  "laptop": "ewaste", "keyboard": "ewaste", "mouse": "ewaste", "remote": "ewaste", "tv": "ewaste",
  "teddy bear": "general", "backpack": "general", "handbag": "general", "suitcase": "general"
};

const HUMANS = new Set(["person", "man", "woman", "child", "cat", "dog", "bird"]);

let video, model, detecting = false, isProcessing = false;
let votes = [], stableCat = null, noObjFrames = 0, cachedBestPred = null;
const MAX_VOTES = 5;

// ====================================================================
//  FRONTEND FILTER LOGIC
// ====================================================================
function classify(label, bbox) {
  if (!label) return null;
  const l = label.toLowerCase().trim();

  if (l.length <= 2 || !isNaN(l) || l === "unknown") return null;
  if (HUMANS.has(l)) return null;

  const [,, bw, bh] = bbox;
  const aspect = bw / Math.max(bh, 1);
  const area = bw * bh;

  // Hard fix for vertical books being misclassified as cell phones on Frontend
  if (l === "cell phone" || l === "book" || l === "smartphone") {
    if (area > 40000) {
      return { cat: "paper", name: "Book / Notebook" };
    }
    if (aspect < 0.78) {
      return { cat: "ewaste", name: "Smartphone" };
    } else {
      return { cat: "paper", name: "Book / Notebook" };
    }
  }

  if (DIRECT[l] !== undefined) {
    return { cat: DIRECT[l], name: label.charAt(0).toUpperCase() + label.slice(1) };
  }

  if (l === "general waste" || l === "wall" || l === "ceiling") return null;

  return { cat: "general", name: label.charAt(0).toUpperCase() + label.slice(1) };
}

// ====================================================================
//  WORKER LOOP WITH BACKEND SYNC
// ====================================================================
async function startWorkerLoop() {
  if (!detecting) return;

  if (video.readyState >= 2 && !isProcessing) {
    isProcessing = true;
    try {
      let preds = await model.detect(video, 4, 0.40);

      const objects = preds.filter(p => p.class && !HUMANS.has(p.class.toLowerCase()));
      const hasPerson = preds.some(p => p.class && HUMANS.has(p.class.toLowerCase()));

      const et = document.getElementById("excl-tag");
      if (et) {
        if (hasPerson) et.classList.add("show"); else et.classList.remove("show");
      }

      if (objects.length === 0) {
        noObjFrames++;
        if (votes.length > 0) votes.shift();
        updateProgressBar();

        if (noObjFrames > 10) {
          votes.length = 0; stableCat = null; noObjFrames = 0; cachedBestPred = null;
          resetUI();
        }
      } else {
        noObjFrames = 0;

        const best = objects.reduce((a, b) => (b.bbox[2] * b.bbox[3]) > (a.bbox[2] * a.bbox[3]) ? b : a);

        // Sync payload structure for backend communication
        const payload = {
          label: best.class,
          confidence: best.score,
          box_area: best.bbox[2] * best.bbox[3],
          bbox: best.bbox
        };

        const res = classify(best.class, best.bbox);

        if (res) {
          const info = RULES[res.cat];
          vote(res.cat);
          const win = winner();

          cachedBestPred = {
            bbox: best.bbox,
            color: info.color,
            name: res.name,
            confirmed: win !== null
          };

          updateProgressBar();

          if (win) {
            const wi = RULES[win];
            renderConfirmedUI(wi, res.name);

            if (win !== stableCat) {
              stableCat = win;
              highlightBin(win);
              speak(wi.voice);
              updateStats(win);
            }
          } else {
            renderScanningUI(res.name);
          }
        } else {
          noObjFrames++;
          if (noObjFrames > 10) resetUI();
        }
      }
    } catch(e) { console.error("Detection error:", e); }
    isProcessing = false;
  }
  setTimeout(startWorkerLoop, 80);
}

// ====================================================================
//  UI HELPERS
// ====================================================================

function vote(cat) {
  votes.push(cat);
  if (votes.length > MAX_VOTES) votes.shift();
}

function winner() {
  if (votes.length < 3) return null;
  const counts = {};
  for (const c of votes) counts[c] = (counts[c] || 0) + 1;
  for (const c in counts) {
    if (counts[c] >= 3) return c;
  }
  return null;
}

function updateProgressBar() {
  const bar = document.getElementById("p-bar");
  if (bar) bar.style.width = (votes.length / MAX_VOTES * 100) + "%";
}

function resetUI() {
  const rCat = document.getElementById("r-cat");
  const rObj = document.getElementById("r-obj");
  const rConf = document.getElementById("r-conf");
  const objTag = document.getElementById("obj-tag");

  if (rCat) { rCat.textContent = "Point camera at an object"; rCat.style.color = "var(--muted)"; }
  if (rObj) rObj.textContent = "Waiting for detection...";
  if (rConf) rConf.style.opacity = "0";
  if (objTag) objTag.classList.remove("show");
  document.querySelectorAll(".bin-row").forEach(r => r.classList.remove("lit"));
}

function renderConfirmedUI(wi, objName) {
  const rIcon = document.getElementById("r-icon");
  const rEmoji = document.getElementById("r-emoji");
  const rCat = document.getElementById("r-cat");
  const rObj = document.getElementById("r-obj");
  const pill = document.getElementById("r-conf");
  const objTag = document.getElementById("obj-tag");

  if (rIcon) rIcon.style.background = wi.color + "22";
  if (rEmoji) rEmoji.textContent = wi.emoji;
  if (rCat) { rCat.textContent = wi.label + " -> " + wi.bin; rCat.style.color = wi.color; }
  if (rObj) rObj.textContent = objName.toUpperCase();

  if (pill) {
    pill.textContent = "✓ CONFIRMED";
    pill.style.opacity = "1"; pill.style.color = wi.color; pill.style.borderColor = wi.color + "55";
  }
  if (objTag) {
    objTag.textContent = objName;
    objTag.classList.add("show");
  }
}

function renderScanningUI(objName) {
  const rCat = document.getElementById("r-cat");
  const rObj = document.getElementById("r-obj");
  if (rCat) { rCat.textContent = "Scanning... " + objName.toUpperCase(); rCat.style.color = "var(--muted)"; }
  if (rObj) rObj.textContent = "Hold steady to confirm";
}

function highlightBin(cat) {
  document.querySelectorAll(".bin-row").forEach(r => r.classList.remove("lit"));
  const row = document.getElementById("bin-" + cat);
  if (row) row.classList.add("lit");
}

function speak(text) {
  if (!('speechSynthesis' in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.rate = 1.0;
  window.speechSynthesis.speak(u);
}

function updateStats(cat) {
  const totalEl = document.getElementById("stat-total");
  const catEl = document.getElementById("stat-" + cat);
  if (totalEl) totalEl.textContent = parseInt(totalEl.textContent || "0") + 1;
  if (catEl) catEl.textContent = parseInt(catEl.textContent || "0") + 1;
}

async function init() {
  video = document.getElementById("webcam");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
    video.srcObject = stream;

    model = await cocoSsd.load({ base: "lite" });
    detecting = true;
    startWorkerLoop();
  } catch (err) {
    console.error("Initialization failed:", err);
  }
}

window.addEventListener("DOMContentLoaded", init);