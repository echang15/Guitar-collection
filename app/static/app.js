// Confirm destructive actions.
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (e) => {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
  });
});

// Gallery: clicking a thumbnail swaps the main photo.
const mainImg = document.getElementById("main-photo");
if (mainImg) {
  const link = document.getElementById("main-photo-link");
  const caption = document.getElementById("main-caption");
  document.querySelectorAll(".thumb img").forEach((img) => {
    img.addEventListener("click", () => {
      mainImg.src = img.dataset.full;
      link.href = img.dataset.full;
      caption.textContent = img.dataset.caption;
    });
  });
}

// Show archive fields only when status is "archived".
const status = document.getElementById("f-status");
const archiveFields = document.getElementById("archive-fields");
if (status && archiveFields) {
  const sync = () => { archiveFields.hidden = status.value !== "archived"; };
  status.addEventListener("change", sync);
  sync();
}

// File inputs: show chosen file names; support drag and drop.
document.querySelectorAll(".dropzone").forEach((zone) => {
  const input = zone.querySelector("input[type=file]");
  const label = zone.querySelector("span");
  const original = label.textContent;
  const update = () => {
    const n = input.files.length;
    label.textContent = n ? `${n} photo${n > 1 ? "s" : ""} selected` : original;
  };
  input.addEventListener("change", update);
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("over");
    input.files = e.dataTransfer.files;
    update();
  });
});

// Collages: click the photo to tag a guitar at that spot.
const tagStage = document.getElementById("tag-stage");
if (tagStage) {
  const img = document.getElementById("tag-img");
  const pop = document.getElementById("tag-pop");
  const select = document.getElementById("tag-guitar");
  const filter = document.getElementById("tag-filter");
  const options = [...select.options];

  img.addEventListener("click", (e) => {
    const r = img.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * 100;
    const y = ((e.clientY - r.top) / r.height) * 100;
    document.getElementById("tag-x").value = x.toFixed(2);
    document.getElementById("tag-y").value = y.toFixed(2);
    pop.hidden = false;
    // Place the form next to the click, kept inside the photo.
    const left = Math.min(Math.max(e.clientX - r.left + 12, 0), Math.max(r.width - pop.offsetWidth, 0));
    const top = Math.min(Math.max(e.clientY - r.top + 12, 0), Math.max(r.height - pop.offsetHeight, 0));
    pop.style.left = left + "px";
    pop.style.top = top + "px";
    filter.value = "";
    options.forEach((o) => (o.hidden = false));
    filter.focus();
  });
  filter.addEventListener("input", () => {
    const q = filter.value.toLowerCase();
    let first = null;
    options.forEach((o) => {
      o.hidden = !o.text.toLowerCase().includes(q);
      if (!o.hidden && !first) first = o;
    });
    if (first) select.value = first.value;
  });
  filter.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); if (select.value) pop.requestSubmit(); }
    if (e.key === "ArrowDown") { e.preventDefault(); select.focus(); }
  });
  select.addEventListener("dblclick", () => select.value && pop.requestSubmit());
  document.getElementById("tag-cancel").addEventListener("click", () => (pop.hidden = true));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") pop.hidden = true; });

  // Hovering a tagged guitar in the list highlights its pin, and the reverse.
  const pins = [...tagStage.querySelectorAll(".tag-pin")];
  const rows = [...document.querySelectorAll(".tag-list li")];
  const mark = (id, on) => {
    pins.concat(rows).forEach((el) => {
      if (el.dataset.guitar === id) el.classList.toggle("is-hover", on);
    });
    pins.forEach((p) => p.dataset.guitar === id && p.querySelector(".tag-label").style.setProperty("opacity", on ? 1 : ""));
  };
  pins.concat(rows).forEach((el) => {
    el.addEventListener("mouseenter", () => mark(el.dataset.guitar, true));
    el.addEventListener("mouseleave", () => mark(el.dataset.guitar, false));
  });
}

// Bulk delete: checkboxes tied to a form[data-bulk] by their form= attribute.
document.querySelectorAll("form[data-bulk]").forEach((form) => {
  const boxes = [...document.querySelectorAll(`input[type=checkbox][form="${form.id}"]`)];
  const all = form.querySelector("[data-select-all]");
  const count = form.querySelector("[data-bulk-count]");
  const submit = form.querySelector("[data-bulk-submit]");
  const hint = count.textContent;
  const sync = () => {
    const n = boxes.filter((b) => b.checked).length;
    submit.hidden = n === 0;
    submit.textContent = `Delete ${n} selected`;
    count.textContent = n ? `${n} of ${boxes.length} selected` : hint;
    all.checked = n > 0 && n === boxes.length;
    all.indeterminate = n > 0 && n < boxes.length;
    boxes.forEach((b) => b.closest(".thumb, .card-wrap")?.classList.toggle("is-selected", b.checked));
  };
  boxes.forEach((b) => {
    b.addEventListener("change", sync);
    b.addEventListener("click", (e) => e.stopPropagation()); // don't open or swap the photo
  });
  all.addEventListener("change", () => { boxes.forEach((b) => (b.checked = all.checked)); sync(); });
  sync();
});
