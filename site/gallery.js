// With no dialog or image decoding support, each thumbnail still links to the original.
const viewer = document.querySelector("dialog");
const shots = [...document.querySelectorAll(".strip a")];

if (viewer?.showModal && Image.prototype.decode && shots.length) {
  const frame = viewer.querySelector(".frame");
  const zoom = viewer.querySelector(".zoom");
  const caption = viewer.querySelector("#caption");
  const position = viewer.querySelector("#position");
  const status = viewer.querySelector('[role="status"]');
  const retry = viewer.querySelector(".notice button");
  const nearby = new Map();
  const wrap = i => (i + shots.length) % shots.length;
  const source = (i, original) => original ? shots[i].href : shots[i].dataset.detail;
  let index = 0;
  let full = false;
  let revision = 0;
  let timer;
  let start;

  function prepare(i, original, priority) {
    const url = source(i, original);
    const cached = nearby.get(url);
    if (cached) return cached;

    const image = new Image();
    image.alt = shots[i].querySelector("img").alt;
    image.fetchPriority = priority;
    image.src = url;
    const ready = image.decode().then(() => image);
    nearby.set(url, ready);
    ready.catch(() => {
      if (nearby.get(url) === ready) nearby.delete(url);
    });
    return ready;
  }

  function warmNeighbours() {
    const neighbours = [wrap(index - 1), wrap(index + 1)];
    const keep = [index, ...neighbours].map(i => source(i, full));
    for (const key of nearby.keys()) {
      if (!keep.includes(key)) nearby.delete(key);
    }
    const connection = navigator.connection;
    if (full || connection?.saveData || connection?.effectiveType?.includes("2g")) return;
    for (const i of neighbours) prepare(i, false, "low");
  }

  function clearNotice() {
    clearTimeout(timer);
    status.textContent = "";
    retry.hidden = true;
  }

  function setMode(original) {
    frame.classList.toggle("full", original);
    zoom.querySelector("use").setAttribute("href", "assets/icons.svg#" + (original ? "zoom-in" : "screen-normal"));
    zoom.title = original ? "Збільшити переклад" : "Показати весь кадр";
    zoom.setAttribute("aria-label", zoom.title);
  }

  async function show(i, original = full) {
    // Navigate from the requested index even when the previous request is still pending.
    index = wrap(i);
    full = original;
    const ticket = ++revision;
    clearNotice();
    timer = setTimeout(() => { status.textContent = "Завантаження…"; }, 300);
    let image;
    try {
      image = await prepare(index, full, "high");
    } catch {
      if (ticket !== revision || !viewer.open) return;
      clearNotice();
      status.textContent = "Не вдалося відкрити знімок.";
      retry.hidden = false;
      return;
    }
    if (ticket !== revision || !viewer.open) return;

    // Commit the decoded image, crop and labels together, never resize the outgoing frame.
    clearNotice();
    frame.querySelector("img")?.remove();
    frame.prepend(image);
    setMode(full);
    caption.textContent = shots[index].dataset.caption;
    position.textContent = (index + 1) + " / " + shots.length;
    warmNeighbours();
  }

  shots.forEach((link, i) => link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    viewer.showModal();
    show(i, false);
  }));

  viewer.querySelector(".close").onclick = () => viewer.close();
  viewer.querySelector(".prev").onclick = () => show(index - 1);
  viewer.querySelector(".next").onclick = () => show(index + 1);
  retry.onclick = () => {
    viewer.querySelector(".next").focus({ preventScroll: true });
    show(index);
  };
  zoom.onclick = () => show(index, !frame.classList.contains("full"));
  viewer.addEventListener("close", () => {
    if (viewer.open) return;
    revision++;
    clearNotice();
    nearby.clear();
    start = null;
    frame.querySelector("img")?.remove();
    setMode(false);
    caption.textContent = "Скріншоти з гри";
    position.textContent = "";
  });
  viewer.addEventListener("click", event => {
    if (event.target === viewer) viewer.close();
  });
  viewer.addEventListener("keydown", event => {
    if (event.key === "ArrowLeft") show(index - 1);
    if (event.key === "ArrowRight") show(index + 1);
  });
  frame.addEventListener("touchstart", event => {
    start = event.touches.length === 1 ? event.touches[0] : null;
  }, { passive: true });
  frame.addEventListener("touchcancel", () => { start = null; });
  frame.addEventListener("touchend", event => {
    if (!start || window.visualViewport?.scale > 1) return;
    const delta = event.changedTouches[0].clientX - start.clientX;
    const vertical = event.changedTouches[0].clientY - start.clientY;
    if (Math.abs(delta) > Math.max(50, Math.abs(vertical))) show(index - Math.sign(delta));
    start = null;
  });
}
