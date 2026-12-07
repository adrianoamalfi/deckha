// Applies the saved theme before the page is drawn, so it does not flash. Classic script on purpose.
// The editor is dark unless the person chose light.
try {
  document.documentElement.dataset.theme =
    localStorage.getItem("deckha-theme") === "light" ? "light" : "dark";
} catch {
  document.documentElement.dataset.theme = "dark";
}
