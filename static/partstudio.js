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
