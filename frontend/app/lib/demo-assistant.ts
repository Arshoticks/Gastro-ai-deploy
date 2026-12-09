import { assessDemoDish, DemoProfile } from "./demo-compatibility";
import { demoMenu } from "./menu";

type DemoReply = { answer: string; recommendations: Array<{id:number;name:string;price:number;match_reasons:string[];image_url?:string|null}> };

const diningTerms = /меню|блюд|рецепт|состав|ингредиент|аллерг|молок|лактоз|орех|цена|стоим|бюджет|поесть|посовет|рекоменд|menu|dish|recipe|ingredient|allerg|milk|nut|price|budget|recommend|eat/i;

export function answerDemoQuestion(message: string, profile: DemoProfile | null, language: "ru" | "en" | "kk"): DemoReply | null {
  const normalized = message.toLocaleLowerCase();
  const terms = normalized.match(/[a-zа-яёәғқңөұүіһ]{4,}/gi) ?? [];
  const named = demoMenu.map(dish => ({dish, score: dish.name.toLocaleLowerCase().split(/\s+/).filter(word => word.length > 3 && terms.some(term => word.startsWith(term) || term.startsWith(word))).length}))
    .sort((a,b) => b.score-a.score)[0];
  if ((!named || named.score === 0) && /^(что такое|что значит|объясни|what is|explain)/i.test(normalized)) return null;
  if (!diningTerms.test(message) && (!named || named.score === 0)) return null;

  const russian = language === "ru";
  const explicitAllergies = /молок|лактоз|milk|dairy/i.test(message) ? ["milk"]
    : /орех|nut|кешью|миндал/i.test(message) ? ["tree nuts"] : [];
  const checkedProfile = profile ? {...profile, allergies:Array.from(new Set([...profile.allergies,...explicitAllergies]))} : explicitAllergies.length
    ? {allergies:explicitAllergies,diet:"No restriction",disliked_ingredients:[],budget_max:null,spice_level:4} : null;

  if (named && named.score > 0) {
    const {dish} = named;
    const assessment = assessDemoDish(checkedProfile,dish);
    const components = dish.ingredients.join(", ");
    const conflict = assessment.allergen_conflicts.length > 0;
    const answer = russian
      ? `${dish.name}. По опубликованному рецепту состав: ${components}. ${conflict ? `В рецепте есть аллерген из вашего запроса (${assessment.allergen_conflicts.join(", ")}); не выбирайте это блюдо.` : assessment.status === "check" ? "Есть несовпадение с вашим профилем." : "По указанному составу явного конфликта с профилем нет."} Рецепт: ${dish.source_url}. Состав конкретного ресторана и контакт с аллергенами не подтверждены. Заказ демоблюда отключён.`
      : `${dish.name}. Published recipe ingredients: ${components}. ${conflict ? `The recipe contains your allergen (${assessment.allergen_conflicts.join(", ")}); avoid this dish.` : assessment.status === "check" ? "It conflicts with your profile." : "No conflict was found in the listed ingredients."} Recipe: ${dish.source_url}. The restaurant's actual preparation and cross-contact are unverified; demo ordering is disabled.`;
    return {answer,recommendations:[]};
  }

  if (/состав|ингредиент|ingredients|contain/i.test(message)) return {
    answer: russian
      ? "Назовите блюдо из демоменю, и я покажу его ингредиенты, аллергены и ссылку на опубликованный рецепт."
      : "Name a dish from the demo menu and I can show its ingredients, allergens, and published recipe source.",
    recommendations:[],
  };

  const matches = demoMenu.filter(dish => checkedProfile && assessDemoDish(checkedProfile,dish).status === "match").slice(0,3);
  if (!matches.length) return {
    answer: russian
      ? "По рецептам из демоменю я не нашёл блюда без конфликта с указанными ограничениями. Это не подтверждённое меню ресторана: уточните варианты и состав у сотрудников."
      : "I found no demo recipe without a conflict with the stated restrictions. Ask restaurant staff about the actual menu and ingredients.",
    recommendations:[],
  };
  return {
    answer: russian
      ? `По опубликованным рецептам вашему профилю ближе: ${matches.map(dish=>dish.name).join(", ")}. Это демоменю; ресторан должен подтвердить состав и контакт с аллергенами.`
      : `Based on the published recipes, these are closer to your profile: ${matches.map(dish=>dish.name).join(", ")}. The restaurant must confirm actual ingredients and cross-contact.`,
    recommendations:matches.map(dish=>({id:dish.id,name:dish.name,price:dish.price,image_url:dish.image_url,match_reasons:[checkedProfile?.allergies.length ? "No listed conflict with saved allergies" : "Published recipe comparison"]})),
  };
}
