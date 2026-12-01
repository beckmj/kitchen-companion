const chatTab = document.querySelector("#chat-tab");
const recipesTab = document.querySelector("#recipes-tab");
const planTab = document.querySelector("#plan-tab");
const chatPanel = document.querySelector("#chat-panel");
const recipesPanel = document.querySelector("#recipes-panel");
const planPanel = document.querySelector("#plan-panel");
const recipeStatus = document.querySelector("#recipe-status");
const searchForm = document.querySelector("#search-form");
const recipeList = document.querySelector("#recipe-list");
const previousPage = document.querySelector("#previous-page");
const nextPage = document.querySelector("#next-page");
const pageLabel = document.querySelector("#page-label");
const addDialog = document.querySelector("#add-dialog");
const addForm = document.querySelector("#add-form");
const addStatus = document.querySelector("#add-status");
const ingredients = document.querySelector("#ingredients");
const deleteDialog = document.querySelector("#delete-dialog");
const deleteMessage = document.querySelector("#delete-message");
const deleteStatus = document.querySelector("#delete-status");
let ready = false;
let loading = false;
let offset = 0;
let hasNext = false;
let selectedRecipe = null;
let filters = { search: "", rating: 0, maxPrep: null };
const pageSize = 20;

function showPanel(panel) {
  for (const [name, tab, section] of [
    ["chat", chatTab, chatPanel], ["recipes", recipesTab, recipesPanel], ["plan", planTab, planPanel]
  ]) {
    const active = name === panel;
    section.hidden = !active;
    tab.classList.toggle("active", active);
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  document.querySelector("#reset").hidden = panel !== "chat";
  if (panel === "recipes" && ready && !loading) loadRecipes();
  if (panel === "plan") loadCurrentPlan();
}

chatTab.addEventListener("click", () => showPanel("chat"));
recipesTab.addEventListener("click", () => showPanel("recipes"));
planTab.addEventListener("click", () => showPanel("plan"));

window.addEventListener("pywebviewready", () => {
  ready = true;
  document.querySelector("#open-add").disabled = false;
  searchForm.querySelector("button").disabled = false;
  recipeStatus.textContent = "";
  if (!recipesPanel.hidden) loadRecipes();
});

function setLoading(value) {
  loading = value;
  searchForm.querySelector("button").disabled = value || !ready;
  document.querySelector("#open-add").disabled = value || !ready;
  previousPage.disabled = value || offset === 0;
  nextPage.disabled = value || !hasNext;
  recipeList.querySelectorAll("button, select, input").forEach(element => { element.disabled = value; });
}

async function loadRecipes() {
  if (!ready || loading) return;
  setLoading(true);
  recipeStatus.textContent = "Loading recipes...";
  try {
    const result = await window.pywebview.api.search_recipes(filters.search, filters.rating, filters.maxPrep, offset);
    if (!result.success) throw new Error(result.message);
    if (offset > 0 && result.recipes.length === 0) {
      offset = Math.max(0, offset - pageSize);
      setLoading(false);
      await loadRecipes();
      return;
    }
    hasNext = result.recipes.length > pageSize;
    recipeList.replaceChildren();
    result.recipes.slice(0, pageSize).forEach(recipe => recipeList.append(makeRecipeCard(recipe)));
    recipeStatus.textContent = result.recipes.length ? "" : "No recipes found. Try a different search or add one.";
    pageLabel.textContent = `Page ${Math.floor(offset / pageSize) + 1}`;
  } catch (error) {
    recipeStatus.textContent = error instanceof Error ? error.message : "Could not load recipes.";
  } finally {
    setLoading(false);
  }
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function localToday() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

async function updateRecipe(action) {
  setLoading(true);
  recipeStatus.textContent = "Saving...";
  try {
    const result = await action();
    if (!result.success) throw new Error(result.message);
    setLoading(false);
    await loadRecipes();
    if (!recipeStatus.textContent) recipeStatus.textContent = result.message;
  } catch (error) {
    recipeStatus.textContent = error instanceof Error ? error.message : "Could not update recipe.";
    setLoading(false);
  }
}

function makeRecipeCard(recipe) {
  const card = element("article", null, "recipe-card");
  const top = element("div", null, "recipe-card-top");
  const title = element("h3", recipe.name);
  const remove = element("button", "Delete", "danger-button");
  remove.type = "button";
  remove.setAttribute("aria-label", `Delete ${recipe.name}`);
  remove.addEventListener("click", () => {
    selectedRecipe = recipe.name;
    deleteMessage.textContent = `Delete "${recipe.name}"? This cannot be undone.`;
    deleteStatus.textContent = "";
    deleteDialog.showModal();
  });
  top.append(title, remove);
  card.append(top);
  if (recipe.description) card.append(element("p", recipe.description));
  card.append(element("p", `Prep: ${recipe.prep_time_minutes} min · Source: ${recipe.source || "Not specified"}`, "recipe-meta"));
  const details = element("details");
  details.append(element("summary", "Ingredients"));
  const list = element("ul");
  recipe.ingredients.forEach(ingredient => {
    const text = ingredient && typeof ingredient === "object"
      ? [ingredient.quantity, ingredient.unit, ingredient.name].filter(value => value !== null && value !== undefined && value !== "").join(" ")
      : String(ingredient);
    list.append(element("li", text));
  });
  if (!recipe.ingredients.length) list.append(element("li", "No ingredients listed."));
  details.append(list);
  card.append(details);

  const controls = element("div", null, "recipe-controls");
  const ratingLabel = element("label", "Rating");
  const rating = element("select");
  rating.setAttribute("aria-label", `Rating for ${recipe.name}`);
  for (let value = 0; value <= 5; value++) {
    const option = element("option", value ? `${value} ${value === 1 ? "star" : "stars"}` : "Unrated");
    option.value = String(value);
    option.selected = value === recipe.rating;
    rating.append(option);
  }
  rating.addEventListener("change", () => updateRecipe(() => window.pywebview.api.rate_recipe(recipe.name, Number(rating.value))));
  ratingLabel.append(rating);
  const dateLabel = element("label", "Last served");
  const date = element("input");
  date.type = "date";
  date.value = recipe.last_served || "";
  date.setAttribute("aria-label", `Last served for ${recipe.name}`);
  const saveDate = element("button", "Save date");
  saveDate.type = "button";
  saveDate.addEventListener("click", () => {
    if (!date.value) { recipeStatus.textContent = "Choose a last-served date."; return; }
    updateRecipe(() => window.pywebview.api.set_recipe_served(recipe.name, date.value));
  });
  const today = element("button", "Served today");
  today.type = "button";
  today.addEventListener("click", () => updateRecipe(() => window.pywebview.api.set_recipe_served(recipe.name, localToday())));
  dateLabel.append(date);
  controls.append(ratingLabel, dateLabel, saveDate, today);
  card.append(controls);
  return card;
}

searchForm.addEventListener("submit", event => {
  event.preventDefault();
  const prep = document.querySelector("#max-prep").value;
  filters = { search: document.querySelector("#search").value, rating: Number(document.querySelector("#min-rating").value), maxPrep: prep === "" ? null : Number(prep) };
  offset = 0; hasNext = false;
  loadRecipes();
});
previousPage.addEventListener("click", () => { offset = Math.max(0, offset - pageSize); loadRecipes(); });
nextPage.addEventListener("click", () => { if (hasNext) { offset += pageSize; loadRecipes(); } });

function addIngredient() {
  const row = element("div", null, "ingredient-row");
  const name = element("input"); name.placeholder = "Ingredient"; name.setAttribute("aria-label", "Ingredient name"); name.required = true;
  const quantity = element("input"); quantity.type = "number"; quantity.min = "0"; quantity.step = "any"; quantity.placeholder = "Qty"; quantity.setAttribute("aria-label", "Ingredient quantity"); quantity.required = true;
  const unit = element("input"); unit.placeholder = "Unit"; unit.setAttribute("aria-label", "Ingredient unit");
  const remove = element("button", "Remove"); remove.type = "button"; remove.setAttribute("aria-label", "Remove ingredient");
  remove.addEventListener("click", () => { if (ingredients.children.length > 1) row.remove(); });
  row.append(name, quantity, unit, remove);
  ingredients.append(row);
}

document.querySelector("#open-add").addEventListener("click", () => {
  addForm.reset();
  ingredients.replaceChildren();
  addIngredient();
  addStatus.textContent = "";
  addDialog.showModal();
});
document.querySelector("#add-ingredient").addEventListener("click", addIngredient);
document.querySelector("#close-add").addEventListener("click", () => addDialog.close());
document.querySelector("#cancel-add").addEventListener("click", () => addDialog.close());
addForm.addEventListener("submit", async event => {
  event.preventDefault();
  const fields = new FormData(addForm);
  const recipe = {
    name: fields.get("name"), description: fields.get("description"),
    prep_time_minutes: Number(fields.get("prep_time_minutes")), source: fields.get("source"),
    ingredients: Array.from(ingredients.children, row => {
      const inputs = row.querySelectorAll("input");
      return { name: inputs[0].value, quantity: Number(inputs[1].value), unit: inputs[2].value };
    })
  };
  const save = addForm.querySelector('button[type="submit"]');
  save.disabled = true;
  addStatus.textContent = "Saving...";
  try {
    const result = await window.pywebview.api.add_recipe(recipe);
    if (!result.success) throw new Error(result.message);
    addDialog.close();
    await loadRecipes();
    if (!recipeStatus.textContent) recipeStatus.textContent = result.message;
  } catch (error) {
    addStatus.textContent = error instanceof Error ? error.message : "Could not save recipe.";
  } finally {
    save.disabled = false;
  }
});

document.querySelector("#cancel-delete").addEventListener("click", () => deleteDialog.close());
document.querySelector("#confirm-delete").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  deleteStatus.textContent = "Deleting...";
  try {
    const result = await window.pywebview.api.delete_recipe(selectedRecipe);
    if (!result.success) throw new Error(result.message);
    deleteDialog.close();
    await loadRecipes();
    if (!recipeStatus.textContent) recipeStatus.textContent = result.message;
  } catch (error) {
    deleteStatus.textContent = error instanceof Error ? error.message : "Could not delete recipe.";
  } finally {
    button.disabled = false;
  }
});
