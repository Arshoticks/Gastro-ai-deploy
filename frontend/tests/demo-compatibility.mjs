import assert from "node:assert/strict";
import test from "node:test";
import { assessDemoDish } from "../app/lib/demo-compatibility.ts";
import { demoMenu } from "../app/lib/menu.ts";

const sweet = demoMenu.find(dish => dish.name === "Шоколадный мусс со сливками");

test("milk allergy flags sourced chocolate mousse", () => {
  assert.ok(sweet);
  assert.equal(sweet.source_url, "https://www.bbcgoodfood.com/recipes/easy-chocolate-mousse");
  const assessment = assessDemoDish({
    allergies: ["milk"], diet: "No restriction", disliked_ingredients: [],
    budget_max: null, spice_level: 4,
  }, sweet);
  assert.equal(assessment.status, "check");
  assert.deepEqual(assessment.allergen_conflicts, ["milk"]);
  assert.deepEqual(assessment.allergen_matches, [{allergen:"milk",ingredients:["крем-фреш"]}]);
  assert.equal(assessment.information_complete, false);
});

test("published ingredients can match a saved profile without claiming verified safety", () => {
  assert.ok(sweet);
  const assessment = assessDemoDish({
    allergies: [], diet: "No restriction", disliked_ingredients: [],
    budget_max: null, spice_level: 4,
  }, sweet);
  assert.equal(assessment.status, "match");
  assert.equal(assessment.information_complete, false);
  assert.equal(assessDemoDish(null, sweet).status, "unknown");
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
