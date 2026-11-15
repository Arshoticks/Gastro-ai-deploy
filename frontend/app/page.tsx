"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Image from "next/image";
import ChatAssistant from "./components/ChatAssistant";
import { FinanceModule, InventoryModule, SettingsModule, StaffModule } from "./components/RestaurantModules";
import { apiAssetUrl, apiRequest } from "./lib/api";
import "./chat.css";
import "./recommendation-ui.css";
import "./auth.css";

type MenuItem = { id:number; name:string; category:string; description:string; ingredients:string[]; allergens:string[]; diet_tags:string[]; price:number; available:boolean; cuisine:string; spice_level:number; allergen_info_complete:boolean; image_url?:string|null; match_score?:number; match_reasons?:string[]; allergen_status?:"declared"|"unknown" };
type MenuItemPayload = Omit<MenuItem, "id" | "image_url" | "match_score" | "match_reasons" | "allergen_status">;
type RecipeInventoryItem = { id:number; name:string; unit:string; unit_cost:number|null };
type RecipeIngredient = { inventory_item_id:number; name:string; unit:string; quantity_per_serving:number; unit_cost:number|null; estimated_line_cost:number|null; is_active:boolean };
type MenuRecipe = { menu_item_id:number; menu_item_name:string; menu_price:number; ingredients:RecipeIngredient[]; estimated_food_cost_per_serving:number|null; estimated_gross_profit_per_serving:number|null; estimated_gross_margin_percent:number|null; cost_basis:string; recipe_complete:boolean; cost_complete:boolean };
type Customer = { id:number; name:string; email:string; status:string; allergies:string[]; diet:string; notes:string; cuisine_preferences:string[]; favorite_dishes:string[]; disliked_ingredients:string[]; budget_min:number|null; budget_max:number|null; spice_level:number };
type Account = { id:number; email:string; role:"guest"|"staff"; customer_id:number|null; name:string; staff_role?:string|null; permissions?:string[] };
type Order = { id:number; customer_id:number; customer_name:string; item_id:number|null; item_name:string; quantity:number; total:number; status:string; rating:number|null; created_at:string };
type Report = { date:string; orders_count:number; items_sold:number; revenue:number; average_order:number; top_items:{name:string;quantity:number}[]; orders:{id:number;customer:string;item:string;quantity:number;total:number;status:string;time:string;rating:number|null}[] };
type ThemeMode = "light" | "dark";
type Language = "ru" | "en" | "kk";

const money = (n:number) => new Intl.NumberFormat("en-US", {style:"currency",currency:"KZT",maximumFractionDigits:0}).format(n).replace("KZT","₸");
const costMoney = (n:number) => `${new Intl.NumberFormat("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).format(n)} ₸`;
const DISH_IMAGES = [
  "https://images.unsplash.com/photo-1544025162-d76694265947?auto=format&fit=crop&w=900&q=80",
  "https://images.unsplash.com/photo-1504674900247-0877df9cc836?auto=format&fit=crop&w=900&q=80",
  "https://images.unsplash.com/photo-1559847844-5315695dadae?auto=format&fit=crop&w=900&q=80",
  "https://images.unsplash.com/photo-1525351484163-7529414344d8?auto=format&fit=crop&w=900&q=80",
  "https://images.unsplash.com/photo-1547592180-85f173990554?auto=format&fit=crop&w=900&q=80",
  "https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=900&q=80",
];
const LEGACY_STAFF_PERMISSIONS = ["inventory","menu","orders","finance","staff","settings","customers"];
const hasPermission = (account:Account|null, permission:string) =>
  account?.role === "staff" && (account.permissions?.includes(permission) ?? LEGACY_STAFF_PERMISSIONS.includes(permission));
const TEXT = {
  ru: {
    workspace: "Рабочее пространство",
    overview: "Обзор",
    menu: "Меню",
    profile: "Профиль",
    operations: "Операции",
    customers: "Клиенты",
    signOut: "Выйти",
    signIn: "Войти",
    welcomeBack: "С возвращением",
    guestAccount: "ЛИЧНЫЙ АККАУНТ",
    guestRole: "Гостевой аккаунт",
    staffRole: "Рабочее пространство"
  },
  en: {
    workspace: "Workspace",
    overview: "Overview",
    menu: "Menu",
    profile: "Profile",
    operations: "Operations",
    customers: "Customers",
    signOut: "Sign out",
    signIn: "Sign in",
    welcomeBack: "WELCOME BACK",
    guestAccount: "GUEST ACCOUNT",
    guestRole: "Guest account",
    staffRole: "Staff workspace"
  },
  kk: {
    workspace: "Жұмыс кеңістігі",
    overview: "Шолу",
    menu: "Мәзір",
    profile: "Профиль",
    operations: "Операциялар",
    customers: "Клиенттер",
    signOut: "Шығу",
    signIn: "Кіру",
    welcomeBack: "ҚАЙТА ҚОСЫЛДЫҢЫЗ",
    guestAccount: "ҚОНАҚ АККАУНТЫ",
    guestRole: "Қонақ аккаунты",
    staffRole: "Жұмыс кеңістігі"
  }
} as const;

