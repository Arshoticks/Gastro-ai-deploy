import type { MenuDish } from "./menu";

export type DemoProfile = {
  allergies: string[];
  diet: string;
  disliked_ingredients: string[];
  budget_max: number | null;
  spice_level: number;
};

export type DemoAssessment = {
  status: "match" | "check" | "unknown";
  reasons: string[];
  allergen_conflicts: string[];
  information_complete: false;
  allergen_matches: Array<{allergen:string;ingredients:string[]}>;
};

const allergyGroups: Record<string, string[]> = {
  peanut: ["peanut", "peanuts", "арахис"],
  "tree nuts": ["tree nuts", "nuts", "орехи", "орех", "кешью", "миндаль", "фундук"],
  milk: ["milk", "lactose", "dairy", "cream", "butter", "cheese", "молоко", "молока", "лактоза", "молочные продукты", "сливки", "сливоч", "сыр", "пармезан", "моцарелла", "чеддер", "крем-фреш"],
  wheat: ["wheat", "gluten", "глютен", "пшеница"],
  egg: ["egg", "eggs", "яйцо", "яйца"],
  fish: ["fish", "рыба"],
  shellfish: ["shellfish", "seafood", "морепродукты", "креветки"],
  soy: ["soy", "соя", "соевые"],
  sesame: ["sesame", "кунжут"],
};

function canonicalAllergy(value: string): string | null {
  const normalized = value.trim().toLocaleLowerCase();
  for (const [group, aliases] of Object.entries(allergyGroups)) {
    if (aliases.includes(normalized)) return group;
  }
  return null;
}

export function assessDemoDish(profile: DemoProfile | null, dish: MenuDish): DemoAssessment {
  const unknown: DemoAssessment = {
    status: "unknown", reasons: ["Published ingredients are not verified by the restaurant."],
    allergen_conflicts: [], allergen_matches: [], information_complete: false,
  };
  if (!profile) return unknown;

  const declared = new Set(dish.allergens.map(value => value.toLocaleLowerCase()));
  const ingredients = dish.ingredients.join(" ").toLocaleLowerCase();
  const conflicts: string[] = [];
  const allergenMatches: DemoAssessment["allergen_matches"] = [];
  for (const allergy of profile.allergies) {
    const canonical = canonicalAllergy(allergy);
    const matches = canonical ? declared.has(canonical)
      : ingredients.includes(allergy.trim().toLocaleLowerCase()) || declared.has(allergy.trim().toLocaleLowerCase());
    if (matches) {
      conflicts.push(canonical ?? allergy);
      const needles = canonical ? allergyGroups[canonical] : [allergy.trim().toLocaleLowerCase()];
      const matchingIngredients = dish.ingredients.filter(ingredient => needles.some(needle => ingredient.toLocaleLowerCase().includes(needle)));
      allergenMatches.push({allergen:canonical ?? allergy,ingredients:matchingIngredients});
    }
  }

  const reasons: string[] = [];
  const diet = profile.diet.toLocaleLowerCase();
  if (diet === "vegan" && !dish.diet_tags.includes("vegan")) reasons.push("Example recipe does not match a vegan diet.");
  if (diet === "vegetarian" && !dish.diet_tags.some(tag => ["vegetarian", "vegan"].includes(tag))) reasons.push("Example recipe does not match a vegetarian diet.");
  if (diet === "gluten-free" && declared.has("wheat")) reasons.push("Example recipe contains gluten or wheat.");
  for (const disliked of profile.disliked_ingredients) {
    if (disliked.trim() && ingredients.includes(disliked.trim().toLocaleLowerCase()))
      reasons.push(`Example recipe contains an ingredient you avoid: ${disliked}`);
  }
  if (profile.budget_max !== null && dish.price > profile.budget_max) reasons.push("Dish exceeds your budget.");
  if ((dish.spice_level ?? 0) > profile.spice_level) reasons.push("Dish is spicier than your preferred level.");
  if (conflicts.length || reasons.length) return {
    status: "check", reasons, allergen_conflicts: conflicts, allergen_matches: allergenMatches, information_complete: false,
  };
  return {
    status: "match",
    reasons: ["Matches saved profile based on the published recipe; restaurant preparation is not verified."],
    allergen_conflicts: [], allergen_matches: [],
    information_complete: false,
  };
}
