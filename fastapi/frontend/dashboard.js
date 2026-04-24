function setWelcome() {
  const params = new URLSearchParams(window.location.search);
  const name = params.get("name") || "Guest";
  const node = document.getElementById("welcomeName");
  if (node) node.textContent = name;
}

function getCurrentLocation() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Geolocation is not supported in your browser."));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        resolve({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
        });
      },
      (error) => {
        reject(new Error(error.message || "Unable to fetch your location."));
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
    );
  });
}

setWelcome();
const form = document.getElementById("analyzeCropForm");
if (!form) {
  throw new Error("Analyze form not found.");
}

const locationBtn = document.getElementById("useLocationBtn");
const analyzeBtn = document.getElementById("analyzeCropBtn");
const analyzeBtnText = document.getElementById("analyzeBtnText");
const analyzeSpinner = document.getElementById("analyzeSpinner");
const formMessage = document.getElementById("formMessage");
const resultPlaceholder = document.getElementById("resultPlaceholder");
const resultCard = document.getElementById("resultCard");
const resultYield = document.getElementById("resultYield");
const resultStress = document.getElementById("resultStress");
const resultDistrict = document.getElementById("resultDistrict");
const resultJson = document.getElementById("resultJson");
const cropInput = form.querySelector('[name="crop"]');
const latitudeInput = form.querySelector('input[name="latitude"]');
const longitudeInput = form.querySelector('input[name="longitude"]');
const yearInput = form.querySelector('input[name="year"]');
const fileInput = form.querySelector('input[name="file"]');

function showMessage(message, isError = true) {
  if (!formMessage) return;
  formMessage.textContent = message;
  formMessage.style.display = message ? "block" : "none";
  formMessage.classList.toggle("error", isError);
}

function setLoading(isLoading) {
  if (analyzeBtn) analyzeBtn.disabled = isLoading || !isFormComplete();
  if (locationBtn) locationBtn.disabled = isLoading;
  if (analyzeSpinner) analyzeSpinner.classList.toggle("hidden", !isLoading);
  if (analyzeBtnText) analyzeBtnText.textContent = isLoading ? "Analyzing..." : "Analyze Crop";
}

function isFormComplete() {
  const hasCrop = String(cropInput?.value || "").trim() !== "";
  const hasLat = String(latitudeInput?.value || "").trim() !== "";
  const hasLon = String(longitudeInput?.value || "").trim() !== "";
  const hasYear = String(yearInput?.value || "").trim() !== "";
  const hasFile = !!(fileInput?.files && fileInput.files[0]);
  return hasCrop && hasLat && hasLon && hasYear && hasFile;
}

function updateSubmitState() {
  if (analyzeBtn) analyzeBtn.disabled = !isFormComplete();
}

function renderResult(predictData, analyzeData) {
  if (resultYield) resultYield.textContent = predictData?.predicted_yield ?? "N/A";
  if (resultStress) resultStress.textContent = analyzeData?.stress_score ?? "N/A";
  if (resultDistrict) resultDistrict.textContent = predictData?.district || "N/A";
  if (resultJson) {
    const combined = {
      predict: predictData,
      analyze: analyzeData,
    };
    resultJson.textContent = JSON.stringify(combined, null, 2);
  }
  if (resultPlaceholder) resultPlaceholder.classList.add("hidden");
  if (resultCard) resultCard.classList.remove("hidden");
}

function parseFriendlyError(err) {
  const message = String(err?.message || "");
  if (message.toLowerCase().includes("permission")) return "Location permission denied. Please allow location access.";
  if (message.toLowerCase().includes("select image")) return "Please select an image.";
  if (message.toLowerCase().includes("location")) return "Location required. Click 'Use My Location'.";
  if (message.toLowerCase().includes("network")) return "Network issue. Please check your connection and try again.";
  if (message.toLowerCase().includes("unsupported crop")) return "Selected crop is not supported by model. Try maize or groundnut.";
  return message || "Something went wrong. Please try again.";
}

async function readResponseSafely(response) {
  const raw = await response.text();
  try {
    return JSON.parse(raw);
  } catch {
    return { detail: raw || "Unexpected server response." };
  }
}

async function fillLocationInputs() {
  try {
    showMessage("");
    const coords = await getCurrentLocation();
    if (latitudeInput) latitudeInput.value = coords.latitude.toFixed(6);
    if (longitudeInput) longitudeInput.value = coords.longitude.toFixed(6);
    updateSubmitState();
  } catch (err) {
    showMessage(parseFriendlyError(err), true);
  }
}

async function onAnalyzeCropSubmit(event) {
  event.preventDefault();
  if (!isFormComplete()) {
    showMessage("Please fill all required fields before analyzing.", true);
    updateSubmitState();
    return;
  }

  setLoading(true);
  showMessage("");
  try {
    const crop = String(cropInput?.value || "").trim().toLowerCase();
    const latitude = Number(latitudeInput?.value || "");
    const longitude = Number(longitudeInput?.value || "");
    const year = Number(yearInput?.value || "");
    const imageFile = fileInput?.files?.[0];

    if (!imageFile) {
      throw new Error("Please select image");
    }

    const predictReq = fetch("/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ crop, latitude, longitude, year }),
    });

    const analyzeFormData = new FormData();
    analyzeFormData.append("cropId", "1");
    analyzeFormData.append("seasonYear", String(year));
    analyzeFormData.append("latitude", String(latitude));
    analyzeFormData.append("longitude", String(longitude));
    analyzeFormData.append("file", imageFile);
    const analyzeReq = fetch("/analyze", { method: "POST", body: analyzeFormData });

    const [predictRes, analyzeRes] = await Promise.all([predictReq, analyzeReq]);
    const [predictData, analyzeData] = await Promise.all([
      readResponseSafely(predictRes),
      readResponseSafely(analyzeRes),
    ]);

    if (!predictRes.ok || predictData.error) {
      throw new Error(predictData.detail || predictData.error || "Unable to predict yield.");
    }
    if (!analyzeRes.ok) {
      throw new Error(analyzeData.detail || "Unable to analyze image.");
    }

    renderResult(predictData, analyzeData);
  } catch (err) {
    showMessage(parseFriendlyError(err), true);
  } finally {
    setLoading(false);
  }
}

form.addEventListener("submit", onAnalyzeCropSubmit);
form.addEventListener("input", updateSubmitState);
fileInput?.addEventListener("change", updateSubmitState);
locationBtn?.addEventListener("click", fillLocationInputs);

updateSubmitState();
fillLocationInputs();
