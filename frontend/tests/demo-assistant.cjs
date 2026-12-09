const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const typescript = require("typescript");

require.extensions[".ts"] = (module, filename) => {
  const source = fs.readFileSync(filename, "utf8");
  const compiled = typescript.transpileModule(source, {
    compilerOptions: { module: typescript.ModuleKind.CommonJS, target: typescript.ScriptTarget.ES2020 },
  });
  module._compile(compiled.outputText, filename);
};

const { answerDemoQuestion } = require("../app/lib/demo-assistant.ts");

const milkProfile = {
  allergies: ["milk"], diet: "No restriction", disliked_ingredients: [],
  budget_max: null, spice_level: 4,
};

test("assistant answers a question about mousse ingredients from a cited recipe", () => {
  const reply = answerDemoQuestion("Что входит в шоколадный мусс?", milkProfile, "ru");
  assert.ok(reply);
  assert.match(reply.answer, /крем-фреш/);
  assert.match(reply.answer, /аллерген|не выбирайте/);
  assert.match(reply.answer, /bbcgoodfood.com\/recipes\/easy-chocolate-mousse/);
});

test("assistant sends unrelated general questions to the server model", () => {
  assert.equal(answerDemoQuestion("Что такое гравитация?", milkProfile, "ru"), null);
});

test("assistant does not recommend a dairy dish to a milk-allergic guest", () => {
  const reply = answerDemoQuestion("Посоветуй блюдо без молока", milkProfile, "ru");
  assert.ok(reply);
  assert.equal(reply.recommendations.length, 0);
});
