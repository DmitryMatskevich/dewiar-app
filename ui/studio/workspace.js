/* Navigation uses the existing section buttons so search and narrow windows
   follow the same permissions, feature visibility and unsaved-edit handlers. */
(() => {
  const nav = document.getElementById("studio-nav");
  const search = document.getElementById("section-search");
  const empty = document.getElementById("section-empty");
  const menu = document.getElementById("section-menu");
  const sections = [...nav.querySelectorAll("button[data-p], button[data-open-canvas]")];
  const normalize = text => text.trim().toLocaleLowerCase("ru").replace(/ё/g, "е");

  function filter() {
    const query = normalize(search.value);
    nav.classList.toggle("filtering", Boolean(query));
    let matches = 0;
    for (const button of sections) {
      const label = normalize(button.textContent + " " + (button.title || ""));
      const match = label.includes(query) && !button.hidden && !button.classList.contains("sub");
      button.classList.toggle("search-match", Boolean(query) && match);
      if (match) matches++;
    }
    const showEmpty = Boolean(query) && matches === 0;
    if (empty.hidden === showEmpty) empty.hidden = !showEmpty;
  }

  function menuOpen(open) {
    menu.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("sections-open", open);
  }

  search.addEventListener("input", filter);
  search.addEventListener("keydown", event => {
    if (event.key === "Escape" && search.value) {
      event.preventDefault();
      event.stopPropagation();
      search.value = "";
      filter();
    } else if (event.key === "Enter") {
      const first = nav.querySelector("button.search-match:not([hidden])");
      if (first) { event.preventDefault(); first.click(); }
    }
  });
  new MutationObserver(() => { if (search.value) filter(); })
    .observe(nav, {subtree: true, attributes: true, attributeFilter: ["hidden"]});
  menu.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") !== "true";
    menuOpen(open);
    if (open) search.focus();
  });
  nav.addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
      menuOpen(false);
      menu.focus();
    }
  });
  function finishNavigation() {
    if (search.value) { search.value = ""; filter(); }
    if (menu.getAttribute("aria-expanded") === "true") { menuOpen(false); menu.focus(); }
  }
  nav.querySelector("[data-open-canvas]").addEventListener("click", finishNavigation);
  window.addEventListener("ai_help:studio-page", event => {
    const key = SOUL_TABS.some(([page]) => page === event.detail.page) ? "diary" : event.detail.page;
    for (const button of sections) {
      if (button.dataset.p === key) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    finishNavigation();
  });
})();
