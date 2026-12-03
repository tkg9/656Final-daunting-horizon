// Pick a script from Google Drive and submit it through the normal import form.
// The browser gets a drive.file token (access to the picked file only), downloads
// the file from Google, and uploads it here; the token never reaches our server.
(() => {
  const config = JSON.parse(document.getElementById("drive-config").textContent);
  const button = document.getElementById("drive-pick");
  const status = document.getElementById("drive-status");
  const form = document.getElementById("script-import");
  const fileInput = form.querySelector('input[type="file"]');
  const SCOPE = "https://www.googleapis.com/auth/drive.file";
  const GOOGLE_DOC = "application/vnd.google-apps.document";
  const EXTENSIONS = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "text/plain": ".txt",
  };
  let token = null;

  const say = (text) => { status.hidden = !text; status.textContent = text; };
  const load = (src) => new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = src; tag.onload = resolve; tag.onerror = () => reject(new Error(src));
    document.head.appendChild(tag);
  });

  Promise.all([load("https://accounts.google.com/gsi/client"), load("https://apis.google.com/js/api.js")])
    .then(() => new Promise((resolve) => gapi.load("picker", resolve)))
    .then(() => { button.hidden = false; })
    .catch(() => say("Google Drive couldn't load. You can still upload a file."));

  const tokenClient = () => google.accounts.oauth2.initTokenClient({
    client_id: config.clientId,
    scope: SCOPE,
    callback: (response) => {
      if (response.error) { say("Google Drive access wasn't granted."); return; }
      token = response.access_token;
      openPicker();
    },
  });

  button.addEventListener("click", () => {
    say("");
    if (token) openPicker(); else tokenClient().requestAccessToken();
  });

  function openPicker() {
    const view = new google.picker.DocsView()
      .setMimeTypes([GOOGLE_DOC, ...Object.keys(EXTENSIONS)].join(","))
      .setMode(google.picker.DocsViewMode.LIST);
    new google.picker.PickerBuilder()
      .setAppId(config.appId)
      .setDeveloperKey(config.apiKey)
      .setOAuthToken(token)
      .addView(view)
      .setCallback(picked)
      .build()
      .setVisible(true);
  }

  async function picked(data) {
    if (data.action !== google.picker.Action.PICKED) return;
    const doc = data.docs[0];
    const isDoc = doc.mimeType === GOOGLE_DOC;
    const url = isDoc
      ? `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(doc.id)}/export?mimeType=text/plain`
      : `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(doc.id)}?alt=media`;
    let name = doc.name || "script";
    const extension = isDoc ? ".txt" : EXTENSIONS[doc.mimeType] || "";
    if (!name.toLowerCase().endsWith(extension)) name += extension;
    say(`Downloading ${name} from Google Drive…`);
    try {
      const response = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
      if (response.status === 401) { token = null; throw new Error("expired"); }
      if (!response.ok) throw new Error(String(response.status));
      const blob = await response.blob();
      const transfer = new DataTransfer();
      transfer.items.add(new File([blob], name, { type: blob.type }));
      fileInput.files = transfer.files;
      form.submit();
    } catch (error) {
      say(error.message === "expired" ? "Google Drive sign-in expired. Choose the file again." : "That file couldn't be downloaded from Google Drive.");
    }
  }
})();
