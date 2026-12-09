export type MenuDish = {
  id: number; name: string; category: string; description: string; price: number;
  available: boolean; ingredients: string[]; allergens: string[]; diet_tags: string[];
  allergen_info_complete: boolean; image_url?: string | null;
  calories?: number | null; cuisine?: string; spice_level?: number;
};

// Presentation-only fixtures. These IDs are never sent to the order API.
const samples: [string, string, number, string][] = [
  ["Паста дня", "Горячее", 3200, "pasta/pasta1"],
  ["Фирменный бургер", "Бургеры", 3400, "burger/burger1"],
  ["Десерт от шефа", "Десерты", 2200, "dessert/dessert1"],
  ["Пицца классическая", "Пицца", 3900, "pizza/pizza1"],
  ["Паста по-домашнему", "Горячее", 3100, "pasta/pasta2"],
  ["Бургер гриль", "Бургеры", 3700, "burger/burger2"],
  ["Бирьяни", "Горячее", 3600, "biryani/biryani1"],
  ["Баттер чикен", "Горячее", 4200, "butter-chicken/butter-chicken1"],
  ["Пицца от шефа", "Пицца", 4400, "pizza/pizza2"],
  ["Паста по-итальянски", "Горячее", 3500, "pasta/pasta3"],
  ["Сладкое настроение", "Десерты", 2400, "dessert/dessert2"],
  ["Десерт дня", "Десерты", 2600, "dessert/dessert3"],
];
export const demoMenu: MenuDish[] = samples.map(([name, category, price, photo], index) => ({
  id: -(index + 1), name, category, price, description: "", available: true,
  ingredients: [], allergens: [], diet_tags: [], allergen_info_complete: false,
  image_url: `https://cdn.jsdelivr.net/gh/surhud004/Foodish@0a075f24b5095349ddc6022c399a85b1c6e1e19b/public/assets/images/${photo}.jpg`,
}));
