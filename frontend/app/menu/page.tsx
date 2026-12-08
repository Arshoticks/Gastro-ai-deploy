"use client";
import { useCallback, useEffect, useState } from "react";
import MenuCatalog from "../components/MenuCatalog";
import { apiRequest } from "../lib/api";
import { MenuDish } from "../lib/menu";
import { useLanguage } from "../lib/i18n";

export default function PublicMenu() {
  const { t, language, setLanguage } = useLanguage();
  const [items, setItems] = useState<MenuDish[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { setItems(await apiRequest<MenuDish[]>("/menu")); }
    catch (e) { setError(e instanceof Error ? e.message : "Menu could not be loaded."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  return <main style={{maxWidth:1200,margin:"0 auto",padding:20}}>
    <header style={{display:"flex",justifyContent:"space-between",alignItems:"center",gap:16,flexWrap:"wrap",marginBottom:20}}><b>Gastro ai</b>
      <div className="segmented small-segmented">{(["ru","en","kk"] as const).map(lang=><button key={lang} className={language===lang?"active":""} onClick={()=>setLanguage(lang)}>{lang.toUpperCase()}</button>)}</div>
      <a href="/?next=menu">{t("Sign in")}</a></header>
    {loading ? <p role="status">{t("Loading your workspace…")}</p> : error ? <div role="alert"><p>{t(error)}</p><button type="button" className="button outline" onClick={()=>void load()}>{t("Retry")}</button></div> : <MenuCatalog items={items}/>}
    <p><a href="/menu/demo">{t("Preview 12 sample dishes")}</a></p>
  </main>;
}
