// Small screens show table rows as blocks, so each cell needs its column's name.
for (const table of document.querySelectorAll(".table > table")) {
  const names = [...table.tHead.rows[0].cells].map((cell) => cell.textContent);
  for (const row of table.tBodies[0].rows) {
    [...row.cells].forEach((cell, index) => {
      cell.dataset.label = names[index];
      if (!names[index]) cell.classList.add("actions-cell");
    });
  }
  table.classList.add("labelled");
}

// The edit page shows the approved value beside every field that differs from it.
document.addEventListener("input", ({ target }) => {
  const was = target.closest(".field")?.querySelector("[data-was]");
  if (was) was.hidden = target.value === was.dataset.was;
});

// Suggestions for a text field. The server sends the options as list items.
for (const input of document.querySelectorAll("[data-suggest]")) {
  const list = document.getElementById(input.getAttribute("aria-controls"));
  const chosen = input.form.elements[input.dataset.chosen];
  let request, timer, active = -1;
  const options = () => [...list.querySelectorAll("[data-id]")];
  const show = (open) => {
    list.hidden = !open;
    input.setAttribute("aria-expanded", open);
    if (!open) mark(-1);
  };
  const mark = (index) => {
    active = index;
    options().forEach((option, i) => option.setAttribute("aria-selected", i === index));
    const option = options()[index];
    if (option) {
      input.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  };
  const stop = () => {
    clearTimeout(timer);
    request?.abort();
  };
  const choose = (option) => {
    stop();
    input.value = option.dataset.value;
    chosen.value = option.dataset.id;
    show(false);
  };
  const search = async () => {
    const { signal } = (request = new AbortController());
    try {
      const url = `${input.dataset.suggest}?q=${encodeURIComponent(input.value)}`;
      const answer = await fetch(url, { signal });
      const html = answer.ok && !answer.redirected ? await answer.text() : "";
      if (signal.aborted) return;
      list.innerHTML = html;
      mark(-1);
      show(Boolean(html) && document.activeElement === input);
    } catch {
      if (!signal.aborted) show(false); // the field still works without suggestions
    }
  };
  input.addEventListener("input", () => {
    stop();
    chosen.value = "";
    if (input.value.trim()) timer = setTimeout(search, 150);
    else show(false);
  });
  input.addEventListener("keydown", (event) => {
    if (list.hidden || event.isComposing) return;
    const count = options().length;
    if ((event.key === "ArrowDown" || event.key === "ArrowUp") && count) {
      const step = event.key === "ArrowDown" ? 1 : -1;
      mark(active < 0 && step < 0 ? count - 1 : (active + step + count) % count);
    } else if (event.key === "Enter" && active >= 0) choose(options()[active]);
    else if (event.key === "Escape") show(false);
    else return;
    event.preventDefault();
  });
  input.addEventListener("blur", () => {
    stop();
    show(false);
  });
  list.addEventListener("mousedown", (event) => event.preventDefault()); // keeps the focus
  list.addEventListener("click", (event) => {
    const option = event.target.closest("[data-id]");
    if (option) choose(option);
  });
}
