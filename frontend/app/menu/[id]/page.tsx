"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import { apiAssetUrl, apiRequest } from "../../lib/api";
import { MenuDish } from "../../lib/menu";
import { Compatibility } from "../../components/MenuCatalog";
import { useLanguage } from "../../lib/i18n";

export default function DishDetails({ params }: { params: { id: string } }) {
  const { t, language } = useLanguage();
  const [dish, setDish] = useState<MenuDish | null>(null);
  const [assessment, setAssessment] = useState<Compatibility | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const id = Number(params.id);
    if (!Number.isSafeInteger(id) || id < 1) { setError("Dish not found"); setLoading(false); return; }
    apiRequest<MenuDish>(`/menu/${id}`).then(setDish)
      .catch(e => setError(e instanceof Error ? e.message : "Dish not found"))
      .finally(() => setLoading(false));
    apiRequest<{role:string}>("/auth/me").then(account => {
      if (account.role === "guest") return apiRequest<Record<string, Compatibility>>("/menu/compatibility")
        .then(result => setAssessment(result[String(id)] ?? null));
    }).catch(() => {});
  }, [params.id]);
  const status = assessment?.status ?? "unknown";
  const reasons = assessment?.reasons ?? [];
  const allergenMatches = assessment?.allergen_matches ?? [];
  const formattedReasons = reasons.filter(reason=>!reason.startsWith("Contains or declares ") || !allergenMatches.length).map(reason => {
    if (reason.startsWith("Contains or declares ")) return t("Contains a saved allergen: {allergen}",{allergen:t(reason.slice(21))});
    if (reason.startsWith("Contains an ingredient you avoid: ")) return t("Contains an ingredient you avoid: {ingredient}",{ingredient:reason.slice(34)});
    if (reason.startsWith("Above your budget of ")) return t("Above your budget of {amount} ₸",{amount:reason.slice(21)});
    if (reason.endsWith(" diet is not confirmed for this dish")) return t("Dietary preference is not confirmed for this dish");
    return t(reason);
  });
  const money = (price: number) => `${new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(price)} ₸`;
  function addToCart() {
    if (!dish) return;
    let cart: Record<string, number> = {};
    try { cart = JSON.parse(localStorage.getItem("gastro-cart") || "{}"); } catch { /* Empty cart. */ }
    cart[String(dish.id)] = Math.min(50, (Number(cart[String(dish.id)]) || 0) + 1);
    localStorage.setItem("gastro-cart", JSON.stringify(cart));
    window.location.href = "/?next=menu";
  }
  return <main className="dish-detail-page">
    <a href="/menu" className="dish-detail-back">← {t("Menu")}</a>
    {loading && <p role="status">{t("Loading your workspace…")}</p>}
    {error && <p role="alert">{t(error)}</p>}
    {dish && <article className="dish-detail-card">
      <div className="dish-detail-photo">{dish.image_url ? <Image src={apiAssetUrl(dish.image_url)} alt={dish.name} fill sizes="(max-width: 800px) 100vw, 50vw"/> : <span>{t("Photo unavailable")}</span>}</div>
      <div className="dish-detail-content"><span className="dish-detail-category">{t(dish.category)}</span><h1>{dish.name}</h1><p>{dish.description || t("Description unavailable")}</p>
        <div className={`dish-detail-status ${status}`}><strong>{t(status === "match" ? "Matches with your profile" : status === "check" ? "Check your profile before ordering" : assessment ? "Information unavailable — ask restaurant staff" : "Save your profile to check this dish")}</strong><ul>{allergenMatches.map((match,index)=><li key={`allergen-${index}`}><b>{t("Contains a saved allergen: {allergen}",{allergen:t(match.allergen)})}</b>{match.ingredients.length ? ` — ${match.ingredients.map(value=>t(value)).join(", ")}` : ` — ${t("Declared in allergen list")}`}</li>)}{formattedReasons.map((reason,index)=><li key={index}>{reason}</li>)}</ul></div>
        <dl><div><dt>{t("Ingredients")}</dt><dd>{dish.ingredients.length ? dish.ingredients.map(value=>t(value)).join(", ") : t("Information unavailable — ask restaurant staff")}</dd></div><div><dt>{t("Declared allergens:")}</dt><dd>{dish.allergens.length ? dish.allergens.map(value=>t(value)).join(", ") : t("None declared — confirm with staff")}</dd></div><div><dt>{t("Calories")}</dt><dd>{dish.calories == null ? t("Unavailable") : `${dish.calories} kcal`}</dd></div><div><dt>{t("Spice level")}</dt><dd>{dish.spice_level == null ? t("Unavailable") : `${dish.spice_level}/5`}</dd></div><div><dt>{t("Dietary categories")}</dt><dd>{dish.diet_tags.length ? dish.diet_tags.map(value=>t(value)).join(", ") : t("Unavailable")}</dd></div></dl>
        <p className="dish-detail-safety">{t("Saved preferences and ingredient lists cannot verify cross-contact. Confirm with restaurant staff before ordering.")}</p>
        <div className="dish-detail-actions"><strong>{money(dish.price)}</strong><button type="button" onClick={addToCart}>{t("Add to cart")} →</button></div>
      </div>
    </article>}
  </main>;
}