export default function Home() {
  const [account, setAccount] = useState<Account | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState<"login"|"register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [selectedCustomerId, setSelectedCustomerId] = useState<number|null>(null);
  const [tab, setTab] = useState("Overview");
  const [menu, setMenu] = useState<MenuItem[]>([]);
  const [managedMenu, setManagedMenu] = useState<MenuItem[]>([]);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [recommended, setRecommended] = useState<MenuItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [language, setLanguage] = useState<Language>("ru");
  const [theme, setTheme] = useState<ThemeMode>("light");
  const [apiAvailable, setApiAvailable] = useState<boolean | null>(null);
  const [date, setDate] = useState(new Date().toISOString().slice(0,10));
  const [search, setSearch] = useState("");
  const [draftName, setDraftName] = useState("");
  const [draftAllergies, setDraftAllergies] = useState<string[]>([]);
  const [draftDiet, setDraftDiet] = useState("No restriction");
  const [draftStatus, setDraftStatus] = useState("Regular");
  const [draftNotes, setDraftNotes] = useState("");
  const [draftCuisines, setDraftCuisines] = useState("");
  const [draftFavorites, setDraftFavorites] = useState("");
  const [draftDislikes, setDraftDislikes] = useState("");
  const [draftBudgetMin, setDraftBudgetMin] = useState("");
  const [draftBudgetMax, setDraftBudgetMax] = useState("");
  const [draftSpice, setDraftSpice] = useState(1);
  const [orderBusy, setOrderBusy] = useState<number | null>(null);
  const [statusBusy, setStatusBusy] = useState<number | null>(null);
  const [menuBusy, setMenuBusy] = useState(false);
  const [ratingBusy, setRatingBusy] = useState<number | null>(null);

  const currentText = TEXT[language];

  useEffect(() => {
    const storedLanguage = (localStorage.getItem("gastro-language") as Language | null) || "ru";
    const storedTheme = (localStorage.getItem("gastro-theme") as ThemeMode | null) || "light";
    setLanguage(storedLanguage);
    setTheme(storedTheme);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.lang = language;
    localStorage.setItem("gastro-language", language);
    localStorage.setItem("gastro-theme", theme);
  }, [theme, language]);

  useEffect(() => {
    apiRequest<Account>("/auth/me")
      .then(setAccount)
      .catch((requestError: unknown) => {
        if (!(requestError instanceof Error && "status" in requestError && requestError.status === 401)) {
          setAuthError(requestError instanceof Error ? requestError.message : "Could not check your sign-in.");
        }
      })
      .finally(() => setAuthLoading(false));
  }, []);

  const loadAll = useCallback(async () => {
    if (!account) return;
    setLoading(true); setError("");
    setLoadFailed(false);
    const healthCheck = apiRequest<{status:string}>("/health")
      .then(() => setApiAvailable(true))
      .catch(() => setApiAvailable(false));
    try {
      const [m,cs,staffMenu] = await Promise.all([
        apiRequest<MenuItem[]>("/menu"),
        hasPermission(account,"customers") ? apiRequest<Customer[]>("/customers") : Promise.resolve([]),
        hasPermission(account,"menu") ? apiRequest<MenuItem[]>("/menu/manage") : Promise.resolve([]),
      ]);
      const activeCustomerId = account.role === "guest"
        ? account.customer_id
        : selectedCustomerId && cs.some((item) => item.id === selectedCustomerId)
          ? selectedCustomerId
          : cs[0]?.id ?? null;
      if (account.role === "staff") setSelectedCustomerId(activeCustomerId);
      const [c,recs,o,r] = await Promise.all([
        activeCustomerId ? apiRequest<Customer>(`/customers/${activeCustomerId}`) : Promise.resolve(null),
        activeCustomerId ? apiRequest<{items:MenuItem[]}>(`/menu/recommendations?customer_id=${activeCustomerId}`) : Promise.resolve({items:[]}),
        hasPermission(account,"orders") ? apiRequest<Order[]>("/orders") : Promise.resolve([]),
        hasPermission(account,"finance") ? apiRequest<Report>(`/reports/daily?date=${date}`) : Promise.resolve(null),
      ]);
      setMenu(m); setManagedMenu(staffMenu); setCustomer(c); setCustomers(cs); setOrders(o); setReport(r); setRecommended(recs.items);
      if (c) {
        setDraftName(c.name); setDraftAllergies(c.allergies); setDraftDiet(c.diet); setDraftStatus(c.status); setDraftNotes(c.notes);
        setDraftCuisines(c.cuisine_preferences.join(", ")); setDraftFavorites(c.favorite_dishes.join(", "));
        setDraftDislikes(c.disliked_ingredients.join(", ")); setDraftBudgetMin(c.budget_min == null ? "" : String(c.budget_min));
        setDraftBudgetMax(c.budget_max == null ? "" : String(c.budget_max)); setDraftSpice(c.spice_level);
      }
    } catch (e) {
      setLoadFailed(true);
      setError(e instanceof Error ? e.message : "Could not connect to the API.");
    }
    finally {
      await healthCheck;
      setLoading(false);
    }
  }, [account, date, selectedCustomerId]);
  useEffect(() => { if (account) void loadAll(); }, [account, loadAll]);
  const filteredMenu = useMemo(() => menu.filter(item => `${item.name} ${item.category} ${item.ingredients.join(" ")}`.toLowerCase().includes(search.toLowerCase())), [menu,search]);

  async function savePreferences() {
    setSaved(false); setError("");
    const minimum = draftBudgetMin.trim() === "" ? null : Number(draftBudgetMin);
    const maximum = draftBudgetMax.trim() === "" ? null : Number(draftBudgetMax);
    if (!draftName.trim()) {
      setError("Please enter your name before saving.");
      return;
    }
    if ([minimum, maximum].some(value => value !== null && (!Number.isFinite(value) || value < 0))) {
      setError("Enter a valid, non-negative budget.");
      return;
    }
    if (minimum !== null && maximum !== null && minimum > maximum) {
      setError("Your minimum budget cannot be greater than your maximum budget.");
      return;
    }
    setSaving(true);
    try {
      if (!customer) throw new Error("Select a guest profile first.");
      const updated = await apiRequest<Customer>(`/customers/${customer.id}/preferences`, { method:"PUT", body:JSON.stringify({
        name:draftName.trim(), allergies:draftAllergies, diet:draftDiet, ...(account?.role === "staff" ? {status:draftStatus} : {}), notes:draftNotes,
        cuisine_preferences:draftCuisines.split(",").map(value=>value.trim()).filter(Boolean),
        favorite_dishes:draftFavorites.split(",").map(value=>value.trim()).filter(Boolean),
        disliked_ingredients:draftDislikes.split(",").map(value=>value.trim()).filter(Boolean),
        budget_min:minimum, budget_max:maximum,
        spice_level:draftSpice
      }) });
      setCustomer(updated); setSaved(true);
      const recs = await apiRequest<{items:MenuItem[]}>(`/menu/recommendations?customer_id=${customer.id}`);
      setRecommended(recs.items);
    } catch(e) { setError(e instanceof Error ? e.message : "Could not save preferences."); }
    finally { setSaving(false); }
  }
  async function rateOrder(orderId:number, rating:number) {
    setRatingBusy(orderId); setError("");
    try {
      await apiRequest(`/orders/${orderId}/rating`, {method:"PUT", body:JSON.stringify({rating})});
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not save the rating."); }
    finally { setRatingBusy(null); }
  }
  async function placeOrder(item:MenuItem) {
    setOrderBusy(item.id); setError(""); setNotice("");
    try {
      await apiRequest("/orders", {method:"POST", body:JSON.stringify({...(account?.role === "staff" && customer ? {customer_id:customer.id} : {}),item_id:item.id,quantity:1})});
      setNotice("Order recorded as placed. No payment or completed sale was recorded.");
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not place order."); }
    finally { setOrderBusy(null); }
  }

  async function updateOrderStatus(orderId:number, status:string) {
    setStatusBusy(orderId); setError(""); setNotice("");
    try {
      await apiRequest(`/orders/${orderId}/status`, {method:"PUT", body:JSON.stringify({status})});
      setNotice(`Order #${String(orderId).padStart(4, "0")} updated to ${status.toLowerCase()}.`);
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not update the order status."); }
    finally { setStatusBusy(null); }
  }

  async function saveMenuItem(itemId:number|null, payload:MenuItemPayload):Promise<boolean> {
    setMenuBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<MenuItem>(itemId === null ? "/menu" : `/menu/${itemId}`, {
        method:itemId === null ? "POST" : "PUT",
        body:JSON.stringify(payload),
      });
      setNotice(itemId === null ? "Menu item created." : "Menu item updated.");
      await loadAll();
      return true;
    } catch(e) { setError(e instanceof Error ? e.message : "Could not save the menu item."); }
    finally { setMenuBusy(false); }
    return false;
  }

  async function archiveMenuItem(itemId:number) {
    if (!window.confirm("Archive this dish? Existing order history will be kept.")) return;
    setMenuBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/menu/${itemId}`, {method:"DELETE"});
      setNotice("Dish archived; existing order history was kept.");
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not archive the menu item."); }
    finally { setMenuBusy(false); }
  }

  async function uploadMenuImage(itemId:number, file:File) {
    setMenuBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<MenuItem>(`/menu/${itemId}/image`, {
        method:"POST", body:file, headers:{"Content-Type":file.type},
      });
      setNotice("Dish image uploaded.");
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not upload the dish image."); }
    finally { setMenuBusy(false); }
  }

  async function removeMenuImage(itemId:number) {
    setMenuBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/menu/${itemId}/image`, {method:"DELETE"});
      setNotice("Dish image removed.");
      await loadAll();
    } catch(e) { setError(e instanceof Error ? e.message : "Could not remove the dish image."); }
    finally { setMenuBusy(false); }
  }

  async function submitAuth(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true); setAuthError("");
    try {
      const session = await apiRequest<Account>(authMode === "register" ? "/auth/register" : "/auth/login", {
        method:"POST",
        body:JSON.stringify(authMode === "register"
          ? {name:authName,email:authEmail,password:authPassword}
          : {email:authEmail,password:authPassword}),
      });
      setAccount(session);
      setAuthPassword("");
    } catch (requestError) {
      setAuthError(requestError instanceof Error ? requestError.message : "Could not sign in.");
    } finally { setAuthBusy(false); }
  }
  async function signOut() {
    try {
      await apiRequest<void>("/auth/logout", {method:"POST"});
      setAccount(null); setCustomer(null); setCustomers([]); setOrders([]); setReport(null);
      setTab("Overview");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not sign out.");
    }
  }

  if (authLoading) return <main className="auth-shell"><div className="auth-card">Checking your session…</div></main>;
  if (!account) return (
    <main className="auth-shell">
      <div className="auth-card">
        <div className="auth-topbar">
          <div className="brand"><span className="brand-mark">GA</span><div><b>Gastro ai</b><small>RESTAURANT OPERATIONS</small></div></div>
          <div className="auth-toolbar">
            <div className="segmented small-segmented">
              {(["ru","en","kk"] as Language[]).map((lang) => (
                <button key={lang} type="button" className={language === lang ? "active" : ""} onClick={() => setLanguage(lang)}>{lang.toUpperCase()}</button>
              ))}
            </div>
            <button type="button" className="theme-toggle" onClick={() => setTheme((value) => value === "light" ? "dark" : "light")}>{theme === "light" ? "☾" : "☀"}</button>
          </div>
        </div>
        <form onSubmit={submitAuth}>
          <span className="eyebrow">{authMode === "register" ? currentText.guestAccount : currentText.welcomeBack}</span>
          <h1>{authMode === "register" ? "Make it personal." : "Good to see you."}</h1>
          <p>{authMode === "register" ? "Create an account to save your dining preferences." : "Sign in to your dining workspace."}</p>
          {authMode === "register" && <label className="field-label">Full name<input value={authName} onChange={(event)=>setAuthName(event.target.value)} required maxLength={120} autoComplete="name"/></label>}
          <label className="field-label">Email<input type="email" value={authEmail} onChange={(event)=>setAuthEmail(event.target.value)} required maxLength={180} autoComplete="email"/></label>
          <label className="field-label">Password<input type="password" value={authPassword} onChange={(event)=>setAuthPassword(event.target.value)} required minLength={authMode === "register" ? 12 : 1} maxLength={128} autoComplete={authMode === "register" ? "new-password" : "current-password"}/></label>
          {authError && <p className="error-banner" role="alert">{authError}</p>}
          <button className="button dark auth-submit" type="submit" disabled={authBusy}>{authBusy ? "Please wait…" : authMode === "register" ? "Create guest account" : currentText.signIn} <span>→</span></button>
          <button className="text-button auth-toggle" type="button" onClick={()=>{setAuthMode(authMode === "register" ? "login" : "register");setAuthError("");}}>
            {authMode === "register" ? "Already have an account? Sign in" : "New guest? Create an account"}
          </button>
        </form>
      </div>
    </main>
  );

  const tabMap = {
    Overview: currentText.overview,
    "Menu & matches": currentText.menu,
    "My profile": currentText.profile,
    "Guest profile": currentText.profile,
    Operations: currentText.operations,
    Customers: currentText.customers,
    Inventory: "Inventory",
    Finance: "Finance",
    Staff: "Staff",
    Settings: "Settings",
  } as const;
  const nav = [
    {name:"Overview",label:currentText.overview,icon:"◫"},
    ...(account.role==="staff"&&hasPermission(account,"menu")?[{name:"Menu & matches",label:currentText.menu,icon:"⌕"}]:[]),
    ...(account.role==="guest"?[{name:"Menu & matches",label:currentText.menu,icon:"⌕"}]:[]),
    ...(account.role==="staff"&&hasPermission(account,"customers")?[{name:"Guest profile",label:currentText.profile,icon:"◎"}]:[]),
    ...(account.role==="guest"?[{name:"My profile",label:currentText.profile,icon:"◎"}]:[]),
    ...(hasPermission(account,"orders")||hasPermission(account,"finance")?[{name:"Operations",label:currentText.operations,icon:"▤"}]:[]),
    ...(hasPermission(account,"customers")?[{name:"Customers",label:currentText.customers,icon:"♧"}]:[]),
    ...(hasPermission(account,"inventory")?[{name:"Inventory",label:"Inventory",icon:"◉"}]:[]),
    ...(hasPermission(account,"finance")?[{name:"Finance",label:"Finance",icon:"◒"}]:[]),
    ...(hasPermission(account,"staff")?[{name:"Staff",label:"Staff",icon:"♧"}]:[]),
    ...(hasPermission(account,"settings")?[{name:"Settings",label:"Settings",icon:"⚙"}]:[]),
  ];
  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">GA</span><div><b>Gastro ai</b><small>RESTAURANT OPERATIONS</small></div></div>
        <div className="workspace-label">{currentText.workspace.toUpperCase()}</div>
        <nav>{nav.map(n=><button key={n.name} onClick={()=>setTab(n.name)} className={`nav-item ${tab===n.name?"active":""}`}><span className="nav-icon">{n.icon}</span>{n.label}{n.name==="Operations"&&<span className="nav-dot"/>}</button>)}</nav>
        <div className="sidebar-bottom"><div className="help-icon">?</div><div><b>Need a hand?</b><small>Talk to your team lead</small></div><span className="side-arrow">↗</span></div>
        <div className="profile-mini"><div className="avatar">{(account.name.match(/\b\w/g) || []).slice(0,2).join("").toUpperCase() || "G"}</div><div><b>{customer?.name || account.name}</b><small>{account.role === "staff" ? currentText.staffRole : currentText.guestRole}</small></div><button className="more signout-button" onClick={()=>void signOut()} type="button">{currentText.signOut}</button></div>
      </aside>
      <section className="main">
        <header className="topbar"><div className="crumb">{currentText.workspace} <span>/</span> <b>{tabMap[tab as keyof typeof tabMap] ?? tab}</b></div><div className="top-actions"><div className="segmented small-segmented">
          {(["ru","en","kk"] as Language[]).map((lang) => (
            <button key={lang} type="button" className={language === lang ? "active" : ""} onClick={() => setLanguage(lang)}>{lang.toUpperCase()}</button>
          ))}
        </div><button type="button" className="theme-toggle" onClick={() => setTheme((value) => value === "light" ? "dark" : "light")}>{theme === "light" ? "☾" : "☀"}</button><span className="open-status"><i style={{background:apiAvailable===false?"#c56b53":undefined}}/>{apiAvailable===null?"Checking API…":apiAvailable?"API connected":"API unavailable"}</span><button className="icon-button" aria-label="Notifications">♧<em/></button><div className="avatar small">{(account.name.match(/\b\w/g) || []).slice(0,2).join("").toUpperCase() || "G"}</div></div></header>
        <div className="content">
          {error && <div className="error-banner" role="alert"><span>{error}</span>{loadFailed&&<button type="button" onClick={()=>void loadAll()}>Retry</button>}<button type="button" onClick={()=>setError("")} aria-label="Dismiss error">×</button></div>}
          {notice && <div className="notice" role="status"><span>✓</span><div>{notice}<button type="button" className="text-button" onClick={()=>setNotice("")}>Dismiss</button></div></div>}
          {loading && <div className="loading-line">Loading your workspace…</div>}
          {!loading && <>
          {tab==="Overview" && <Overview customer={customer} report={report} menu={menu} recommended={recommended} setTab={setTab} placeOrder={placeOrder} orderBusy={orderBusy} isStaff={account.role==="staff"} canManageOrders={hasPermission(account,"orders")} canManageInventory={hasPermission(account,"inventory")}/>}
          {tab==="Menu & matches" && <MenuView items={filteredMenu} recommended={recommended} search={search} setSearch={setSearch} placeOrder={placeOrder} orderBusy={orderBusy} hasMenu={menu.length>0} isStaff={account.role==="staff"} canManageRecipes={hasPermission(account,"inventory")} managedItems={managedMenu} saveMenuItem={saveMenuItem} archiveMenuItem={archiveMenuItem} uploadMenuImage={uploadMenuImage} removeMenuImage={removeMenuImage} menuBusy={menuBusy}/>}
          {(tab==="My profile" || tab==="Guest profile") && customer && <>
            <Profile name={draftName} setName={setDraftName} allergies={draftAllergies} setAllergies={setDraftAllergies} diet={draftDiet} setDiet={setDraftDiet} status={draftStatus} setStatus={setDraftStatus} notes={draftNotes} setNotes={setDraftNotes} save={savePreferences} saved={saved} saving={saving} isStaff={account.role==="staff"}/>
            <TastePreferences cuisines={draftCuisines} setCuisines={setDraftCuisines} favorites={draftFavorites} setFavorites={setDraftFavorites} dislikes={draftDislikes} setDislikes={setDraftDislikes} budgetMin={draftBudgetMin} setBudgetMin={setDraftBudgetMin} budgetMax={draftBudgetMax} setBudgetMax={setDraftBudgetMax} spice={draftSpice} setSpice={setDraftSpice} save={savePreferences} saved={saved} saving={saving}/>
          </>}
          {(tab==="My profile" || tab==="Guest profile") && !customer && <p className="empty-cell">Select a guest in the customer directory first.</p>}
          {tab==="Operations" && account.role==="staff" && (hasPermission(account,"orders")||hasPermission(account,"finance")) && <>
            <Operations report={report} orders={orders} canViewFinance={hasPermission(account,"finance")} date={date} setDate={setDate} updateOrderStatus={updateOrderStatus} statusBusy={statusBusy}/>
            <RatingsPanel orders={orders} rateOrder={rateOrder} ratingBusy={ratingBusy}/>
          </>}
          {tab==="Customers" && account.role==="staff" && <Customers customers={customers} onSelect={(id)=>{setSelectedCustomerId(id);setTab("Guest profile");}}/>}
          {tab==="Inventory" && hasPermission(account,"inventory") && <InventoryModule/>}
          {tab==="Finance" && hasPermission(account,"finance") && <FinanceModule/>}
          {tab==="Staff" && hasPermission(account,"staff") && <StaffModule accountId={account.id}/>}
          {tab==="Settings" && hasPermission(account,"settings") && <SettingsModule/>}
          </>}
          <footer><span>© 2026 Gastro ai. Thoughtful service, remembered.</span><span>Built for people, not just orders.</span></footer>
        </div>
      </section>
      <ChatAssistant
        key={`${account.role}:${account.role === "guest" ? account.customer_id : selectedCustomerId ?? "none"}`}
        customerId={account.role === "guest" ? account.customer_id : selectedCustomerId}
        isStaff={account.role === "staff"}
        canAccessDining={hasPermission(account, "customers")}
      />
    </main>
  );
}

