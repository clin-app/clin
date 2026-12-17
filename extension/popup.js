// la lingua scelta nel pannello di Clin vale anche qui
chrome.storage.local.get("lingua").then(({ lingua }) => { clinLingua.set(lingua); clinLingua.watch(document.body); });
