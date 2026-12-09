import assert from "node:assert/strict";
import test from "node:test";
import { assessDemoDish } from "../app/lib/demo-compatibility.ts";
import { demoMenu } from "../app/lib/menu.ts";

const sweet = demoMenu.find(dish => dish.name === "Сладкое настроение");

test("milk allergy flags Sweet Mood with the stated allergen", () => {
  assert.ok(sweet);
  const assessment = assessDemoDish({
    allergies: ["milk"], diet: "No restriction", disliked_ingredients: [],
    budget_max: null, spice_level: 4,
  }, sweet);
  assert.equal(assessment.status, "check");
  assert.deepEqual(assessment.allergen_conflicts, ["milk"]);
  assert.equal(assessment.information_complete, false);
});

test("unverified demo ingredients never produce a green match", () => {
  assert.ok(sweet);
  const assessment = assessDemoDish({
    allergies: [], diet: "No restriction", disliked_ingredients: [],
    budget_max: null, spice_level: 4,
  }, sweet);
  assert.equal(assessment.status, "unknown");
});

test("milk sensitivity alias and budget are reflected in warnings", () => {
  assert.ok(sweet);
  const assessment = assessDemoDish({
    allergies: ["лактоза"], diet: "No restriction", disliked_ingredients: [],
    budget_max: 2000, spice_level: 4,
  }, sweet);
  assert.equal(assessment.status, "check");
  assert.deepEqual(assessment.allergen_conflicts, ["milk"]);
  assert.ok(assessment.reasons.includes("Dish exceeds your budget."));
});
