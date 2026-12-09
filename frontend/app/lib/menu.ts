export type MenuDish = {
  id: number; name: string; category: string; description: string; price: number;
  available: boolean; ingredients: string[]; allergens: string[]; diet_tags: string[];
  allergen_info_complete: boolean; image_url?: string | null;
  calories?: number | null; cuisine?: string; spice_level?: number;
};

// Illustrative recipes for the preview only. The restaurant has not verified these
// ingredients or cross-contact, and negative IDs must never reach the order API.
const samples: Array<{
  name: string; category: string; price: number; photo: string; description: string;
  ingredients: string[]; allergens: string[]; diet_tags: string[]; spice_level: number;
}> = [
  {name:"Паста дня",category:"Горячее",price:3200,photo:"pasta/pasta1",description:"Пример: паста с томатами, базиликом и пармезаном.",ingredients:["паста из пшеницы","томаты","базилик","пармезан","оливковое масло"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Фирменный бургер",category:"Бургеры",price:3400,photo:"burger/burger1",description:"Пример: говяжья котлета, сыр и соус в булочке.",ingredients:["говядина","пшеничная булочка","сыр чеддер","салат","соус с яйцом"],allergens:["wheat","milk","egg"],diet_tags:[],spice_level:0},
  {name:"Десерт от шефа",category:"Десерты",price:2200,photo:"dessert/dessert1",description:"Пример: сливочный чизкейк с ягодами.",ingredients:["сливочный сыр","сливки","яйцо","пшеничное печенье","ягоды"],allergens:["milk","egg","wheat"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Пицца классическая",category:"Пицца",price:3900,photo:"pizza/pizza1",description:"Пример: пицца с томатами и моцареллой.",ingredients:["пшеничное тесто","томаты","моцарелла","базилик"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Паста по-домашнему",category:"Горячее",price:3100,photo:"pasta/pasta2",description:"Пример: паста с курицей и сливочным соусом.",ingredients:["паста из пшеницы","курица","сливки","лук","чеснок"],allergens:["wheat","milk"],diet_tags:[],spice_level:0},
  {name:"Бургер гриль",category:"Бургеры",price:3700,photo:"burger/burger2",description:"Пример: бургер с говядиной, сыром и соусом гриль.",ingredients:["говядина","пшеничная булочка","сыр","лук","соус с соей"],allergens:["wheat","milk","soy"],diet_tags:[],spice_level:1},
  {name:"Бирьяни",category:"Горячее",price:3600,photo:"biryani/biryani1",description:"Пример: пряный рис с курицей и овощами.",ingredients:["рис","курица","лук","морковь","специи"],allergens:[],diet_tags:[],spice_level:2},
  {name:"Баттер чикен",category:"Горячее",price:4200,photo:"butter-chicken/butter-chicken1",description:"Пример: курица в сливочно-томатном соусе.",ingredients:["курица","сливки","сливочное масло","томаты","специи"],allergens:["milk"],diet_tags:[],spice_level:2},
  {name:"Пицца от шефа",category:"Пицца",price:4400,photo:"pizza/pizza2",description:"Пример: пицца с грибами, сыром и томатным соусом.",ingredients:["пшеничное тесто","моцарелла","грибы","томаты"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Паста по-итальянски",category:"Горячее",price:3500,photo:"pasta/pasta3",description:"Пример: паста с песто и пармезаном.",ingredients:["паста из пшеницы","пармезан","базилик","кедровые орехи","оливковое масло"],allergens:["wheat","milk","tree nuts"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Сладкое настроение",category:"Десерты",price:2400,photo:"dessert/dessert2",description:"Пример: шоколадный мусс со сливками.",ingredients:["молоко","сливки","шоколад","яйцо","сахар"],allergens:["milk","egg"],diet_tags:["vegetarian"],spice_level:0},
  {name:"Десерт дня",category:"Десерты",price:2600,photo:"dessert/dessert3",description:"Пример: ягодный тарт с заварным кремом.",ingredients:["пшеничная мука","молоко","яйцо","сливочное масло","ягоды"],allergens:["wheat","milk","egg"],diet_tags:["vegetarian"],spice_level:0},
];

export const demoMenu: MenuDish[] = samples.map(({photo,...sample}, index) => ({
  ...sample, id: -(index + 1), available: true, calories: null,
  allergen_info_complete: false,
  image_url: `https://cdn.jsdelivr.net/gh/surhud004/Foodish@0a075f24b5095349ddc6022c399a85b1c6e1e19b/public/assets/images/${photo}.jpg`,
}));
