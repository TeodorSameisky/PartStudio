// Small screens show table rows as blocks, so each cell needs its column's name.
const nameCells = (root) => {
  for (const table of root.querySelectorAll(".table > table")) {
    const names = [...table.tHead.rows[0].cells].map((cell) => cell.textContent);
    for (const row of table.tBodies[0].rows) {
      [...row.cells].forEach((cell, index) => {
        cell.dataset.label = names[index];
        if (!names[index]) cell.classList.add("actions-cell");
      });
    }
    table.classList.add("labelled");
  }
};
nameCells(document);

// Parts of a page that take longer, such as prices from distributors, come afterwards.
for (const section of document.querySelectorAll("[data-load]")) {
  fetch(section.dataset.load)
    .then((answer) => {
      if (!answer.ok || answer.redirected) throw new Error(answer.status);
      return answer.text();
    })
    .then((html) => {
      const loaded = document.createRange().createContextualFragment(html);
      nameCells(loaded);
      section.replaceWith(loaded);
    })
    .catch(() => {
      section.removeAttribute("aria-busy");
      for (const text of section.querySelectorAll(".loading")) text.textContent = "Could not be loaded.";
    });
}

// Choosing a category shows its fields at once, so its button is only needed without scripts.
const chooser = document.querySelector("select[data-choose]");
if (chooser) {
  const button = chooser.form.elements.choose;
  button.hidden = true;
  chooser.addEventListener("change", () => chooser.value && button.click());
}

// The edit page shows the approved value beside every field that differs from it.
document.addEventListener("input", ({ target }) => {
  const was = target.closest(".field")?.querySelector("[data-was]");
  if (was) was.hidden = target.value === was.dataset.was;
});

// Panels below an icon take the focus when they open, and close on a click elsewhere or Escape.
for (const panel of document.querySelectorAll("details.drop")) {
  panel.addEventListener("toggle", () => {
    if (panel.open) panel.querySelector("input:not([type=hidden]), select, textarea")?.focus();
  });
  document.addEventListener("click", ({ target }) => {
    if (!panel.contains(target)) panel.open = false;
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    panel.open = false;
    panel.querySelector("summary").focus();
  });
}

// Suggestions for a text field. The server sends the options as list items.
for (const input of document.querySelectorAll("[data-suggest]")) {
  const list = document.getElementById(input.getAttribute("aria-controls"));
  const chosen = input.form.elements[input.dataset.chosen] ?? {}; // the text can be enough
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
    if (option.dataset.href) return location.assign(option.dataset.href);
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

// Placing a new picture of yourself. The server cuts out what the circle shows.
const portrait = document.getElementById("portrait");
if (portrait) {
  const { picture, x, y, zoom } = portrait.elements;
  const crop = portrait.querySelector(".crop");
  const stage = crop.querySelector(".stage");
  const image = stage.querySelector("img");
  let center = [0.5, 0.5];
  const sizes = () => [image.naturalWidth, image.naturalHeight];
  const place = () => {
    const side = Math.min(...sizes()) / zoom.value; // in pixels of the picture
    const scale = stage.clientWidth / side;
    center = center.map((middle, axis) => {
      const half = side / 2 / sizes()[axis];
      return Math.min(Math.max(middle, half), 1 - half);
    });
    const [left, top] = center.map((middle, axis) => (side / 2 - middle * sizes()[axis]) * scale);
    image.style.width = `${sizes()[0] * scale}px`;
    image.style.left = `${left}px`;
    image.style.top = `${top}px`;
    [x.value, y.value] = center;
  };
  const move = (...pixels) => {
    const shown = [image.offsetWidth, image.offsetHeight];
    center = center.map((middle, axis) => middle - pixels[axis] / shown[axis]);
    place();
  };
  picture.addEventListener("change", () => {
    URL.revokeObjectURL(image.src);
    crop.hidden = true;
    x.value = y.value = "";
    zoom.value = 1;
    if (picture.files[0]) image.src = URL.createObjectURL(picture.files[0]);
  });
  image.addEventListener("load", () => {
    center = [0.5, 0.5];
    crop.hidden = false;
    place();
  });
  zoom.addEventListener("input", place);
  let last;
  stage.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary) return;
    stage.setPointerCapture(event.pointerId);
    last = event;
  });
  stage.addEventListener("pointermove", (event) => {
    if (!event.isPrimary || !stage.hasPointerCapture(event.pointerId)) return;
    move(event.clientX - last.clientX, event.clientY - last.clientY);
    last = event;
  });
  stage.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoom.value -= event.deltaY / 500;
    place();
  });
  stage.addEventListener("keydown", (event) => {
    const steps = { ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, -8], ArrowDown: [0, 8] };
    if (!steps[event.key]) return;
    event.preventDefault();
    move(...steps[event.key]);
  });
}

// Tags in use: a click adds the tag to the field, or takes it out again.
for (const group of document.querySelectorAll("[data-tags]")) {
  const field = document.getElementById(group.dataset.tags);
  const same = (a, b) => a.toLowerCase() === b.toLowerCase();
  const read = () => field.value.split(",").map((tag) => tag.trim()).filter(Boolean);
  const show = () => {
    for (const button of group.children) {
      const used = read().some((tag) => same(tag, button.textContent));
      button.setAttribute("aria-pressed", used);
    }
  };
  group.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const others = read().filter((tag) => !same(tag, button.textContent));
    const used = others.length < read().length;
    field.value = (used ? others : [...others, button.textContent]).join(", ");
    show();
  });
  field.addEventListener("input", show);
  group.hidden = false;
  show();
}

// Deleting something asks first. The button says what it is about.
const dialog = document.getElementById("confirm");
document.addEventListener("submit", (event) => {
  const button = event.submitter;
  if (!button?.dataset.confirm || button.dataset.agreed) return;
  event.preventDefault();
  dialog.querySelector("p").textContent = button.dataset.confirm;
  dialog.querySelector("[value=yes]").textContent = button.dataset.yes ?? "Remove";
  dialog.returnValue = "";
  dialog.addEventListener(
    "close",
    () => {
      if (dialog.returnValue !== "yes") return;
      button.dataset.agreed = "yes";
      event.target.requestSubmit(button);
    },
    { once: true },
  );
  dialog.showModal();
  dialog.querySelector("[value=no]").focus();
});

// File fields: our own button, because the browser labels its own in another language.
for (const input of document.querySelectorAll(".file input")) {
  const name = input.parentElement.lastElementChild;
  const none = name.textContent;
  input.addEventListener("change", () => {
    name.textContent = [...input.files].map((file) => file.name).join(", ") || none;
  });
}
