// Example chips fill the form and run it; while it runs, the form is locked and the elapsed seconds count up;
// the response route gets the browser-measured total.
(function () {
  const form = document.querySelector(".review-form");
  if (!form) return;
  const exampleField = form.querySelector('input[name="example"]');

  form.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const inputs = JSON.parse(chip.dataset.inputs || "{}");
      form.querySelectorAll("[data-file-note]").forEach((n) => (n.textContent = ""));
      for (const [name, value] of Object.entries(inputs)) {
        const el = form.elements.namedItem(name);
        if (!el) continue;
        if (el.type === "file") {
          const note = form.querySelector(`[data-file-note="${name}"]`);
          if (note) note.textContent = `Using example file ${value}`;
        } else if (el.type === "checkbox") {
          el.checked = ["on", "true", "yes"].includes(String(value).toLowerCase());
        } else {
          el.value = value;
        }
      }
      exampleField.value = chip.dataset.example;
      htmx.trigger(form, "submit");
    });
  });

  form.addEventListener("input", () => {
    exampleField.value = "";
    form.querySelectorAll("[data-file-note]").forEach((n) => (n.textContent = ""));
  });

  const answer = document.getElementById("answer");
  const elapsed = document.querySelector("#answer-wrap [data-elapsed]");
  const bar = document.querySelector('#answer-wrap [role="progressbar"]');
  const run = form.querySelector(".run");
  let started = 0;
  let ticker = 0;

  function tick() {
    const s = Math.floor((performance.now() - started) / 1000);
    elapsed.textContent = `${s} s`;
    bar.setAttribute("aria-valuetext", `${s} seconds`);
  }

  function busy(on) {
    clearInterval(ticker);
    answer.setAttribute("aria-busy", String(on));
    run.disabled = on;
    run.textContent = on ? "Running…" : "Run";
    form.querySelectorAll(".chip").forEach((c) => (c.disabled = on));
    if (on) {
      tick();
      ticker = setInterval(tick, 1000);
    }
  }

  form.addEventListener("htmx:beforeRequest", () => {
    started = performance.now();
    busy(true);
  });
  ["htmx:afterRequest", "htmx:sendError", "htmx:timeout", "htmx:abort"].forEach((name) =>
    form.addEventListener(name, () => busy(false)));
  document.body.addEventListener("htmx:afterSwap", (e) => {
    const result = e.detail.target.querySelector(".result");
    if (!result || !started) return;
    const total = (performance.now() - started) / 1000;
    const server = Number(result.dataset.serverMs || 0) / 1000;
    const totalEl = result.querySelector(".route-total");
    if (totalEl) totalEl.textContent = `${total.toFixed(2)} s`;
    const hop = result.querySelector('[data-hop="device"]');
    if (hop) hop.textContent = `${Math.max(total - server, 0).toFixed(2)} s`;
  });
})();
