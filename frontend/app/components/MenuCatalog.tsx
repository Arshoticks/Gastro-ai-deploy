"use client";

import Image from "next/image";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiAssetUrl, apiRequest, ApiError } from "../lib/api";
import { useLanguage } from "../lib/i18n";
import { MenuDish } from "../lib/menu";
import { assessDemoDish, DemoProfile } from "../lib/demo-compatibility";
import styles from "./MenuCatalog.module.css";

function DishPhoto({ item }: { item: MenuDish }) {
  const { t } = useLanguage();
  const [failed, setFailed] = useState(false);
  return <div className={styles.photo}>
    {item.image_url && !failed ? <Image src={apiAssetUrl(item.image_url)} alt={item.name} fill
      sizes="(max-width: 600px) 100vw, (max-width: 1000px) 50vw, 33vw" onError={() => setFailed(true)}/>
      : <span>{t("Photo unavailable")}</span>}
    <span className={styles.badge}>{t(item.category)}</span>
  </div>;
}

export type Compatibility = { status: "match" | "check" | "unknown"; reasons: string[]; information_complete: boolean; allergen_conflicts?: string[] };
export default function MenuCatalog({ items, signedIn = false, demo = false, recommendedIds = [], compatibility = {}, profile = null }: {
  items: MenuDish[]; signedIn?: boolean; demo?: boolean; recommendedIds?: number[]; compatibility?: Record<string, Compatibility>; profile?: DemoProfile | null;
}) {
  const { t, language } = useLanguage();
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [cart, setCart] = useState<Record<number, number>>({});
  const [cartLoaded, setCartLoaded] = useState(false);
  useEffect(() => {
    if (demo) return;
    try { setCart(JSON.parse(localStorage.getItem("gastro-cart") || "{}")); } catch { setCart({}); }
    setCartLoaded(true);
  }, [demo]);
  useEffect(() => { if (cartLoaded && !demo) localStorage.setItem("gastro-cart", JSON.stringify(cart)); }, [cart, cartLoaded, demo]);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const available = useMemo(() => items.filter(item => item.available), [items]);
  const categories = Array.from(new Set(available.map(item => item.category)));
  const activeCategory = categories.includes(category) ? category : "";
  const filtered = available.filter(item => (!activeCategory || item.category === activeCategory)
    && `${item.name} ${item.description} ${item.ingredients.join(" ")}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const selected = available.filter(item => cart[item.id] > 0);
  const total = selected.reduce((sum, item) => sum + item.price * cart[item.id], 0);
  const money = (value: number) => `${new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(value)} ₸`;
  function adjust(id: number, delta: number) {
    if (busyRef.current) return;
    setCart(current => ({ ...current, [id]: Math.max(0, Math.min(50, (current[id] || 0) + delta)) }));
  }
  async function checkout() {
    if (demo || !signedIn || !selected.length || busyRef.current || uncertain) return;
    busyRef.current = true; setBusy(true); setError(""); setNotice("");
    try {
      for (const item of selected) {
        await apiRequest("/orders", { method: "POST", body: JSON.stringify({ item_id: item.id, quantity: cart[item.id] }) });
        // Do not resubmit successful lines if a later line fails.
        setCart(current => ({ ...current, [item.id]: 0 }));
      }
      setNotice(t("Order recorded as placed. No payment or completed sale was recorded."));
    } catch (e) {
      const ambiguous = !(e instanceof ApiError) || e.status === undefined || e.status >= 500;
      setUncertain(ambiguous);
      setError(t(ambiguous ? "Some orders may have been recorded. Check your order history before retrying."
        : e instanceof Error ? e.message : "Could not place order."));
    } finally { busyRef.current = false; setBusy(false); }
  }
  return <section className={styles.catalog} aria-label={t("Menu")}>
    <div className={styles.heading}><span className={styles.eyebrow}>{t("THE MENU")}</span>
      <h1>{t("What will you try today?")}</h1><p>{t("Favorite dishes and new flavors, at your own pace.")}</p></div>
    {demo && <p className={styles.notice} role="status">{t("Demo menu · ingredients come from linked published recipes. The restaurant has not confirmed these dishes or prices. Ordering is disabled.")}</p>}
    <div className={styles.tools}>
      <div className={styles.categories} role="group" aria-label={t("Menu")}>
        {["", ...categories].map(value => <button type="button" key={value} aria-pressed={activeCategory === value} onClick={() => setCategory(value)}>{value ? t(value) : t("All dishes")}</button>)}
      </div>
      <label className={styles.search}><span>{t("Search dishes or ingredients")}</span><input type="search" value={query} onChange={event => setQuery(event.target.value)}/></label>
    </div>
    <p className={styles.count} aria-live="polite">{filtered.length} {t("dishes")}</p>
    <div className={styles.grid}>{filtered.map(item => { const assessment = compatibility[String(item.id)] ?? (demo ? assessDemoDish(profile,item) : {status:"unknown" as const,reasons:["Information unavailable — ask restaurant staff"],information_complete:false}); return <article className={styles.dish} key={item.id}>
      <DishPhoto key={`${item.id}:${item.image_url}`} item={item}/>
      <div className={styles.info}><h2>{item.name}</h2>{item.description && <p>{item.description}</p>}
        <details className={`${styles.compatibility} ${styles[assessment.status]}`} open={assessment.status === "check"}><summary>{t(assessment.status === "match" ? demo ? "Matches saved profile" : "Matches with your profile" : assessment.status === "check" ? "Check your profile before ordering" : demo ? "Save your profile to check this dish" : "Information unavailable — ask restaurant staff")}</summary><ul>{assessment.allergen_conflicts?.map((allergen,index)=><li key={`allergen-${index}`}>{t("Published recipe contains {allergen}. Avoid until restaurant staff confirms the ingredients.",{allergen:t(allergen)})}</li>)}{assessment.reasons.map((reason,index) => <li key={index}>{t(reason)}</li>)}</ul>{assessment.status === "match" && <small>{t("Confirm ingredients and cross-contact with restaurant staff.")}</small>}</details>
        {recommendedIds.includes(item.id) && assessment.status === "match" && <small>{t("Recommended for your saved preferences")}</small>}
        <div className={styles.price}><strong>{money(item.price)}</strong><button type="button" disabled={busy} onClick={() => adjust(item.id, 1)} aria-label={`${t("Add")}: ${item.name}`}>{t("Add")} +</button></div>
        <details><summary>{t("Dish details")}</summary><p>{item.description || t("Description unavailable")}</p><p><b>{t("Ingredients")}:</b> {item.ingredients.length ? item.ingredients.map(value => t(value)).join(" · ") : t("Information unavailable — ask restaurant staff")}</p>
          {item.allergens.length > 0 && <p>{t("Declared allergens:")} {item.allergens.map(value => t(value)).join(", ")}</p>}
          <p>{t("Calories")}: {item.calories == null ? t("Unavailable") : `${item.calories} kcal`} · {t("Spice level")}: {item.spice_level == null ? t("Unavailable") : `${item.spice_level}/5`}</p>
          {item.source_url && <p><a href={item.source_url} target="_blank" rel="noopener noreferrer">{t("View published recipe and ingredient source")} ↗</a></p>}
          <small>{t(item.allergen_info_complete ? "Allergen details on file · confirm with staff" : "Allergen details not confirmed by restaurant")}</small></details>
        {item.id > 0 && <a className={styles.detailLink} href={`/menu/${item.id}`}>{t("Open full dish details")} →</a>}
      </div></article>; })}</div>
    {filtered.length === 0 && <p className={styles.notice}>{t(available.length ? "No dishes match your search." : "No dishes are currently available.")}</p>}
    <section className={styles.cart} aria-label={t("Your selection")}><h2>{t("Your selection")}</h2>
      {!selected.length && <p>{t("Your selection is empty.")}</p>}
      {selected.map(item => <div className={styles.cartLine} key={item.id}><span>{item.name}</span><div><button type="button" disabled={busy} onClick={() => adjust(item.id, -1)} aria-label={`${t("Remove")}: ${item.name}`}>−</button><span>{cart[item.id]}</span><button type="button" disabled={busy || cart[item.id] >= 50} onClick={() => adjust(item.id, 1)} aria-label={`${t("Add")}: ${item.name}`}>+</button></div><strong>{money(item.price * cart[item.id])}</strong></div>)}
      <div className={styles.cartTotal}><strong aria-live="polite">{money(total)}</strong>
        {demo ? <button type="button" disabled>{t("Place order")}</button> : signedIn
          ? <button type="button" disabled={busy || !selected.length || uncertain} onClick={() => void checkout()}>{t(busy ? "Recording…" : "Place order")}</button>
          : <a href="/?next=menu">{t("Sign in to order")} →</a>}</div>
      {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    </section>
    {demo && <p className={styles.credit}>Фото: <a href="https://github.com/surhud004/Foodish" target="_blank" rel="noreferrer">Foodish</a> · иллюстрации для предпросмотра</p>}
  </section>;
}