function PageHeading({eyebrow,title,desc,action}:{eyebrow:string;title:React.ReactNode;desc:string;action?:React.ReactNode}) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{desc}</p></div>{action}</div>;
}
function Overview({customer,report,menu,recommended,setTab,placeOrder,orderBusy,isStaff,canManageOrders,canManageInventory}:{customer:Customer|null;report:Report|null;menu:MenuItem[];recommended:MenuItem[];setTab:(s:string)=>void;placeOrder:(i:MenuItem)=>void;orderBusy:number|null;isStaff:boolean;canManageOrders:boolean;canManageInventory:boolean}) {
  const primaryTab = isStaff ? canManageOrders ? "Operations" : canManageInventory ? "Inventory" : "Menu & matches" : "Menu & matches";
  const primaryAction = isStaff ? canManageOrders ? "Open order ledger" : canManageInventory ? "Review inventory" : "Explore menu" : "Explore menu";
  return <>
    <PageHeading eyebrow={isStaff?"RESTAURANT OPERATIONS":"YOUR PERSONAL DINING"} title={isStaff?<>Restaurant overview<span className="period">.</span></>:<>Good to see you, {customer?.name?.split(" ")[0] || "there"}<span className="period">.</span></>} desc={isStaff?"A live view of the restaurant tools available to your role.":"A little more personal, every time you sit down."} action={<button className="button dark" onClick={()=>setTab(primaryTab)}>{primaryAction} <span>↗</span></button>}/>
    <div className="welcome-card"><div className="welcome-copy"><span className="tag light-tag">{isStaff?"SERVICE SNAPSHOT":"MADE AROUND YOU"}</span><h2>{isStaff?<>Service, at a<br/>glance.</>:<>Your preferences.<br/>Already at the table.</>}</h2><p>{isStaff?"Review order activity, inventory, and recorded expenses using the tools available to your role.":"We use saved preferences to help find dishes that fit. Always confirm allergy details with restaurant staff."}</p><button className="text-button light-text" onClick={()=>setTab(isStaff?primaryTab:"My profile")}>{isStaff?primaryAction:"Review my profile"} <span>→</span></button></div><div className="welcome-art"><div className="plate plate-outer"><div className="plate plate-inner"><div className="food-leaf leaf-one"/><div className="food-leaf leaf-two"/><div className="food-dot dot-one"/><div className="food-dot dot-two"/><div className="food-dot dot-three"/></div></div><span className="art-note">{isStaff?"RECORDED SERVICE DATA":"FRESH, THOUGHTFUL, YOURS"}</span></div></div>
    <div className="section-title"><div><h2>Picked for you</h2><p>Based on your current profile</p></div><button className="text-button" onClick={()=>setTab("Menu & matches")}>See all dishes <span>→</span></button></div>
    <div className="dish-grid">{recommended.length?recommended.slice(0,3).map(item=><DishCard key={item.id} item={item} action={()=>placeOrder(item)} busy={orderBusy===item.id}/>):<p className="empty-cell">No dishes currently match your saved preferences.</p>}</div>
    <div className="overview-bottom"><div className="panel preference-panel" hidden={isStaff && !customer}><div className="panel-head"><div><div className="eyebrow">YOUR PROFILE</div><h3>Small details, better service</h3></div><button className="round-arrow" onClick={()=>setTab(isStaff?"Guest profile":"My profile")}>↗</button></div><div className="preference-row"><span className="pref-icon">⌁</span><div><b>Allergy notes</b><small>{customer?.allergies?.length?customer.allergies.join(", "):"No allergies added"}</small></div><span className="pref-status">SAVED</span></div><div className="preference-row"><span className="pref-icon">◉</span><div><b>Dietary preference</b><small>{customer?.diet || "No restriction"}</small></div></div><div className="preference-row"><span className="pref-icon">✳</span><div><b>Customer status</b><small>{customer?.status || "Regular"} guest</small></div></div></div>
      {isStaff && report && <div className="panel stats-panel"><div className="panel-head"><div><div className="eyebrow">TODAY AT A GLANCE</div><h3>Service snapshot</h3></div><span className="tiny-badge">LIVE DATA</span></div><div className="stats-grid"><div><small>Orders today</small><strong>{report?.orders_count ?? 0}</strong><span className="stat-caption">Across all guests</span></div><div><small>Menu choices</small><strong>{menu.length}</strong><span className="stat-caption">Available dishes</span></div><div><small>Daily revenue</small><strong>{money(report?.revenue ?? 0)}</strong><span className="stat-caption">Completed orders</span></div><div><small>Avg. order</small><strong>{money(report?.average_order ?? 0)}</strong><span className="stat-caption">Per transaction</span></div></div><button className="report-link" onClick={()=>setTab("Operations")}>Open operations report <span>→</span></button></div>}</div>
  </>;
}
function DishCard({item,action,busy}:{item:MenuItem;action:()=>void;busy:boolean}) {
  const image = item.image_url ? apiAssetUrl(item.image_url) : DISH_IMAGES[(item.id - 1) % DISH_IMAGES.length];
  return <article className="dish-card"><div className="dish-visual"><Image src={image} alt={item.name} className="dish-image" fill sizes="(max-width: 700px) 100vw, (max-width: 1200px) 50vw, 33vw" /><span className="dish-category">{item.category}</span></div><div className="dish-info"><div className="dish-title-row"><h3>{item.name}</h3><b>{money(item.price)}</b></div><p>{item.description}</p>{item.match_reasons?.[0]&&<p className="match-reason">{item.match_reasons[0]}</p>}<div className="tag-row">{item.diet_tags.slice(0,2).map(t=><span key={t} className="tag">{t}</span>)}</div><small className={`allergen-note ${item.allergen_info_complete?"":"allergen-unknown"}`}>{item.allergen_info_complete?"Allergen details on file · confirm with staff":"Allergen details not confirmed"}</small><button className="dish-action" onClick={action} disabled={busy}>{busy?"Recording…":"Record order"} <span>↗</span></button></div></article>;
}
function MenuView({items,recommended,search,setSearch,placeOrder,orderBusy,hasMenu,isStaff,canManageRecipes,managedItems,saveMenuItem,archiveMenuItem,uploadMenuImage,removeMenuImage,menuBusy}:{items:MenuItem[];recommended:MenuItem[];search:string;setSearch:(s:string)=>void;placeOrder:(i:MenuItem)=>void;orderBusy:number|null;hasMenu:boolean;isStaff:boolean;canManageRecipes:boolean;managedItems:MenuItem[];saveMenuItem:(id:number|null,item:MenuItemPayload)=>Promise<boolean>;archiveMenuItem:(id:number)=>void;uploadMenuImage:(id:number,file:File)=>void;removeMenuImage:(id:number)=>void;menuBusy:boolean}) {
  if (isStaff) return <MenuManagement items={managedItems} search={search} setSearch={setSearch} canManageRecipes={canManageRecipes} saveMenuItem={saveMenuItem} archiveMenuItem={archiveMenuItem} uploadMenuImage={uploadMenuImage} removeMenuImage={removeMenuImage} busy={menuBusy}/>;
  const safeIds = new Set(recommended.map(i=>i.id));
  return <><PageHeading eyebrow="THE MENU" title="Good food, with context." desc="Know what's in every dish. Matches are based on the preferences saved in your profile."/><div className="menu-tools"><label className="search-box"><span>⌕</span><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search dishes or ingredients"/></label><span className="results-count">{items.length} dishes</span></div><div className="notice"><span>ⓘ</span><div><b>Allergy-aware matching is a guide, not a guarantee.</b><p>Ingredient lists may not reflect cross-contact. Please confirm with restaurant staff before ordering.</p></div></div><div className="dish-grid menu-grid">{items.length?items.map(item=><div className="dish-wrap" key={item.id}><DishCard item={item} action={()=>placeOrder(item)} busy={orderBusy===item.id}/><div className={`match-strip ${safeIds.has(item.id)?"match-ok":"match-warn"}`}>{safeIds.has(item.id)?"✓ Matches saved profile":"! Check your profile before ordering"}</div><div className="ingredients"><b>Ingredients</b><p>{item.ingredients.join(" · ")}</p>{item.allergens.length>0&&<p className="allergen-line">Declared allergens: {item.allergens.join(", ")}</p>}</div></div>):<p className="empty-cell">{hasMenu?"No dishes match your search.":"No dishes are currently available."}</p>}</div></>;
}
type MenuDraft = {name:string;category:string;description:string;ingredients:string;allergens:string;diet_tags:string;price:string;available:boolean;cuisine:string;spice_level:string;allergen_info_complete:boolean};
const emptyMenuDraft:MenuDraft={name:"",category:"",description:"",ingredients:"",allergens:"",diet_tags:"",price:"",available:true,cuisine:"",spice_level:"0",allergen_info_complete:false};
function MenuManagement({items,search,setSearch,canManageRecipes,saveMenuItem,archiveMenuItem,uploadMenuImage,removeMenuImage,busy}:{items:MenuItem[];search:string;setSearch:(s:string)=>void;canManageRecipes:boolean;saveMenuItem:(id:number|null,item:MenuItemPayload)=>Promise<boolean>;archiveMenuItem:(id:number)=>void;uploadMenuImage:(id:number,file:File)=>void;removeMenuImage:(id:number)=>void;busy:boolean}) {
  const [draft,setDraft]=useState<MenuDraft>(emptyMenuDraft);
  const [editingId,setEditingId]=useState<number|null>(null);
  const [recipeItem,setRecipeItem]=useState<MenuItem|null>(null);
  const [availability,setAvailability]=useState<"all"|"available"|"archived">("all");
  const filtered=items.filter(item=>
    (availability==="all"||(availability==="available"?item.available:!item.available))&&
    `${item.name} ${item.category} ${item.ingredients.join(" ")}`.toLowerCase().includes(search.toLowerCase())
  );
  function setField<K extends keyof MenuDraft>(key:K,value:MenuDraft[K]) {
    setDraft(current=>({...current,[key]:value}));
  }
  function editItem(item:MenuItem) {
    setEditingId(item.id);
    setDraft({
      name:item.name,category:item.category,description:item.description,
      ingredients:item.ingredients.join(", "),allergens:item.allergens.join(", "),
      diet_tags:item.diet_tags.join(", "),price:String(item.price),available:item.available,
      cuisine:item.cuisine,spice_level:String(item.spice_level),allergen_info_complete:item.allergen_info_complete,
    });
  }
  function resetForm() {
    setEditingId(null);
    setDraft({...emptyMenuDraft});
  }
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload:MenuItemPayload={
      name:draft.name.trim(),category:draft.category.trim(),description:draft.description.trim(),
      ingredients:draft.ingredients.split(",").map(value=>value.trim()).filter(Boolean),
      allergens:draft.allergens.split(",").map(value=>value.trim()).filter(Boolean),
      diet_tags:draft.diet_tags.split(",").map(value=>value.trim()).filter(Boolean),
      price:Number(draft.price),available:draft.available,cuisine:draft.cuisine.trim()||"Unknown",
      spice_level:Number(draft.spice_level),allergen_info_complete:draft.allergen_info_complete,
    };
    if(await saveMenuItem(editingId,payload)) resetForm();
  }
  return <>
    <PageHeading eyebrow="RESTAURANT OPERATIONS / MENU" title="Menu management" desc="Maintain the dishes shown to guests. Archiving keeps historical orders intact."/>
    <div className="menu-admin-layout">
      <form className="panel menu-editor" onSubmit={submit}>
        <div className="panel-head"><div><div className="eyebrow">{editingId===null?"ADD TO THE MENU":"EDIT MENU ITEM"}</div><h3>{editingId===null?"Create a dish":"Update dish details"}</h3></div>{editingId!==null&&<button type="button" className="text-button" onClick={resetForm}>Cancel</button>}</div>
        <label className="field-label">Dish name<input value={draft.name} onChange={event=>setField("name",event.target.value)} required maxLength={140}/></label>
        <div className="menu-editor-grid">
          <label className="field-label">Category<input value={draft.category} onChange={event=>setField("category",event.target.value)} required maxLength={60}/></label>
          <label className="field-label">Price (₸)<input type="number" value={draft.price} onChange={event=>setField("price",event.target.value)} min="0.01" step="any" required/></label>
          <label className="field-label">Cuisine<input value={draft.cuisine} onChange={event=>setField("cuisine",event.target.value)} maxLength={80}/></label>
          <label className="field-label">Spice level (0–5)<input type="number" value={draft.spice_level} onChange={event=>setField("spice_level",event.target.value)} min="0" max="5" step="1" required/></label>
        </div>
        <label className="field-label">Description<textarea value={draft.description} onChange={event=>setField("description",event.target.value)} rows={3} maxLength={2000}/></label>
        <label className="field-label">Ingredients <small>Separate items with commas</small><input value={draft.ingredients} onChange={event=>setField("ingredients",event.target.value)} placeholder="tomato, basil, olive oil"/></label>
        <label className="field-label">Declared allergens <small>Separate items with commas</small><input value={draft.allergens} onChange={event=>setField("allergens",event.target.value)} placeholder="milk, wheat"/></label>
        <label className="field-label">Diet tags <small>Separate items with commas</small><input value={draft.diet_tags} onChange={event=>setField("diet_tags",event.target.value)} placeholder="vegetarian, gluten-free"/></label>
        <label className="menu-check"><input type="checkbox" checked={draft.available} onChange={event=>setField("available",event.target.checked)}/> Available to order</label>
        <label className="menu-check"><input type="checkbox" checked={draft.allergen_info_complete} onChange={event=>setField("allergen_info_complete",event.target.checked)}/> Allergen data has been reviewed</label>
        <p className="menu-safety-note">Only mark allergen data reviewed after checking the restaurant’s ingredient records. This does not verify cross-contact.</p>
        <button className="button dark" type="submit" disabled={busy}>{busy?"Saving…":editingId===null?"Add dish":"Save changes"} <span>→</span></button>
      </form>
      <section className="panel menu-inventory-panel">
        <div className="panel-head"><div><h3>Dish catalog</h3><p>{items.length} total items</p></div><span className="tiny-badge">{filtered.length} SHOWN</span></div>
        <div className="menu-admin-tools">
          <label className="search-box"><span>⌕</span><input value={search} onChange={event=>setSearch(event.target.value)} placeholder="Search dishes or ingredients"/></label>
          <div className="menu-filter" aria-label="Filter menu items">{(["all","available","archived"] as const).map(value=><button type="button" key={value} className={availability===value?"selected":""} onClick={()=>setAvailability(value)}>{value==="all"?"All":value==="available"?"Available":"Archived"}</button>)}</div>
        </div>
        <div className="menu-admin-list">{filtered.length?filtered.map(item=><article className="menu-admin-row" key={item.id}>
          <div className="menu-admin-meta"><div className="menu-admin-name"><div className="menu-admin-thumb">{item.image_url?<Image src={apiAssetUrl(item.image_url)} alt={item.name} fill sizes="72px"/>:<span>Photo</span>}</div><div><b>{item.name}</b><span>{item.category} · {money(item.price)}</span></div></div><span className={`availability-pill ${item.available?"on":"off"}`}>{item.available?"Available":"Archived"}</span></div>
          <p>{item.description||"No description provided."}</p>
          <small>{item.ingredients.join(" · ")||"No ingredients listed"}</small>
          <div className="menu-row-actions"><button type="button" className="text-button" onClick={()=>editItem(item)}>Edit</button>{canManageRecipes&&<button type="button" className="text-button" onClick={()=>setRecipeItem(item)}>Recipe & cost</button>}<label className="upload-image-control">Upload image<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={event=>{const file=event.target.files?.[0];if(file)uploadMenuImage(item.id,file);event.currentTarget.value="";}}/></label>{item.image_url&&<button type="button" className="text-button archive-action" disabled={busy} onClick={()=>removeMenuImage(item.id)}>Remove image</button>}<button type="button" className="text-button archive-action" disabled={busy||!item.available} onClick={()=>archiveMenuItem(item.id)}>Archive</button></div>
        </article>):<p className="empty-cell">No menu items match this filter.</p>}</div>
      </section>
    </div>
    {recipeItem&&<RecipeEditor item={recipeItem} onClose={()=>setRecipeItem(null)}/>}
  </>;
}
function RecipeEditor({item,onClose}:{item:MenuItem;onClose:()=>void}) {
  const [inventory,setInventory]=useState<RecipeInventoryItem[]>([]);
  const [lines,setLines]=useState<{inventory_item_id:string;quantity_per_serving:string}[]>([]);
  const [recipe,setRecipe]=useState<MenuRecipe|null>(null);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  useEffect(()=>{
    let active=true;
    setLoading(true);setError("");
    Promise.all([
      apiRequest<RecipeInventoryItem[]>("/inventory"),
      apiRequest<MenuRecipe>(`/menu/${item.id}/recipe`),
    ]).then(([items,currentRecipe])=>{
      if(!active)return;
      setInventory(items);
      setRecipe(currentRecipe);
      setLines(currentRecipe.ingredients.map(ingredient=>({
        inventory_item_id:String(ingredient.inventory_item_id),
        quantity_per_serving:String(ingredient.quantity_per_serving),
      })));
    }).catch((requestError:unknown)=>{
      if(active)setError(requestError instanceof Error?requestError.message:"Could not load recipe and inventory.");
    }).finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[item.id]);
  function updateLine(index:number,key:"inventory_item_id"|"quantity_per_serving",value:string) {
    setLines(current=>current.map((line,lineIndex)=>lineIndex===index?{...line,[key]:value}:line));
  }
  async function saveRecipe(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();setBusy(true);setError("");setNotice("");
    try {
      const saved=await apiRequest<MenuRecipe>(`/menu/${item.id}/recipe`,{
        method:"PUT",
        body:JSON.stringify({ingredients:lines.map(line=>({
          inventory_item_id:Number(line.inventory_item_id),
          quantity_per_serving:Number(line.quantity_per_serving),
        }))}),
      });
      setRecipe(saved);
      setLines(saved.ingredients.map(ingredient=>({
        inventory_item_id:String(ingredient.inventory_item_id),
        quantity_per_serving:String(ingredient.quantity_per_serving),
      })));
      setNotice("Recipe saved. Cost and margin use current ingredient unit costs.");
    } catch(requestError) {
      setError(requestError instanceof Error?requestError.message:"Could not save this recipe.");
    } finally {setBusy(false);}
  }
  const unusedInventory=inventory.filter(entry=>!lines.some(line=>Number(line.inventory_item_id)===entry.id));
  return <section className="panel module-panel recipe-editor-panel">
    <div className="panel-head"><div><div className="eyebrow">RECIPE COSTING</div><h3>{item.name}</h3><p>Set ingredient quantity per serving. This does not deduct stock when an order is completed.</p></div><button type="button" className="text-button" onClick={onClose}>Close</button></div>
    {error&&<div className="error-banner" role="alert">{error}</div>}{notice&&<div className="notice" role="status">{notice}</div>}
    {loading?<p className="loading-line">Loading recipe and active ingredients…</p>:
      <form className="module-form" onSubmit={saveRecipe}>
        {inventory.length===0&&lines.length===0?<p className="empty-cell">Add active ingredients in Inventory before building a recipe.</p>:<>
          {lines.map((line,index)=>{
            const selected=inventory.find(entry=>entry.id===Number(line.inventory_item_id));
            const archived=recipe?.ingredients.find(ingredient=>ingredient.inventory_item_id===Number(line.inventory_item_id));
            return <div className="recipe-line" key={`${item.id}-${index}`}>
              <label className="field-label">Ingredient<select value={line.inventory_item_id} onChange={event=>updateLine(index,"inventory_item_id",event.target.value)} required>
                <option value="">Choose an ingredient</option>{archived&&!selected&&<option value={archived.inventory_item_id}>{archived.name} · unavailable (remove or replace)</option>}{inventory.map(entry=><option value={entry.id} key={entry.id} disabled={lines.some((other,otherIndex)=>otherIndex!==index&&Number(other.inventory_item_id)===entry.id)}>{entry.name} · {entry.unit}</option>)}
              </select>{selected&&<small>{selected.unit_cost===null?"Unit cost not entered":`${costMoney(selected.unit_cost)} per ${selected.unit}`}</small>}</label>
              <label className="field-label">Quantity per serving ({selected?.unit||"unit"})<input type="number" min="0.000001" step="any" value={line.quantity_per_serving} onChange={event=>updateLine(index,"quantity_per_serving",event.target.value)} required/></label>
              <button type="button" className="text-button archive-action" aria-label="Remove ingredient" onClick={()=>setLines(current=>current.filter((_,lineIndex)=>lineIndex!==index))}>Remove</button>
            </div>;
          })}
          <div className="module-actions">
            <button type="button" className="button outline" disabled={!unusedInventory.length||busy} onClick={()=>setLines(current=>[...current,{inventory_item_id:String(unusedInventory[0].id),quantity_per_serving:""}])}>Add ingredient</button>
            <button type="submit" className="button dark" disabled={busy||lines.some(line=>!inventory.some(entry=>entry.id===Number(line.inventory_item_id)))}>{busy?"Saving…":"Save recipe"}</button>
          </div>
        </>}
        {recipe&&<div className="recipe-cost-summary"><b>Current estimate per serving</b><span>Menu price: {costMoney(recipe.menu_price)}</span><span>Ingredient cost: {recipe.estimated_food_cost_per_serving===null?"Incomplete recipe costs":costMoney(recipe.estimated_food_cost_per_serving)}</span><span>Estimated gross profit: {recipe.estimated_gross_profit_per_serving===null?"Unavailable":costMoney(recipe.estimated_gross_profit_per_serving)}</span><span>Estimated gross margin: {recipe.estimated_gross_margin_percent===null?"Unavailable":`${recipe.estimated_gross_margin_percent}%`}</span><small>{recipe.cost_basis}</small></div>}
      </form>}
  </section>;
}
function Profile({name,setName,allergies,setAllergies,diet,setDiet,status,setStatus,notes,setNotes,save,saved,saving,isStaff}:{name:string;setName:(s:string)=>void;allergies:string[];setAllergies:(s:string[])=>void;diet:string;setDiet:(s:string)=>void;status:string;setStatus:(s:string)=>void;notes:string;setNotes:(s:string)=>void;save:()=>void;saved:boolean;saving:boolean;isStaff:boolean}) {
  const options=["peanuts","milk","eggs","wheat","soy","sesame","fish","shellfish","tree nuts"];
  function toggle(a:string){setAllergies(allergies.includes(a)?allergies.filter(x=>x!==a):[...allergies,a]);}
  return <><PageHeading eyebrow="YOUR DETAILS" title="The things worth remembering." desc="Save your preferences once. We'll use them to highlight menu options next time."/><div className="profile-layout"><section className="panel form-panel"><div className="form-section"><div className="form-number">01</div><div className="form-content"><h3>Your details</h3><p>How the team should address you.</p><label className="field-label">Full name<input value={name} onChange={e=>setName(e.target.value)} placeholder="Your name" maxLength={120}/></label>{isStaff && <label className="field-label">Customer status<select value={status} onChange={e=>setStatus(e.target.value)}><option>Regular</option><option>VIP</option><option>New guest</option><option>Staff</option></select></label>}</div></div><div className="form-section"><div className="form-number">02</div><div className="form-content"><h3>Allergies & sensitivities</h3><p>Select anything that the kitchen should know about. Only select what applies to you.</p><div className="allergy-grid">{options.map(a=><button type="button" key={a} onClick={()=>toggle(a)} className={`allergy-option ${allergies.includes(a)?"selected":""}`}><span>{allergies.includes(a)?"✓":"+"}</span>{a}</button>)}</div><div className="notice compact"><span>!</span><div><b>Please tell the staff directly, too.</b><p>Saved preferences are not a substitute for checking labels and cross-contact.</p></div></div></div></div><div className="form-section"><div className="form-number">03</div><div className="form-content"><h3>How you like to eat</h3><p>We can narrow down dishes based on your diet.</p><label className="field-label">Dietary preference<select value={diet} onChange={e=>setDiet(e.target.value)}><option>No restriction</option><option>Vegetarian</option><option>Vegan</option><option>Gluten-free</option></select></label><label className="field-label">Other preferences<textarea value={notes} onChange={e=>setNotes(e.target.value)} placeholder="e.g. sauces on the side, no onions…" rows={3} maxLength={2000}/></label></div></div><div className="form-footer"><span>{saved?"✓ Your changes have been saved.":"Changes apply to future recommendations."}</span><button className="button dark" onClick={save} disabled={saving}>{saving?"Saving…":"Save preferences"} <span>→</span></button></div></section><aside className="profile-aside"><div className="profile-aside-art"><div className="avatar-large">{name.split(" ").map(s=>s[0]).slice(0,2).join("")||"G"}</div><span className="aside-star">✳</span></div><div className="panel aside-panel"><div className="eyebrow">PROFILE SUMMARY</div><h3>{name||"Your name"}</h3><p>{status} guest · {diet}</p><div className="aside-divider"/><small>Saved allergy notes</small><div className="tag-row">{allergies.length?allergies.map(a=><span className="tag alert-tag" key={a}>{a}</span>):<span className="muted">None added</span>}</div><div className="aside-divider"/><small>Personal note</small><p className="note-preview">{notes||"Your extra preferences will appear here."}</p></div><p className="privacy-note">Your profile is available only to your account and authorized restaurant staff.</p></aside></div></>;
}
function TastePreferences({cuisines,setCuisines,favorites,setFavorites,dislikes,setDislikes,budgetMin,setBudgetMin,budgetMax,setBudgetMax,spice,setSpice,save,saved,saving}:{cuisines:string;setCuisines:(s:string)=>void;favorites:string;setFavorites:(s:string)=>void;dislikes:string;setDislikes:(s:string)=>void;budgetMin:string;setBudgetMin:(s:string)=>void;budgetMax:string;setBudgetMax:(s:string)=>void;spice:number;setSpice:(n:number)=>void;save:()=>void;saved:boolean;saving:boolean}) {
  return <section className="panel taste-panel">
    <div className="panel-head"><div><div className="eyebrow">PERSONAL RECOMMENDATIONS</div><h3>Your taste, your way</h3><p>These details help rank dishes around your preferences.</p></div></div>
    <div className="taste-grid">
      <label className="field-label">Preferred cuisines<input value={cuisines} onChange={event=>setCuisines(event.target.value)} placeholder="e.g. Italian, Asian"/></label>
      <label className="field-label">Favorite dishes<input value={favorites} onChange={event=>setFavorites(event.target.value)} placeholder="e.g. lentil salad, salmon"/></label>
      <label className="field-label">Ingredients you dislike<input value={dislikes} onChange={event=>setDislikes(event.target.value)} placeholder="e.g. cilantro, olives"/></label>
      <div className="budget-fields">
        <label className="field-label">Budget from (₸)<input type="number" min="0" value={budgetMin} onChange={event=>setBudgetMin(event.target.value)} placeholder="Any"/></label>
        <label className="field-label">Budget up to (₸)<input type="number" min="0" value={budgetMax} onChange={event=>setBudgetMax(event.target.value)} placeholder="Any"/></label>
      </div>
      <label className="field-label spice-field">Preferred spice level <span>{spice} / 5</span><input type="range" min="0" max="5" value={spice} onChange={event=>setSpice(Number(event.target.value))}/><small>0 · Mild <span>5 · Very spicy</span></small></label>
    </div>
    <div className="taste-footer"><span>{saved?"✓ Your preferences have been saved.":"Saved preferences are used to rank dishes."}</span><button className="button dark" onClick={save} disabled={saving}>{saving?"Saving…":"Save taste preferences"} <span>→</span></button></div>
  </section>;
}
function RatingsPanel({orders,rateOrder,ratingBusy}:{orders:Order[];rateOrder:(id:number,rating:number)=>void;ratingBusy:number|null}) {
  return <section className="panel ratings-panel">
    <div className="panel-head"><div><div className="eyebrow">HELP US LEARN YOUR TASTE</div><h3>Rate a previous dish</h3><p>Your ratings improve future recommendations.</p></div></div>
    {orders.length===0?<p className="empty-cell">Order history will appear here.</p>:<div className="rating-list">{orders.slice(0,8).map(order=><div className="rating-row" key={order.id}><div><b>{order.item_name}</b><small>{new Date(order.created_at).toLocaleDateString()}</small></div><label>Rating <select aria-label={`Rate ${order.item_name}`} value={order.rating??""} disabled={ratingBusy===order.id} onChange={event=>{if(event.target.value)rateOrder(order.id,Number(event.target.value));}}><option value="">Not rated</option>{[1,2,3,4,5].map(value=><option value={value} key={value}>{value} / 5</option>)}</select></label></div>)}</div>}
  </section>;
}
function Operations({report,orders,canViewFinance,date,setDate,updateOrderStatus,statusBusy}:{report:Report|null;orders:Order[];canViewFinance:boolean;date:string;setDate:(s:string)=>void;updateOrderStatus:(id:number,status:string)=>void;statusBusy:number|null}) {
  const orderStatuses = ["Placed","Preparing","Ready","Completed","Cancelled"];
  const ledgerRows=report?.orders??orders.filter(order=>order.created_at.slice(0,10)===date).map(order=>({id:order.id,customer:order.customer_name,item:order.item_name,quantity:order.quantity,total:order.total,status:order.status,time:order.created_at,rating:order.rating}));
  return <><PageHeading eyebrow={canViewFinance?"MANAGEMENT / DAILY CLOSE":"RESTAURANT OPERATIONS"} title={canViewFinance?"The day, accounted for.":"Order ledger"} desc={canViewFinance?"A quick operational snapshot of recorded orders and completed sales.":"Review and update orders available to your role."} action={canViewFinance?<button className="button outline" onClick={()=>window.print()}>Print report <span>↗</span></button>:undefined}/><div className="report-toolbar"><div><b>{canViewFinance?"Daily report":"Orders"}</b><small>Choose a date to review service</small></div><input type="date" value={date} onChange={e=>setDate(e.target.value)}/></div>{canViewFinance&&<div className="report-metrics"><div className="metric-card"><span>Completed sales</span><strong>{money(report?.revenue??0)}</strong><small>Completed orders only</small><i>↗</i></div><div className="metric-card"><span>Orders recorded</span><strong>{report?.orders_count??0}</strong><small>Placed and completed</small><i>↗</i></div><div className="metric-card"><span>Items sold</span><strong>{report?.items_sold??0}</strong><small>Completed orders only</small><i>↗</i></div><div className="metric-card"><span>Average completed order</span><strong>{money(report?.average_order??0)}</strong><small>Completed sales only</small><i>↗</i></div></div>}<div className={canViewFinance?"operations-grid":"operations-grid single"}><div className="panel table-panel"><div className="panel-head"><div><h3>Order ledger</h3><p>Every recorded order for {date}</p></div><span className="tiny-badge">{ledgerRows.length} RECORDS</span></div><div className="table-scroll"><table><thead><tr><th>ORDER</th><th>CUSTOMER</th><th>ITEM</th><th>QTY</th><th>TOTAL</th><th>STATUS</th></tr></thead><tbody>{ledgerRows.length?ledgerRows.map(order=><tr key={order.id}><td>#{String(order.id).padStart(4,"0")}</td><td>{order.customer}</td><td>{order.item}</td><td>{order.quantity}</td><td>{money(order.total)}</td><td><select className="order-status-select" aria-label={`Update order ${order.id} status`} value={order.status} disabled={statusBusy===order.id} onChange={e=>updateOrderStatus(order.id,e.target.value)}>{orderStatuses.map(status=><option key={status} value={status}>{status}</option>)}</select></td></tr>):<tr><td colSpan={6} className="empty-cell">No orders recorded for this date.</td></tr>}</tbody></table></div><div className="table-foot">Generated from order records · {date}</div></div>{canViewFinance&&<div className="panel popular-panel"><div className="eyebrow">WHAT PEOPLE ORDERED</div><h3>Most popular</h3><p className="subtext">Ranked by units in completed orders.</p>{report?.top_items?.length?report.top_items.slice(0,5).map((item,i)=><div className="popular-row" key={item.name}><span className="rank">{String(i+1).padStart(2,"0")}</span><div className="popular-name"><b>{item.name}</b><div className="bar-track"><div className="bar-fill" style={{width:`${Math.max(12,item.quantity/Math.max(...report.top_items.map(t=>t.quantity))*100)}%`}}/></div></div><span className="popular-qty">{item.quantity}</span></div>):<p className="empty-cell">No completed sales for this date.</p>}<div className="report-note"><b>Manager&apos;s note</b><p>Use this report for a first review. Taxes, refunds, payment reconciliation and inventory are not included in this demo.</p></div></div>}</div></>;
}
function Customers({customers,onSelect}:{customers:Customer[];onSelect:(id:number)=>void}) {
  return <><PageHeading eyebrow="GUEST BOOK" title="Good service remembers." desc="A quick view of saved guest preferences and service notes."/><div className="panel customer-panel"><div className="panel-head"><div><h3>Customer directory</h3><p>Guest records in the system</p></div><span className="tiny-badge">{customers.length} GUESTS</span></div><div className="customer-list">{customers.map(c=><div className="customer-row" key={c.id}><div className="avatar">{c.name.split(" ").map(x=>x[0]).join("").slice(0,2)}</div><div className="customer-main"><b>{c.name}</b><small>{c.email}</small></div><div className="customer-pref"><small>ALLERGIES</small><span>{c.allergies.length?c.allergies.join(", "):"None saved"}</span></div><div className="customer-pref"><small>DIET</small><span>{c.diet}</span></div><span className={`customer-status ${c.status==="VIP"?"vip":""}`}>{c.status}</span><button className="round-arrow" aria-label={`Open ${c.name}'s profile`} onClick={()=>onSelect(c.id)}>↗</button></div>)}</div></div><div className="notice customer-notice"><span>ⓘ</span><div><b>Customer privacy matters.</b><p>Guest profiles are available only to signed-in staff. Allergy details must still be confirmed directly with the kitchen.</p></div></div></>;
}
