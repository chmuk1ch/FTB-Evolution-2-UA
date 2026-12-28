// Without <dialog> the thumbnails remain direct links to full-size screenshots.
const viewer = document.querySelector("dialog");
const shots = [...document.querySelectorAll(".strip a")];

if (viewer.showModal) {
  const frame = viewer.querySelector(".frame");
  const photo = frame.querySelector("img");
  const zoom = viewer.querySelector(".zoom");
  const caption = viewer.querySelector("#caption");
  const position = viewer.querySelector("#position");
  let index = 0;
  let start;

  function setScale(full) {
    frame.classList.toggle("full", full);
    zoom.querySelector("use").setAttribute("href", "assets/icons.svg#" + (full ? "zoom-in" : "screen-normal"));
    zoom.setAttribute("aria-label", full ? "Збільшити переклад" : "Показати весь кадр");
    zoom.title = zoom.getAttribute("aria-label");
  }

  function show(i) {
    index = (i + shots.length) % shots.length;
    const link = shots[index];
    photo.src = link.href;
    photo.alt = link.querySelector("img").alt;
    frame.style.setProperty("--zoom", link.style.getPropertyValue("--zoom"));
    frame.style.setProperty("--reading", link.dataset.reading);
    caption.textContent = link.dataset.caption;
    position.textContent = (index + 1) + " / " + shots.length;
    setScale(false);
  }

  shots.forEach((link, i) => link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    show(i);
    viewer.showModal();
  }));

  viewer.querySelector(".close").onclick = () => viewer.close();
  viewer.querySelector(".prev").onclick = () => show(index - 1);
  viewer.querySelector(".next").onclick = () => show(index + 1);
  zoom.onclick = () => setScale(!frame.classList.contains("full"));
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
  frame.addEventListener("touchend", event => {
    if (!start || window.visualViewport?.scale > 1) return;
    const delta = event.changedTouches[0].clientX - start.clientX;
    const vertical = event.changedTouches[0].clientY - start.clientY;
    if (Math.abs(delta) > Math.max(50, Math.abs(vertical))) show(index - Math.sign(delta));
    start = null;
  });
}
