const planStatus = document.querySelector("#plan-status");
const planContent = document.querySelector("#plan-content");
const planMeals = document.querySelector("#plan-meals");
const grocerySection = document.querySelector("#grocery-section");
const groceryList = document.querySelector("#grocery-list");
const groceryWarnings = document.querySelector("#grocery-warnings");
const groceryForm = document.querySelector("#grocery-form");
const groceryName = document.querySelector("#grocery-name");
const groceryQuantity = document.querySelector("#grocery-quantity");
const groceryUnit = document.querySelector("#grocery-unit");
let planReady = false;
let planLoading = false;
let planSaving = false;
let planReloadPending = false;

window.addEventListener("pywebviewready", () => {
  planReady = true;
  if (!planPanel.hidden) loadCurrentPlan();
});

async function loadCurrentPlan(message) {
  if (!planReady || planLoading) return;
  if (planSaving) {
    planReloadPending = true;
    return;
  }
  planLoading = true;
  try {
    const result = await window.pywebview.api.current_plan();
    if (!result.success) throw new Error(result.message);
    renderCurrentPlan(result.plan);
    renderGroceryList(result.grocery_list);
    planContent.hidden = !result.plan;
    grocerySection.hidden = false;
    if (message) planStatus.textContent = message;
    else if (!result.plan) planStatus.textContent = "No current plan yet. Ask the chatbot to mark a meal plan as current.";
    else planStatus.textContent = result.plan.start_date ? `Starting ${result.plan.start_date}` : "";
  } catch (error) {
    planContent.hidden = true;
    grocerySection.hidden = true;
    planStatus.textContent = error instanceof Error ? error.message : "Could not load the current plan.";
  } finally {
    planLoading = false;
  }
}

function renderCurrentPlan(plan) {
  planMeals.replaceChildren();
  if (!plan) return;
  const meals = [];
  if (Array.isArray(plan.recipes)) {
    plan.recipes.forEach(recipe => meals.push([recipe.day_of_week, recipe]));
  } else if (Array.isArray(plan.days)) {
    plan.days.forEach(day => {
      for (const type of ["breakfast", "lunch", "dinner"]) {
        if (day[type]) meals.push([day.day_of_week, day[type]]);
      }
    });
  }
  for (const [day, meal] of meals) {
    if (!meal || typeof meal !== "object") throw new Error("The current plan contains an invalid meal.");
    const row = element("tr");
    row.append(element("td", day || "Not specified"));
    row.append(element("td", meal.recipe_name || meal.name || "Not specified"));
    row.append(element("td", meal.source || "Not specified"));
    planMeals.append(row);
  }
  if (!meals.length) {
    const row = element("tr");
    const cell = element("td", "No meals are listed in this plan.");
    cell.colSpan = 3;
    row.append(cell);
    planMeals.append(row);
  }
}

function renderGroceryList(grocery) {
  groceryList.replaceChildren();
  groceryWarnings.replaceChildren();
  if (!grocery || !Array.isArray(grocery.items)) throw new Error("The saved grocery list is invalid.");
  if (Array.isArray(grocery.warnings)) {
    grocery.warnings.forEach(warning => groceryWarnings.append(element("p", warning, "grocery-warning")));
  }
  if (!grocery.items.length) {
    groceryList.append(element("p", "Your grocery list is empty. Add an item above or mark a plan as current."));
    return;
  }

  const groups = new Map();
  for (const item of grocery.items) {
    if (!item || typeof item !== "object" || typeof item.name !== "string" || !Number.isInteger(item.id)) {
      throw new Error("The saved grocery list contains an invalid item.");
    }
    const aisle = item.aisle || "Other";
    if (!groups.has(aisle)) groups.set(aisle, []);
    groups.get(aisle).push(item);
  }
  for (const [aisle, items] of groups) {
    const group = element("section", null, "grocery-group");
    group.append(element("h4", aisle));
    const list = element("ul");
    for (const item of items) {
      const row = element("li");
      const label = element("label");
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.checked = item.checked === true;
      const text = [item.quantity, item.unit, item.name]
        .filter(value => value !== undefined && value !== null && value !== "").join(" ");
      checkbox.addEventListener("change", () => saveGrocerySelection(checkbox, item.id));
      label.append(checkbox, element("span", text));
      row.append(label);
      if (item.source === "manual") row.append(element("span", "Added", "grocery-tag"));
      const remove = element("button", "×", "grocery-remove");
      remove.type = "button";
      remove.title = `Remove ${item.name}`;
      remove.setAttribute("aria-label", `Remove ${item.name}`);
      remove.addEventListener("click", () => removeGroceryItem(item.id));
      row.append(remove);
      list.append(row);
    }
    group.append(list);
    groceryList.append(group);
  }
}

function setGroceryControlsDisabled(disabled) {
  groceryList.querySelectorAll("input, button").forEach(control => { control.disabled = disabled; });
  groceryForm.querySelectorAll("input, button").forEach(control => { control.disabled = disabled; });
}

async function runGroceryAction(action, busyMessage, fallbackError) {
  planSaving = true;
  setGroceryControlsDisabled(true);
  planStatus.textContent = busyMessage;
  let ok = false;
  let message = "";
  try {
    const result = await action();
    if (!result.success) throw new Error(result.message);
    ok = true;
    message = result.message || "";
  } catch (error) {
    message = error instanceof Error ? error.message : fallbackError;
  } finally {
    planSaving = false;
    planReloadPending = false;
    setGroceryControlsDisabled(false);
  }
  return { ok, message };
}

async function saveGrocerySelection(checkbox, itemId) {
  const checked = checkbox.checked;
  const { ok, message } = await runGroceryAction(
    () => window.pywebview.api.set_grocery_item_checked(itemId, checked),
    "Saving grocery selection...", "Could not save grocery selection.");
  if (ok) planStatus.textContent = "";
  else {
    checkbox.checked = !checked;
    planStatus.textContent = message;
  }
}

async function removeGroceryItem(itemId) {
  const { ok, message } = await runGroceryAction(
    () => window.pywebview.api.remove_grocery_item(itemId),
    "Removing item...", "Could not remove the item.");
  if (ok) await loadCurrentPlan("Item removed.");
  else planStatus.textContent = message;
}

groceryForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!planReady) return;
  const name = groceryName.value.trim();
  const quantity = Number(groceryQuantity.value);
  if (!name || !Number.isFinite(quantity) || quantity <= 0) {
    planStatus.textContent = "Enter an item name and a positive quantity.";
    return;
  }
  const { ok, message } = await runGroceryAction(
    () => window.pywebview.api.add_grocery_item(name, quantity, groceryUnit.value.trim()),
    "Adding and categorizing item...", "Could not add the item.");
  if (ok) {
    groceryForm.reset();
    groceryQuantity.value = "1";
    await loadCurrentPlan(message);
  } else {
    planStatus.textContent = message;
  }
});
