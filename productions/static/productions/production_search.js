const field = document.getElementById("production-search-field");
const input = document.getElementById("production-search");
const cards = document.querySelectorAll("#production-cards .card");
const none = document.getElementById("production-no-match");

field.hidden = false;
input.addEventListener("input", () => {
  const query = input.value.trim().toLowerCase();
  let shown = 0;
  cards.forEach((card) => {
    const match = card.dataset.title.includes(query);
    card.hidden = !match;
    if (match) shown += 1;
  });
  none.hidden = shown > 0;
});
