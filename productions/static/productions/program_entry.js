/* Program entry on the production page: bio autosave, character count, and photo crop.
   Inputs: markup in productions/detail.html (#program-entry). Output: POSTs to the bio endpoint and fills the crop_* fields.
   Without JS the forms still submit normally. */
(function () {
  const root = document.getElementById("program-entry");
  if (!root) return;

  function initBio() {
    const form = root.querySelector(".entry-bio");
    const textarea = form.querySelector("textarea");
    const count = form.querySelector("[data-count]");
    const status = form.querySelector(".entry-save-status");
    const tape = root.querySelector("summary .tape");
    const missing = root.querySelector("[data-missing]");
    const DEBOUNCE_MS = 800;
    const RETRY_MS = 3000;
    let timer = null;
    let saving = false;
    let lastSaved = textarea.value;

    form.querySelector(".entry-save").hidden = true;

    function setComplete(complete, stillNeeded) {
      tape.textContent = complete ? "Done" : "To do";
      tape.classList.toggle("go", complete);
      missing.textContent = stillNeeded;
      missing.parentElement.hidden = !stillNeeded;
    }

    function schedule(delay) {
      clearTimeout(timer);
      timer = setTimeout(save, delay);
    }

    async function save(options) {
      clearTimeout(timer);
      if (saving || textarea.value === lastSaved) return;
      saving = true;
      const sent = textarea.value;
      status.textContent = "Saving…";
      try {
        const response = await fetch(form.action, {
          method: "POST",
          body: new URLSearchParams(new FormData(form)),
          headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
          credentials: "same-origin",
          keepalive: Boolean(options && options.keepalive),
        });
        const data = await response.json().catch(() => ({}));
        if (response.status === 400) {
          status.textContent = data.error || "Couldn't save this bio.";
          return;
        }
        if (!response.ok || !data.saved) throw new Error("save failed");
        lastSaved = sent;
        setComplete(data.complete, data.missing);
        status.textContent = "Saved";
      } catch (error) {
        status.textContent = "Couldn't save — retrying";
        schedule(RETRY_MS);
        return;
      } finally {
        saving = false;
      }
      if (textarea.value !== lastSaved) schedule(DEBOUNCE_MS);
    }

    textarea.addEventListener("input", () => {
      count.textContent = textarea.value.length;
      status.textContent = "";
      schedule(DEBOUNCE_MS);
    });
    textarea.addEventListener("blur", () => save());
    window.addEventListener("pagehide", () => save({ keepalive: true }));
  }

  function initCrop() {
    const form = root.querySelector(".entry-photo");
    const input = form.querySelector("input[type=file]");
    const cropper = form.querySelector(".cropper");
    const frame = cropper.querySelector(".cropper-frame");
    const image = frame.querySelector("img");
    const zoom = cropper.querySelector("input[type=range]");
    const note = form.querySelector(".entry-photo-note");
    const fields = {
      x: form.elements.crop_x,
      y: form.elements.crop_y,
      size: form.elements.crop_size,
    };
    const maxBytes = Number(form.dataset.maxBytes);
    const acceptedTypes = input.accept.split(",").map((type) => type.trim());
    const MAX_ZOOM = 4;
    let objectUrl = null;
    let box = null;

    function clearCrop() {
      cropper.hidden = true;
      Object.values(fields).forEach((field) => { field.value = ""; });
      box = null;
    }

    function refuse() {
      clearCrop();
      note.textContent = "That file cannot be used as a photo. Export it as a JPEG or PNG and try again.";
      input.value = "";
    }

    function clamp(value, low, high) {
      return Math.max(low, Math.min(high, value));
    }

    function render() {
      const viewport = frame.clientWidth;
      const scale = viewport / box.size;
      image.style.width = image.naturalWidth * scale + "px";
      image.style.height = image.naturalHeight * scale + "px";
      image.style.transform = "translate(" + -box.x * scale + "px, " + -box.y * scale + "px)";
      zoom.value = Math.min(image.naturalWidth, image.naturalHeight) / box.size;
      fields.x.value = Math.round(box.x);
      fields.y.value = Math.round(box.y);
      fields.size.value = Math.round(box.size);
    }

    function setBox(x, y, size) {
      const shortSide = Math.min(image.naturalWidth, image.naturalHeight);
      const nextSize = clamp(size, shortSide / MAX_ZOOM, shortSide);
      box = {
        size: nextSize,
        x: clamp(x, 0, image.naturalWidth - nextSize),
        y: clamp(y, 0, image.naturalHeight - nextSize),
      };
      render();
    }

    function zoomTo(factor) {
      const shortSide = Math.min(image.naturalWidth, image.naturalHeight);
      const size = shortSide / clamp(factor, 1, MAX_ZOOM);
      const centerX = box.x + box.size / 2;
      const centerY = box.y + box.size / 2;
      setBox(centerX - size / 2, centerY - size / 2, size);
    }

    input.addEventListener("change", () => {
      clearCrop();
      note.textContent = "";
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = null;
      const file = input.files[0];
      if (!file) return;
      if (maxBytes && file.size > maxBytes) {
        note.textContent = "That photo is larger than " + Math.round(maxBytes / 1048576) + " MB. Choose a smaller file.";
        input.value = "";
        return;
      }
      if (file.type && !acceptedTypes.includes(file.type)) {
        refuse();
        return;
      }
      objectUrl = URL.createObjectURL(file);
      image.onload = () => {
        cropper.hidden = false;
        const shortSide = Math.min(image.naturalWidth, image.naturalHeight);
        setBox((image.naturalWidth - shortSide) / 2, (image.naturalHeight - shortSide) / 2, shortSide);
      };
      image.onerror = refuse;
      image.src = objectUrl;
    });

    let drag = null;
    frame.addEventListener("pointerdown", (event) => {
      if (!box) return;
      frame.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, clientX: event.clientX, clientY: event.clientY, x: box.x, y: box.y };
    });
    frame.addEventListener("pointermove", (event) => {
      if (!drag || event.pointerId !== drag.id) return;
      const scale = frame.clientWidth / box.size;
      setBox(drag.x - (event.clientX - drag.clientX) / scale, drag.y - (event.clientY - drag.clientY) / scale, box.size);
    });
    const endDrag = (event) => { if (drag && event.pointerId === drag.id) drag = null; };
    frame.addEventListener("pointerup", endDrag);
    frame.addEventListener("pointercancel", endDrag);

    frame.addEventListener("keydown", (event) => {
      if (!box) return;
      const step = box.size * (event.shiftKey ? 0.2 : 0.05);
      const zoomFactor = Math.min(image.naturalWidth, image.naturalHeight) / box.size;
      const moves = {
        ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step],
      };
      if (moves[event.key]) {
        setBox(box.x + moves[event.key][0], box.y + moves[event.key][1], box.size);
      } else if (event.key === "+" || event.key === "=") {
        zoomTo(zoomFactor * 1.1);
      } else if (event.key === "-" || event.key === "_") {
        zoomTo(zoomFactor / 1.1);
      } else {
        return;
      }
      event.preventDefault();
    });

    zoom.addEventListener("input", () => { if (box) zoomTo(Number(zoom.value)); });
    window.addEventListener("resize", () => { if (box) render(); });
    root.addEventListener("toggle", () => { if (box && root.open) render(); });
  }

  initBio();
  initCrop();
})();
