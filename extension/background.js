// CareerPilot: save this job.
//
// The extension never signs in or sees your data. It only opens your CareerPilot site with
// the job's link (/?add=<link>); the site reads the posting and shows the filled-in form,
// using the session you already have there. Nothing is saved until you click Save.

const DEFAULT_APP_URL = "http://localhost:3000";

async function appUrl() {
  const { appUrl } = await chrome.storage.sync.get({ appUrl: DEFAULT_APP_URL });
  return appUrl.replace(/\/+$/, "");
}

function isWebPage(url) {
  return typeof url === "string" && /^https?:\/\//i.test(url);
}

async function save(url) {
  const app = await appUrl();
  if (!isWebPage(url) || url.startsWith(app)) {
    // A browser page (chrome://, a PDF viewer...) or CareerPilot itself: just open CareerPilot.
    await chrome.tabs.create({ url: `${app}/` });
    return;
  }
  await chrome.tabs.create({ url: `${app}/?add=${encodeURIComponent(url)}` });
}

chrome.runtime.onInstalled.addListener((details) => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "save-link", title: "Save link to CareerPilot", contexts: ["link"] });
    chrome.contextMenus.create({ id: "save-page", title: "Save this job to CareerPilot", contexts: ["page"] });
  });
  // First install: ask where CareerPilot runs.
  if (details.reason === "install") chrome.runtime.openOptionsPage();
});

chrome.action.onClicked.addListener((tab) => {
  void save(tab.url);
});

chrome.contextMenus.onClicked.addListener((info) => {
  void save(info.menuItemId === "save-link" ? info.linkUrl : info.pageUrl);
});
