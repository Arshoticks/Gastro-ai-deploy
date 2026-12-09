export type MenuDish = {
  id: number; name: string; category: string; description: string; price: number;
  available: boolean; ingredients: string[]; allergens: string[]; diet_tags: string[];
  allergen_info_complete: boolean; image_url?: string | null;
  calories?: number | null; cuisine?: string; spice_level?: number; source_url?: string;
};

// Published recipes for the preview only. The restaurant has not confirmed it
// serves these exact recipes or checked cross-contact. Negative IDs are never ordered.
const samples: Array<{
  name: string; category: string; price: number; photo: string; description: string;
  ingredients: string[]; allergens: string[]; diet_tags: string[]; spice_level: number; source_url: string;
}> = [
  {name:"Спагетти с томатами и базиликом",category:"Горячее",price:3200,photo:"pasta/pasta1",description:"Спагетти с томатами, зеленью и пармезаном.",ingredients:["спагетти из пшеницы","помидоры черри","базилик","каперсы","оливки","оливковое масло","пармезан"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/spring-spaghetti"},
  {name:"Чизбургер с говядиной",category:"Бургеры",price:3400,photo:"burger/burger1",description:"Котлета с чеддером и зеленью в булочке.",ingredients:["говяжий фарш","панировочные сухари","чеддер","вустерширский соус","петрушка","яйца","булочка","помидоры","лук","салат"],allergens:["wheat","milk","egg"],diet_tags:[],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/cheeseburgers-0"},
  {name:"Ягодный чизкейк",category:"Десерты",price:2200,photo:"dessert/dessert1",description:"Чизкейк со сливочным сыром и ягодами.",ingredients:["песочное печенье","сливочный сыр","лайм","сахарная пудра","ягоды"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/easy-cheesecake"},
  {name:"Пицца Маргарита",category:"Пицца",price:3900,photo:"pizza/pizza1",description:"Томатная пицца с моцареллой, пармезаном и базиликом.",ingredients:["пшеничная мука","дрожжи","оливковое масло","томатная пассата","чеснок","моцарелла","пармезан","помидоры черри","базилик"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/pizza-margherita-4-easy-steps"},
  {name:"Паста Альфредо с курицей",category:"Горячее",price:3100,photo:"pasta/pasta2",description:"Паста с курицей, сливками и пармезаном.",ingredients:["курица","феттучине из пшеницы","сливочное масло","сливки","мускатный орех","пармезан","петрушка"],allergens:["wheat","milk"],diet_tags:[],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/chicken-alfredo"},
  {name:"Чизбургер с чипотле",category:"Бургеры",price:3700,photo:"burger/burger2",description:"Говяжий бургер с чеддером и соусом чипотле.",ingredients:["говяжий фарш","вустерширский соус","чеддер","паста чипотле","кетчуп","майонез","булочка бриошь","салат","помидор","лук","маринованные огурцы"],allergens:["wheat","milk","egg"],diet_tags:[],spice_level:2,source_url:"https://www.bbcgoodfood.com/recipes/cheeseburgers"},
  {name:"Бирьяни с курицей",category:"Горячее",price:3600,photo:"biryani/biryani1",description:"Пряный рис с курицей, изюмом и миндалём.",ingredients:["рис басмати","сливочное масло","лук","лавровый лист","кардамон","корица","куркума","курица","паста карри","изюм","куриный бульон","кориандр","миндаль"],allergens:["milk","tree nuts"],diet_tags:[],spice_level:2,source_url:"https://www.bbcgoodfood.com/recipes/4686/chicken-biryani"},
  {name:"Баттер чикен с кешью",category:"Горячее",price:4200,photo:"butter-chicken/butter-chicken1",description:"Курица в томатном соусе со сливками и кешью.",ingredients:["курица","сливочное масло","лук","гарам масала","чеснок","имбирь","томатная пассата","паста из кешью","сливки","кориандр"],allergens:["milk","tree nuts"],diet_tags:[],spice_level:2,source_url:"https://www.bbcgoodfood.com/recipes/butter-chicken"},
  {name:"Грибная пицца с моцареллой",category:"Пицца",price:4400,photo:"pizza/pizza2",description:"Лепёшка с грибами, моцареллой и соусом бешамель.",ingredients:["пшеничная лепёшка","шалот","грибы","чеснок","оливковое масло","петрушка","соус бешамель","моцарелла","шалфей"],allergens:["wheat","milk"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/garlic-mushroom-flatbread-pizzas"},
  {name:"Паста с песто из горошка",category:"Горячее",price:3500,photo:"pasta/pasta3",description:"Спагетти с горошком, мятой, орехами и пармезаном.",ingredients:["спагетти из пшеницы","зелёный горошек","чеснок","кедровые орехи","пармезан","мята","оливковое масло"],allergens:["wheat","milk","tree nuts"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/spaghetti-pea-mint-pesto"},
  {name:"Шоколадный мусс со сливками",category:"Десерты",price:2400,photo:"dessert/dessert2",description:"Шоколадный мусс с яйцом и крем-фрешем.",ingredients:["тёмный шоколад","яичные белки","сахар","крем-фреш"],allergens:["milk","egg"],diet_tags:["vegetarian","gluten-free"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/easy-chocolate-mousse"},
  {name:"Тарт с ежевикой и кремом",category:"Десерты",price:2600,photo:"dessert/dessert3",description:"Ягодный тарт с заварным кремом.",ingredients:["песочное тесто из пшеницы","мука","мускатный орех","корица","яйца","сахар","сливки","молоко","ваниль","ежевика"],allergens:["wheat","milk","egg"],diet_tags:["vegetarian"],spice_level:0,source_url:"https://www.bbcgoodfood.com/recipes/blackberry-custard-tarts"},
];

export const demoMenu: MenuDish[] = samples.map(({photo,...sample}, index) => ({
  ...sample, id: -(index + 1), available: true, calories: null,
  allergen_info_complete: false,
  image_url: `https://cdn.jsdelivr.net/gh/surhud004/Foodish@0a075f24b5095349ddc6022c399a85b1c6e1e19b/public/assets/images/${photo}.jpg`,
}));
