const DEFAULT_APP_URL = "http://localhost:3000";
const input = document.getElementById("app-url");
const status = document.getElementById("status");

chrome.storage.sync.get({ appUrl: DEFAULT_APP_URL }).then(({ appUrl }) => {
  input.value = appUrl;
});

document.getElementById("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  let url;
  try {
    url = new URL(input.value.trim());
  } catch {
    url = null;
  }
  if (!url || !["http:", "https:"].includes(url.protocol)) {
    status.textContent = "Enter a full address that starts with http:// or https://";
    status.className = "error";
    return;
  }
  // Keep only the site (no path), e.g. https://careerpilot.example.com
  const appUrl = url.origin;
  await chrome.storage.sync.set({ appUrl });
  input.value = appUrl;
  status.textContent = "Saved. Click the CareerPilot button on any job posting.";
  status.className = "";
});
