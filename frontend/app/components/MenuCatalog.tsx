"use client";

import Image from "next/image";
import { useMemo, useRef, useState } from "react";
import { apiAssetUrl, apiRequest, ApiError } from "../lib/api";
import { useLanguage } from "../lib/i18n";
import { MenuDish } from "../lib/menu";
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

export default function MenuCatalog({ items, signedIn = false, demo = false, recommendedIds = [] }: {
  items: MenuDish[]; signedIn?: boolean; demo?: boolean; recommendedIds?: number[];
}) {
  const { t, language } = useLanguage();
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [cart, setCart] = useState<Record<number, number>>({});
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
    {demo && <p className={styles.notice} role="status">{t("Demo menu · sample dishes and prices. Ordering is disabled.")}</p>}
    <div className={styles.tools}>
      <div className={styles.categories} role="group" aria-label={t("Menu")}>
        {["", ...categories].map(value => <button type="button" key={value} aria-pressed={activeCategory === value} onClick={() => setCategory(value)}>{value ? t(value) : t("All dishes")}</button>)}
      </div>
      <label className={styles.search}><span>{t("Search dishes or ingredients")}</span><input type="search" value={query} onChange={event => setQuery(event.target.value)}/></label>
    </div>
    <p className={styles.count} aria-live="polite">{filtered.length} {t("dishes")}</p>
    <div className={styles.grid}>{filtered.map(item => <article className={styles.dish} key={item.id}>
      <DishPhoto key={`${item.id}:${item.image_url}`} item={item}/>
      <div className={styles.info}><h2>{item.name}</h2>{item.description && <p>{item.description}</p>}
        {recommendedIds.includes(item.id) && <small>{t("✓ Matches saved profile")}</small>}
        <div className={styles.price}><strong>{money(item.price)}</strong><button type="button" disabled={busy} onClick={() => adjust(item.id, 1)} aria-label={`${t("Add")}: ${item.name}`}>{t("Add")} +</button></div>
        <details><summary>{t("Dish details")}</summary><p>{item.ingredients.length ? item.ingredients.map(value => t(value)).join(" · ") : t("Allergen details not confirmed")}</p>
          {item.allergens.length > 0 && <p>{t("Declared allergens:")} {item.allergens.map(value => t(value)).join(", ")}</p>}
          <small>{t(item.allergen_info_complete ? "Allergen details on file · confirm with staff" : "Allergen details not confirmed")}</small></details>
      </div></article>)}</div>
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
